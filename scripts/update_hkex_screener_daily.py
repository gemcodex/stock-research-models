#!/usr/bin/env python3
"""Daily HKEX Main Board Quantitative Screener Pipeline (Pure Python 3.12 Stdlib).

Generates ``data/hkex-screener-daily.json`` covering ALL HKEX Main Board HKD equities
and REITs (~2,473 securities) by reusing ``scripts/hkex_backtest/*`` directly in a
memory-bounded two-pass streaming pipeline:
  - Authorized Tencent kline endpoint ONLY:
    ``https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get``
  - Multiplicative total-return corporate-action adjustment (``cum_factor == 1.0``
    on latest bar, strictly positive OHLC).
  - Strict 2A Amended universe rule: ZERO ``>= 1 HKD`` share-price floor!
    ``meta.minAvgTurnover20dHkd = 10000000``, ``meta.minPriceHkd = null``,
    ``meta.priceFloorRemoved = true``. All active sub-1 HKD stocks are retained and
    rounded to 4 decimal places.
  - Pre-registered ``F1``-``F7`` strategy signals evaluated on the latest bar using the
    exact same causal indicators and cross-sectional RS context as ``engine.py``.
  - Post-August-2026 SEHK Phase-2 tick-snapped entry, ATR stop, 1R/2R/3R targets,
    and 1.5x ATR anti-chase flag.
  - Merged RSI divergence alerts from ``data/hkex-rsi-divergence.json`` and research
    model links from ``data/hkex-mainboard-index.json`` + ``data/tech-screener.json``.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime
import json
import math
import os
from pathlib import Path
import sys
import threading
import time
from typing import Any

# Ensure repo scripts/ is importable when invoked directly as a script
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from hkex_backtest.corporate_actions import AdjustedBar, RawBar, build_multiplicative_adjusted_bars
from hkex_backtest.data_loader import (
    DEFAULT_CACHE_DIR,
    HKEX_BENCHMARKS,
    MAX_KLINE_COUNT,
    TENCENT_KLINE_URL,
    assess_bar_staleness,
    fetch_kline_2000d,
    load_hkex_universe,
    parse_kline_payload,
)
from hkex_backtest.delisted_archive import DEFAULT_ARCHIVE_JSON, sync_delisted_archive
from hkex_backtest.engine import classify_mcap_tier, classify_price_tier
from hkex_backtest.indicators import sma
from hkex_backtest.microstructure import get_tick_size_2026, snap_to_tick_2026
from hkex_backtest.southbound import (
    fetch_hkex_southbound_daily_stats,
    fetch_hkexnews_southbound_ccass,
)
from hkex_backtest.strategies import (
    STRATEGY_REGISTRY,
    StrategySpec,
    _is_bbw_squeeze,
    build_stock_indicators,
    classify_hsi_regime,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT_JSON = REPO_ROOT / "data" / "hkex-screener-daily.json"
DEFAULT_SUMMARY_JSON = REPO_ROOT / "data" / "hkex-backtest-summary.json"
DEFAULT_RSI_DIV_JSON = REPO_ROOT / "data" / "hkex-rsi-divergence.json"
DEFAULT_MAINBOARD_INDEX_JSON = REPO_ROOT / "data" / "hkex-mainboard-index.json"
DEFAULT_TECH_SCREENER_JSON = REPO_ROOT / "data" / "tech-screener.json"

HKT = datetime.timezone(datetime.timedelta(hours=8))
SCHEMA_VERSION = "1.1.0"
MIN_AVG_TURNOVER_20D_HKD = 10_000_000
MID_LIQUIDITY_20D_HKD = 2_000_000
DEFAULT_STOP_ATR_MULT = 2.5
ANTI_CHASE_ATR_MULT = 1.5
SPARKLINE_BARS = 60
BBW_PCTILE_LOOKBACK = 120
BBW_MIN_HISTORY = 20

_GRADE_RANK: dict[str, int] = {"S": 0, "A": 1, "B": 2, "C": 3}
_STATUS_RANK: dict[str, int] = {"confirmed": 0, "forming": 1}
_PATTERN_RANK: dict[str, int] = {
    "triple_bottom": 0,
    "triple_top": 0,
    "double_bottom": 1,
    "double_top": 1,
}


def _clean_float(value: Any, ndigits: int | None = None) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    if ndigits is not None:
        num = round(num, ndigits)
    if num == 0.0:
        return 0.0
    return num


def _round_price(value: Any, ref_price: float | None = None) -> float | None:
    num = _clean_float(value)
    if num is None:
        return None
    basis = abs(ref_price) if (ref_price is not None and math.isfinite(ref_price) and ref_price > 0) else abs(num)
    if basis < 1.0:
        ndigits = 4
    elif basis <= 10.0:
        ndigits = 3
    else:
        ndigits = 2
    return _clean_float(num, ndigits)


def _round_atr(value: Any, ref_price: float | None = None) -> float | None:
    num = _clean_float(value)
    if num is None:
        return None
    basis = abs(ref_price) if (ref_price is not None and math.isfinite(ref_price) and ref_price > 0) else abs(num)
    return _clean_float(num, 4 if basis < 1.0 else 3)


def _atomic_write_json(path: Path, payload: Any, *, indent: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    kwargs: dict[str, Any] = {"ensure_ascii": False, "allow_nan": False}
    if indent is None:
        kwargs["separators"] = (",", ":")
    else:
        kwargs["indent"] = indent
    encoded = json.dumps(payload, **kwargs) + "\n"
    try:
        tmp.write_text(encoded, encoding="utf-8")
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise


def _read_json_optional(path: Path | None) -> Any:
    if path is None or not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _read_cached_kline(cache_dir: str, symbol: str, count: int = MAX_KLINE_COUNT) -> list[RawBar]:
    kdir = Path(cache_dir) / "klines"
    kpath = kdir / f"{symbol}_{count}.json"
    if not kpath.exists() and count != MAX_KLINE_COUNT:
        fallback_path = kdir / f"{symbol}_{MAX_KLINE_COUNT}.json"
        if fallback_path.exists():
            kpath = fallback_path
    if not kpath.exists():
        return []
    try:
        payload = json.loads(kpath.read_text(encoding="utf-8"))
        return parse_kline_payload(payload, symbol)
    except (OSError, ValueError):
        return []


def _load_one_kline(
    symbol: str,
    cache_dir: str,
    *,
    offline: bool,
    refresh: bool,
    count: int = MAX_KLINE_COUNT,
) -> list[RawBar]:
    if offline:
        return _read_cached_kline(cache_dir, symbol, count=count)
    if not refresh and count != MAX_KLINE_COUNT:
        kdir = Path(cache_dir) / "klines"
        target_path = kdir / f"{symbol}_{count}.json"
        fallback_path = kdir / f"{symbol}_{MAX_KLINE_COUNT}.json"
        if not target_path.exists() and fallback_path.exists():
            cached_bars = _read_cached_kline(cache_dir, symbol, count=MAX_KLINE_COUNT)
            if cached_bars:
                return cached_bars
    try:
        return fetch_kline_2000d(symbol, cache_dir=cache_dir, count=count, refresh=refresh)
    except Exception:
        return []


def _load_universe_meta(cache_dir: str, *, offline: bool, refresh: bool) -> tuple[list[dict[str, Any]], str]:
    uni_path = Path(cache_dir) / "hkex_universe.json"
    if offline:
        if not uni_path.exists():
            raise FileNotFoundError(f"Offline mode requires cached universe file: {uni_path}")
        uni_payload = json.loads(uni_path.read_text(encoding="utf-8"))
        if not isinstance(uni_payload, dict) or not isinstance(uni_payload.get("items"), list):
            raise ValueError(f"Invalid cached universe structure: {uni_path}")
        return list(uni_payload["items"]), str(uni_payload.get("listDate") or "")
    items = load_hkex_universe(cache_dir=cache_dir, refresh=refresh)
    uni_cached = _read_json_optional(uni_path)
    list_date = str(uni_cached.get("listDate") or "") if isinstance(uni_cached, dict) else ""
    return items, list_date


def _derive_market_latest_date(
    raw_benchmarks: dict[str, list[RawBar]],
    fallback_latest: str,
) -> str:
    hsi_bars = raw_benchmarks.get("hkHSI") or []
    for b in reversed(hsi_bars):
        if b.volume > 0:
            return b.date
    if hsi_bars:
        return hsi_bars[-1].date
    return fallback_latest


def _extract_xs_rs_points(
    adj_bars: list[AdjustedBar],
    *,
    min_avg_turnover_20d_hkd: float,
) -> list[tuple[str, float]]:
    """Return ``[(date, rs_score), ...]`` matching ``engine.build_market_context`` exactly."""
    n = len(adj_bars)
    if n < 70:
        return []
    closes = [b.close for b in adj_bars]
    prefix_amt = [0.0]
    for b in adj_bars:
        prefix_amt.append(prefix_amt[-1] + float(b.amount_hkd))
    prefix_abs = [0.0] * n
    for j in range(1, n):
        if closes[j - 1] > 0.0:
            prefix_abs[j] = prefix_abs[j - 1] + abs(closes[j] / closes[j - 1] - 1.0)
        else:
            prefix_abs[j] = prefix_abs[j - 1]

    points: list[tuple[str, float]] = []
    for i in range(65, n):
        if adj_bars[i].volume <= 0.0:
            continue
        adt20 = (prefix_amt[i] - prefix_amt[i - 20]) / 20.0
        if adt20 < min_avg_turnover_20d_hkd:
            continue
        p_end = closes[i - 5]
        p_start = closes[i - 65]
        if p_start <= 0.0 or p_end <= 0.0:
            continue
        r60 = p_end / p_start - 1.0
        avg_vol_move = (prefix_abs[i - 5] - prefix_abs[i - 65]) / 60.0
        score = r60 / max(avg_vol_move, 0.005)
        points.append((adj_bars[i].date, score))
    return points


def _classify_liquidity_tier(avg_turnover_hkd: float | None) -> str:
    if avg_turnover_hkd is None or not math.isfinite(avg_turnover_hkd):
        return "low_liq"
    if avg_turnover_hkd >= MIN_AVG_TURNOVER_20D_HKD:
        return "core_10m"
    if avg_turnover_hkd >= MID_LIQUIDITY_20D_HKD:
        return "mid_2m"
    return "low_liq"


def _compute_bbw_percentile(bbw_series: list[float | None], idx: int) -> float | None:
    if idx < 0 or idx >= len(bbw_series):
        return None
    cur = bbw_series[idx]
    if cur is None or not math.isfinite(cur):
        return None
    start = max(0, idx - BBW_PCTILE_LOOKBACK)
    hist = [v for v in bbw_series[start:idx] if v is not None and math.isfinite(v)]
    if len(hist) < BBW_MIN_HISTORY:
        return None
    rank = sum(1 for v in hist if v <= cur)
    return _clean_float((rank / len(hist)) * 100.0, 1)


def _compute_stale_days(market_latest_date: str, ref_date: str) -> int | None:
    if not market_latest_date or not ref_date:
        return None
    try:
        mkt_dt = datetime.date.fromisoformat(market_latest_date)
        stk_dt = datetime.date.fromisoformat(ref_date)
        return max(0, (mkt_dt - stk_dt).days)
    except ValueError:
        return None


def _build_regime_section(
    benchmarks: dict[str, list[AdjustedBar]],
    summary_data: dict[str, Any] | None,
) -> dict[str, Any]:
    def _bench_info(bars: list[AdjustedBar]) -> dict[str, Any]:
        if not bars:
            return {
                "regime": "sideways",
                "latestDate": "",
                "close": 0.0,
                "sma50": 0.0,
                "sma200": 0.0,
                "ret60d": 0.0,
            }
        closes = [float(b.close) for b in bars]
        s50 = sma(closes, 50)
        s200 = sma(closes, 200)
        reg = classify_hsi_regime(bars)[-1]
        ret60 = (closes[-1] / closes[-61] - 1.0) if len(closes) >= 61 and closes[-61] > 0 else 0.0
        return {
            "regime": reg,
            "latestDate": bars[-1].date,
            "close": _clean_float(closes[-1], 2) or 0.0,
            "sma50": _clean_float(s50[-1], 2) or 0.0,
            "sma200": _clean_float(s200[-1], 2) or 0.0,
            "ret60d": _clean_float(ret60, 6) or 0.0,
        }

    hsi_info = _bench_info(benchmarks.get("hkHSI") or [])
    hstech_info = _bench_info(benchmarks.get("hkHSTECH") or [])

    if not hsi_info["latestDate"] and isinstance(summary_data, dict):
        cur_reg = summary_data.get("currentRegime")
        if isinstance(cur_reg, dict):
            return dict(cur_reg)

    active_ids: list[str] = []
    if isinstance(summary_data, dict):
        strat_rows = summary_data.get("strategies")
        if isinstance(strat_rows, list) and strat_rows:
            active_ids = [
                str(r["id"])
                for r in strat_rows
                if isinstance(r, dict)
                and r.get("promotionStatus") in {"verified", "watch"}
                and (hsi_info["regime"] != "bear" or not r.get("regimeGated"))
                and r.get("id")
            ][:5]
        elif isinstance(summary_data.get("currentRegime"), dict):
            rec = summary_data["currentRegime"].get("recommendedActiveStrategies")
            if isinstance(rec, list):
                active_ids = [str(x) for x in rec[:5]]

    return {
        "regime": hsi_info["regime"],
        "hsi": hsi_info,
        "hstech": hstech_info,
        "recommendedActiveStrategies": active_ids,
    }


def _load_rsi_divergence_map(rsi_div_data: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not isinstance(rsi_div_data, dict):
        return {}
    raw_signals = rsi_div_data.get("signals")
    if not isinstance(raw_signals, list):
        return {}

    grouped: dict[str, list[dict[str, Any]]] = {}
    for sig in raw_signals:
        if not isinstance(sig, dict):
            continue
        raw_code = str(sig.get("code") or "").strip()
        if not raw_code or not raw_code.isdigit():
            continue
        code = raw_code.zfill(5)
        grouped.setdefault(code, []).append(sig)

    merged: dict[str, dict[str, Any]] = {}
    for code, sigs in grouped.items():
        ordered = sorted(
            sigs,
            key=lambda s: (
                _GRADE_RANK.get(str(s.get("grade") or ""), 9),
                _STATUS_RANK.get(str(s.get("status") or ""), 9),
                _PATTERN_RANK.get(str(s.get("pattern") or ""), 9),
                -(float(s.get("divScore")) if isinstance(s.get("divScore"), (int, float)) else 0.0),
            ),
        )
        primary = ordered[0]
        top_warn = any(str(s.get("direction") or "") == "bearish" for s in ordered)
        bot_sig = any(str(s.get("direction") or "") == "bullish" for s in ordered)
        valid_grades = [str(s.get("grade")) for s in ordered if str(s.get("grade") or "") in _GRADE_RANK]
        best_grade = min(valid_grades, key=lambda g: _GRADE_RANK[g]) if valid_grades else None

        compact_list = [
            {
                "pattern": s.get("pattern"),
                "direction": s.get("direction"),
                "tf": s.get("tf"),
                "status": s.get("status"),
                "grade": s.get("grade"),
                "divScore": _clean_float(s.get("divScore"), 1),
            }
            for s in ordered
        ]
        merged[code] = {
            "rsiDivSignal": {
                "pattern": primary.get("pattern"),
                "direction": primary.get("direction"),
                "tf": primary.get("tf"),
                "status": primary.get("status"),
                "grade": primary.get("grade"),
                "divScore": _clean_float(primary.get("divScore"), 1),
                "confirmed3": bool(primary.get("confirmed3", False)),
                "entryZone": primary.get("entryZone"),
                "count": len(compact_list),
                "signals": compact_list,
            },
            "topDivWarning": top_warn,
            "bottomDivSignal": bot_sig,
            "rsiDivGrade": best_grade,
        }
    return merged


def _load_model_link_map(
    mainboard_index_data: dict[str, Any] | None,
    tech_screener_data: dict[str, Any] | None,
) -> dict[str, str]:
    links: dict[str, str] = {}

    if isinstance(mainboard_index_data, dict):
        cols = mainboard_index_data.get("columns")
        rows = mainboard_index_data.get("rows")
        if isinstance(cols, list) and isinstance(rows, list):
            try:
                code_i = cols.index("code")
                link_i = cols.index("modelLink")
                for row in rows:
                    if not isinstance(row, list) or len(row) <= max(code_i, link_i):
                        continue
                    code_raw = str(row[code_i] or "").strip()
                    link = str(row[link_i] or "").strip()
                    if code_raw.isdigit() and link:
                        links[code_raw.zfill(5)] = link
            except ValueError:
                pass

    if isinstance(tech_screener_data, dict):
        items = tech_screener_data.get("stocks")
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict) or item.get("market") != "HK":
                    continue
                link = str(item.get("modelLink") or "").strip()
                if not link:
                    continue
                qt = str(item.get("qt") or "").strip().lower()
                raw_id = str(item.get("id") or "").strip().upper()
                code_raw = ""
                if qt.startswith("hk") and qt[2:].isdigit():
                    code_raw = qt[2:]
                elif raw_id.endswith(".HK") and raw_id[:-3].isdigit():
                    code_raw = raw_id[:-3]
                if code_raw:
                    code = code_raw.zfill(5)
                    if code not in links:
                        links[code] = link

    return links


def _group_unique_generators() -> list[tuple[Any, list[StrategySpec]]]:
    by_fn: dict[int, tuple[Any, list[StrategySpec]]] = {}
    for spec in STRATEGY_REGISTRY:
        fn_id = id(spec.generate_signals)
        if fn_id not in by_fn:
            by_fn[fn_id] = (spec.generate_signals, [spec])
        else:
            by_fn[fn_id][1].append(spec)
    return list(by_fn.values())


def _compute_trade_plan(
    raw_close: float | None,
    atr14: float | None,
    ind: dict[str, Any] | None,
    triggered_ids: list[str],
    spec_by_id: dict[str, StrategySpec],
) -> tuple[float | None, float | None, list[float], bool, float | None]:
    """Compute Phase-2 tick-snapped entry, ATR stop, 1R-3R targets, and anti-chase flag."""
    if raw_close is None or not math.isfinite(raw_close) or raw_close <= 0:
        return None, None, [], False, None

    suggested_entry = snap_to_tick_2026(raw_close, "nearest")

    atr_stop: float | None = None
    targets: list[float] = []
    if atr14 is not None and math.isfinite(atr14) and atr14 > 0 and suggested_entry > 0.01:
        stop_mult = DEFAULT_STOP_ATR_MULT
        for sid in triggered_ids:
            spec = spec_by_id.get(sid)
            if spec is not None and spec.stop_atr_mult is not None and spec.stop_atr_mult > 0:
                stop_mult = float(spec.stop_atr_mult)
                break
        raw_stop = suggested_entry - stop_mult * atr14
        if raw_stop <= 0.01:
            atr_stop = 0.01
        else:
            atr_stop = snap_to_tick_2026(raw_stop, "down")
        if atr_stop >= suggested_entry:
            step_down = suggested_entry - get_tick_size_2026(suggested_entry)
            atr_stop = snap_to_tick_2026(max(0.01, step_down), "down")
        if atr_stop < suggested_entry:
            r_unit = suggested_entry - atr_stop
            cand_targets = [
                snap_to_tick_2026(suggested_entry + k * r_unit, "nearest")
                for k in (1, 2, 3)
            ]
            if all(math.isfinite(t) and t > suggested_entry for t in cand_targets):
                targets = cand_targets
        else:
            atr_stop = None

    dist_from_trigger_atr: float | None = None
    if ind is not None and atr14 is not None and math.isfinite(atr14) and atr14 > 0:
        last_idx = len(ind["closes"]) - 1
        trigger_ref: float | None = None
        trig_set = set(triggered_ids)
        if trig_set & {"F2b_DONCHIAN_55", "F2b_DONCHIAN_55_RG"} and last_idx >= 1:
            trigger_ref = ind["don55_h"][last_idx - 1]
        elif trig_set & {"F2a_BB_SQUEEZE_BO", "F2a_BB_SQUEEZE_BO_RG", "F6b_MTF_WK_RSI50_SQZ"} and last_idx >= 1:
            trigger_ref = ind["don20_h"][last_idx - 1]
        elif trig_set & {"F1b_MINERVINI_S2", "F1b_MINERVINI_S2_RG"} and last_idx >= 20:
            trigger_ref = max(ind["closes"][last_idx - 20 : last_idx])
        elif trig_set & {"F1a_EMA_PULLBACK", "F1a_EMA_PULLBACK_RG", "F6a_MTF_WK_EMA10_D_PB"}:
            trigger_ref = ind["ema20"][last_idx]
        elif "F1c_EMA10_SMA50" in trig_set:
            trigger_ref = ind["sma50"][last_idx]
        if trigger_ref is None:
            trigger_ref = ind["ema20"][last_idx]
        if trigger_ref is not None and math.isfinite(trigger_ref):
            dist_from_trigger_atr = _clean_float((raw_close - trigger_ref) / atr14, 2)

    anti_chase_flag = bool(dist_from_trigger_atr is not None and dist_from_trigger_atr > ANTI_CHASE_ATR_MULT)
    return suggested_entry, atr_stop, targets, anti_chase_flag, dist_from_trigger_atr


def validate_daily_payload(
    payload: dict[str, Any],
    *,
    min_active: int | None = None,
    min_sub1: int | None = None,
) -> None:
    """Validate strict RFC 8259 compliance, 2A invariants, and optional universe gates."""
    def _reject_const(tok: str) -> Any:
        raise ValueError(f"Non-RFC-8259 JSON constant forbidden: {tok}")

    raw_text = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    json.loads(raw_text, parse_constant=_reject_const)

    meta = payload.get("meta")
    if not isinstance(meta, dict):
        raise ValueError("Missing meta object")
    if meta.get("dataSource") != TENCENT_KLINE_URL:
        raise ValueError(f"Unexpected meta.dataSource: {meta.get('dataSource')!r}")
    if meta.get("minPriceHkd") is not None:
        raise ValueError(f"2A violation: meta.minPriceHkd must be None, got {meta.get('minPriceHkd')!r}")
    if meta.get("priceFloorRemoved") is not True:
        raise ValueError("2A violation: meta.priceFloorRemoved must be True")
    if meta.get("minAvgTurnover20dHkd") != MIN_AVG_TURNOVER_20D_HKD:
        raise ValueError(f"Unexpected meta.minAvgTurnover20dHkd: {meta.get('minAvgTurnover20dHkd')!r}")

    stocks = payload.get("stocks")
    if not isinstance(stocks, list):
        raise ValueError("Missing stocks array")
    if meta.get("totalMainBoard") != len(stocks):
        raise ValueError("meta.totalMainBoard does not match len(stocks)")
    if meta.get("totalMainboardActive", 0) + meta.get("staleCount", 0) != len(stocks):
        raise ValueError("totalMainboardActive + staleCount must equal totalMainBoard")

    if min_active is not None and meta.get("totalMainboardActive", 0) <= min_active:
        raise ValueError(
            f"Sanity gate failed: totalMainboardActive={meta.get('totalMainboardActive')} <= {min_active}"
        )
    if min_sub1 is not None and meta.get("sub1HkdCount", 0) <= min_sub1:
        raise ValueError(
            f"Sanity gate failed: sub1HkdCount={meta.get('sub1HkdCount')} <= {min_sub1}"
        )


_SPLIT_ACTION_TOKENS = (
    "split",
    "consolidat",
    "bonus",
    "rights",
    "送",
    "轉",
    "合股",
    "拆細",
    "供股",
)


def _has_share_split_event(bar_slice: Any) -> bool:
    """Return True if any bar reflects a split, consolidation, bonus, or rights event."""
    for b in bar_slice:
        raw_step = getattr(b, "share_step", 1.0)
        if abs(float(1.0 if raw_step is None else raw_step) - 1.0) > 1e-6:
            return True
        if bool(getattr(b, "has_corp_action", False)):
            note = (getattr(b, "action_note", "") or "").lower()
            if any(tok in note for tok in _SPLIT_ACTION_TOKENS):
                return True
    return False


def _process_single_stock(
    info: dict[str, Any],
    raw_bars: list[RawBar],
    *,
    market_latest_date: str,
    market_ctx: dict[str, Any],
    current_hsi_regime: str,
    rsi_div_map: dict[str, dict[str, Any]],
    model_link_map: dict[str, str],
    southbound_ccass_map: dict[str, dict[str, Any]],
    southbound_top_map: dict[str, dict[str, Any]],
    grouped_gens: list[tuple[Any, list[StrategySpec]]],
    spec_by_id: dict[str, StrategySpec],
    spec_order: dict[str, int],
) -> tuple[dict[str, Any], bool, bool, bool]:
    """Compute one stock's daily row and discard bar/indicator arrays immediately."""
    code = str(info["code"]).zfill(5)
    adj_bars, _ = build_multiplicative_adjusted_bars(raw_bars)
    staleness = assess_bar_staleness(raw_bars, market_latest_date)
    n = len(adj_bars)
    last_idx = n - 1

    is_stale = bool(staleness["is_stale"])
    latest_bar_date = str(staleness["latest_bar_date"] or "")
    latest_active_date = str(staleness["latest_active_bar_date"] or latest_bar_date)
    stale_days = _compute_stale_days(market_latest_date, latest_active_date)

    raw_close_exact: float | None = None
    if raw_bars and math.isfinite(raw_bars[-1].close) and raw_bars[-1].close > 0:
        raw_close_exact = float(raw_bars[-1].close)
    else:
        qt_px = info.get("price")
        if isinstance(qt_px, (int, float)) and not isinstance(qt_px, bool) and math.isfinite(qt_px) and qt_px > 0:
            raw_close_exact = float(qt_px)
    raw_close = _round_price(raw_close_exact, raw_close_exact)

    chg_1d_pct: float | None = None
    if n >= 2 and adj_bars[-2].close > 0:
        chg_1d_pct = _clean_float((adj_bars[-1].close / adj_bars[-2].close - 1.0) * 100.0, 2)
    else:
        chg_1d_pct = _clean_float(info.get("chg1d"), 2)

    chg_20d_pct: float | None = None
    if n >= 21 and adj_bars[-21].close > 0:
        chg_20d_pct = _clean_float((adj_bars[-1].close / adj_bars[-21].close - 1.0) * 100.0, 2)

    if raw_bars:
        tail20 = raw_bars[-20:]
        avg_to_20d_exact = sum(float(b.amount_hkd) for b in tail20) / len(tail20)
    else:
        avg_to_20d_exact = 0.0
    avg_to_20d_hkd = _clean_float(avg_to_20d_exact, 2) or 0.0
    avg_to_20m = _clean_float(avg_to_20d_exact / 1_000_000.0, 2) or 0.0
    liq_tier = _classify_liquidity_tier(avg_to_20d_exact)

    lagged_slice = raw_bars[-21:-1] if len(raw_bars) >= 2 else []
    lagged_adt20_exact = (
        (sum(float(b.amount_hkd) for b in lagged_slice) / len(lagged_slice))
        if lagged_slice
        else 0.0
    )
    lagged_avg_to_20m = _clean_float(lagged_adt20_exact / 1_000_000.0, 2) or 0.0
    backtest_verified_liq = bool(
        (not is_stale) and len(lagged_slice) >= 20 and lagged_adt20_exact >= MIN_AVG_TURNOVER_20D_HKD
    )

    is_sub1 = bool(raw_close_exact is not None and 0 < raw_close_exact < 1.0)
    is_liq10m = bool((not is_stale) and avg_to_20d_exact >= MIN_AVG_TURNOVER_20D_HKD)
    price_tier = classify_price_tier(raw_close_exact) if raw_close_exact is not None else "lt_1_hkd"

    lot_raw = info.get("lot")
    lot = int(lot_raw) if (isinstance(lot_raw, (int, float)) and not isinstance(lot_raw, bool) and lot_raw > 0) else None
    lot_entry_cost_hkd = (
        _clean_float(raw_close_exact * lot, 2) if (raw_close_exact is not None and lot is not None) else None
    )

    tick_size: float | None = None
    tick_size_pct: float | None = None
    est_rt_bps: float | None = None
    if raw_close_exact is not None and raw_close_exact > 0:
        tick_size = get_tick_size_2026(raw_close_exact)
        tick_size_pct = _clean_float((tick_size / raw_close_exact) * 100.0, 4)
        if tick_size is not None:
            est_rt_bps = _clean_float(22.54 + 6.0 + (tick_size / raw_close_exact) * 10_000.0, 1)

    mcap_yi = _clean_float(info.get("mcapYi"), 2)
    mcap_tier = classify_mcap_tier(mcap_yi)
    pe = _clean_float(info.get("pe"), 2)
    pb = _clean_float(info.get("pb"), 2)
    div_yield = _clean_float(info.get("divYield"), 2)

    rsi6 = rsi14 = wk_rsi14 = None
    ema10 = ema20 = sma50 = sma200 = atr14_out = None
    atr14_exact: float | None = None
    bb_width_pctile = rs60d_vs_hsi = vol_ratio_20 = None
    trend_aligned = bb_squeeze = donchian_55_high = False
    pocket_pivot = obv_60d_high = weekly_bull = False
    triggered_strategies: list[str] = []
    ind: dict[str, Any] | None = None

    hsi_regime_map: dict[str, str] = market_ctx.get("hsi_regime_map") or {}
    hsi_ret60_map: dict[str, float] = market_ctx.get("hsi_ret60") or {}

    if n > 0:
        ind = build_stock_indicators(adj_bars)
        rsi6 = _clean_float(ind["rsi6"][last_idx], 2)
        rsi14 = _clean_float(ind["rsi14"][last_idx], 2)
        wk_rsi14 = _clean_float(ind["wk_rsi14"][last_idx], 2)
        ema10 = _round_price(ind["ema10"][last_idx], raw_close_exact)
        ema20 = _round_price(ind["ema20"][last_idx], raw_close_exact)
        sma50 = _round_price(ind["sma50"][last_idx], raw_close_exact)
        sma200 = _round_price(ind["sma200"][last_idx], raw_close_exact)
        atr14_exact = ind["atr14"][last_idx]
        atr14_out = _round_atr(atr14_exact, raw_close_exact)
        bb_width_pctile = _compute_bbw_percentile(ind["bbw20"], last_idx)

        if last_idx >= 60 and ind["closes"][last_idx - 60] > 0:
            stk_r60 = ind["closes"][last_idx] / ind["closes"][last_idx - 60] - 1.0
            bench_r60 = hsi_ret60_map.get(ind["dates"][last_idx])
            if bench_r60 is not None:
                rs60d_vs_hsi = _clean_float((stk_r60 - bench_r60) * 100.0, 2)

        vma20_cur = ind["vol_ma20"][last_idx]
        if vma20_cur is not None and vma20_cur > 0:
            vol_ratio_20 = _clean_float(ind["vols"][last_idx] / vma20_cur, 2)

        e20_cur, e50_cur, s200_cur = ind["ema20"][last_idx], ind["ema50"][last_idx], ind["sma200"][last_idx]
        trend_aligned = bool(
            e20_cur is not None and e50_cur is not None and s200_cur is not None and e20_cur > e50_cur > s200_cur
        )
        bb_squeeze = bool(_is_bbw_squeeze(ind["bbw20"], last_idx, lookback=BBW_PCTILE_LOOKBACK))
        if last_idx >= 1:
            don55_prev = ind["don55_h"][last_idx - 1]
            donchian_55_high = bool(
                ind["vols"][last_idx] > 0 and don55_prev is not None and ind["closes"][last_idx] > don55_prev
            )
            obv60_prev = ind["obv60_h"][last_idx - 1]
            obv_60d_high = bool(
                ind["vols"][last_idx] > 0 and obv60_prev is not None and ind["obv"][last_idx] > obv60_prev
            )
        wk_c_cur, wk_e10_cur, wk_pe10_cur = (
            ind["wk_c"][last_idx],
            ind["wk_ema10"][last_idx],
            ind["wk_prev_ema10"][last_idx],
        )
        weekly_bull = bool(
            wk_c_cur is not None
            and wk_e10_cur is not None
            and wk_pe10_cur is not None
            and wk_c_cur > wk_e10_cur
            and wk_e10_cur > wk_pe10_cur
        )

        stock_ctx = {"code": code, "bars": adj_bars, "ind": ind, "universe": info}
        bar_regime = hsi_regime_map.get(latest_bar_date, current_hsi_regime)
        matched_ids: list[str] = []
        for gen_fn, specs in grouped_gens:
            events = gen_fn(stock_ctx, market_ctx) or []
            if not any(ev.bar_idx == last_idx for ev in events):
                continue
            for spec in specs:
                if spec.id == "F5a_POCKET_PIVOT":
                    pocket_pivot = True
                if not is_stale and (not spec.regime_gated or bar_regime != "bear"):
                    matched_ids.append(spec.id)
        if not is_stale and matched_ids:
            matched_ids.sort(key=lambda sid: spec_order[sid])
            triggered_strategies = matched_ids

    triggered_families = sorted({spec_by_id[sid].family for sid in triggered_strategies})

    div_entry = rsi_div_map.get(code)
    if div_entry is not None:
        rsi_div_signal = div_entry["rsiDivSignal"]
        top_div_warning = bool(div_entry["topDivWarning"])
        bottom_div_signal = bool(div_entry["bottomDivSignal"])
        rsi_div_grade = div_entry["rsiDivGrade"]
    else:
        rsi_div_signal = None
        top_div_warning = False
        bottom_div_signal = False
        rsi_div_grade = None

    suggested_entry, atr_stop, targets_1_to_3r, anti_chase_flag, dist_from_trigger_atr = _compute_trade_plan(
        raw_close_exact,
        atr14_exact,
        ind,
        triggered_strategies,
        spec_by_id,
    )

    sparkline_60d: list[float] = []
    if adj_bars:
        for b in adj_bars[-SPARKLINE_BARS:]:
            val = _round_price(b.close, b.close)
            if val is not None:
                sparkline_60d.append(val)

    sb_ccass = southbound_ccass_map.get(code)
    sb_top = southbound_top_map.get(code)
    sb_eligible = bool(sb_ccass is not None or sb_top is not None)
    sb_holding_pct = _clean_float(sb_ccass.get("sbHoldingPct"), 2) if sb_ccass else None
    sb_net_1d_m: float | None = None
    sb_net_5d_m: float | None = None
    if sb_ccass and raw_close_exact is not None and raw_close_exact > 0:
        d1 = sb_ccass.get("deltaShares1d")
        d5 = sb_ccass.get("deltaShares5d")
        if isinstance(d1, (int, float)) and not _has_share_split_event(adj_bars[-2:]):
            sb_net_1d_m = _clean_float((d1 * raw_close_exact) / 1_000_000.0, 2)
        if isinstance(d5, (int, float)) and not _has_share_split_event(adj_bars[-6:]):
            sb_net_5d_m = _clean_float((d5 * raw_close_exact) / 1_000_000.0, 2)
    sb_top_net_m = _clean_float(sb_top.get("netM"), 2) if sb_top else None

    row = {
        "code": code,
        "name": str(info.get("name") or code),
        "category": str(info.get("category") or "EQ"),
        "asOfDate": latest_bar_date,
        "rawClose": raw_close,
        "chg1dPct": chg_1d_pct,
        "chg20dPct": chg_20d_pct,
        "priceTier": price_tier,
        "avgTurnover20dHkd": avg_to_20d_hkd,
        "avgTo20M": avg_to_20m,
        "laggedAvgTo20M": lagged_avg_to_20m,
        "backtestVerifiedLiquidity": backtest_verified_liq,
        "liquidityTier": liq_tier,
        "lot": lot,
        "lotEntryCostHkd": lot_entry_cost_hkd,
        "tickSize": tick_size,
        "tickSizePct": tick_size_pct,
        "estRoundTripBps": est_rt_bps,
        "shortSell": bool(info.get("shortSell", False)),
        "mcapYi": mcap_yi,
        "mcapTier": mcap_tier,
        "pe": pe,
        "pb": pb,
        "divYield": div_yield,
        "isStale": is_stale,
        "staleDays": stale_days,
        "rsi6": rsi6,
        "rsi14": rsi14,
        "weeklyRsi14": wk_rsi14,
        "ema10": ema10,
        "ema20": ema20,
        "sma50": sma50,
        "sma200": sma200,
        "atr14": atr14_out,
        "bbWidthPctile": bb_width_pctile,
        "rs60dVsHsi": rs60d_vs_hsi,
        "volRatio20": vol_ratio_20,
        "trendAligned": trend_aligned,
        "bbSqueeze": bb_squeeze,
        "donchian55High": donchian_55_high,
        "pocketPivot": pocket_pivot,
        "obv60dHigh": obv_60d_high,
        "weeklyBull": weekly_bull,
        "triggeredStrategies": triggered_strategies,
        "triggeredFamilies": triggered_families,
        "rsiDivSignal": rsi_div_signal,
        "topDivWarning": top_div_warning,
        "bottomDivSignal": bottom_div_signal,
        "rsiDivGrade": rsi_div_grade,
        "modelLink": model_link_map.get(code),
        "suggestedEntry": suggested_entry,
        "atrStop": atr_stop,
        "targets1to3R": targets_1_to_3r,
        "antiChaseFlag": anti_chase_flag,
        "distFromTriggerAtr": dist_from_trigger_atr,
        "sparkline60d": sparkline_60d,
        "sbEligible": sb_eligible,
        "sbHoldingPct": sb_holding_pct,
        "sbNetInflow1dM": sb_net_1d_m,
        "sbNetInflow5dM": sb_net_5d_m,
        "sbTopActiveNetM": sb_top_net_m,
    }
    return row, is_stale, is_sub1, is_liq10m


def build_daily_screener(
    *,
    cache_dir: str = DEFAULT_CACHE_DIR,
    out_path: str | Path = DEFAULT_OUT_JSON,
    archive_out: str | Path | None = None,
    workers: int = 16,
    count: int = MAX_KLINE_COUNT,
    refresh: bool = False,
    offline: bool = False,
    skip_southbound: bool = False,
    skip_archive: bool = False,
    summary_json: str | Path | None = DEFAULT_SUMMARY_JSON,
    rsi_div_json: str | Path | None = DEFAULT_RSI_DIV_JSON,
    mainboard_index_json: str | Path | None = DEFAULT_MAINBOARD_INDEX_JSON,
    tech_screener_json: str | Path | None = DEFAULT_TECH_SCREENER_JSON,
    min_active: int | None = None,
    min_sub1: int | None = None,
    pretty: bool = False,
) -> dict[str, Any]:
    t0 = time.time()
    effective_count = max(260, min(MAX_KLINE_COUNT, int(count)))
    prev_daily_payload = _read_json_optional(Path(out_path))
    summary_data = _read_json_optional(Path(summary_json)) if summary_json else None
    rsi_div_data = _read_json_optional(Path(rsi_div_json)) if rsi_div_json else None
    mainboard_index_data = _read_json_optional(Path(mainboard_index_json)) if mainboard_index_json else None
    tech_screener_data = _read_json_optional(Path(tech_screener_json)) if tech_screener_json else None

    # Step 1: Load 5 benchmarks (tiny) and build regime + HSI lookup maps
    raw_benchmarks: dict[str, list[RawBar]] = {}
    benchmarks: dict[str, list[AdjustedBar]] = {}
    for bm in HKEX_BENCHMARKS:
        raw_bm = _load_one_kline(bm, cache_dir, offline=offline, refresh=refresh, count=effective_count)
        raw_benchmarks[bm] = raw_bm
        adj_bm, _ = build_multiplicative_adjusted_bars(raw_bm)
        benchmarks[bm] = adj_bm

    hsi_bars = benchmarks.get("hkHSI") or []
    hsi_regime_map: dict[str, str] = {}
    hsi_close_map: dict[str, float] = {}
    hsi_ret60_map: dict[str, float] = {}
    if hsi_bars:
        regimes = classify_hsi_regime(hsi_bars)
        hsi_closes = [b.close for b in hsi_bars]
        for idx, b in enumerate(hsi_bars):
            hsi_regime_map[b.date] = regimes[idx]
            hsi_close_map[b.date] = hsi_closes[idx]
            if idx >= 60 and hsi_closes[idx - 60] > 0.0:
                hsi_ret60_map[b.date] = hsi_closes[idx] / hsi_closes[idx - 60] - 1.0

    # Step 2: Load HKEX Main Board universe metadata (ZERO share-price floor per 2A)
    universe_items, list_date = _load_universe_meta(cache_dir, offline=offline, refresh=refresh)
    if not list_date:
        for fallback_obj in (rsi_div_data, mainboard_index_data):
            if isinstance(fallback_obj, dict) and fallback_obj.get("listDate"):
                list_date = str(fallback_obj["listDate"])
                break

    universe_items_sorted = sorted(universe_items, key=lambda x: str(x["code"]).zfill(5))

    # Step 3 (Pass 1): Streaming fetch/cache + RS score extraction (zero bar retention!)
    rs_scores_by_date: dict[str, list[tuple[float, str]]] = {}
    fallback_latest = ""
    fetch_codes = [str(item["code"]).zfill(5) for item in universe_items_sorted]

    def _pass1_one(code: str) -> tuple[str, str, list[tuple[str, float]]]:
        raw_bars = _load_one_kline(f"hk{code}", cache_dir, offline=offline, refresh=refresh, count=effective_count)
        if not raw_bars:
            return code, "", []
        adj_bars, _ = build_multiplicative_adjusted_bars(raw_bars)
        pts = _extract_xs_rs_points(adj_bars, min_avg_turnover_20d_hkd=float(MIN_AVG_TURNOVER_20D_HKD))
        return code, raw_bars[-1].date, pts

    if offline:
        # Single-threaded disk read avoids GIL thrashing on warm local cache
        for code in fetch_codes:
            c, last_dt, pts = _pass1_one(code)
            if last_dt > fallback_latest:
                fallback_latest = last_dt
            for dt, score in pts:
                rs_scores_by_date.setdefault(dt, []).append((score, c))
    else:
        max_w = max(1, int(workers))
        with ThreadPoolExecutor(max_workers=max_w) as pool:
            futs = [pool.submit(_pass1_one, code) for code in fetch_codes]
            for fut in as_completed(futs):
                c, last_dt, pts = fut.result()
                if last_dt > fallback_latest:
                    fallback_latest = last_dt
                for dt, score in pts:
                    rs_scores_by_date.setdefault(dt, []).append((score, c))

    market_latest_date = _derive_market_latest_date(raw_benchmarks, fallback_latest)

    xs_top_decile_by_date: dict[str, set[str]] = {}
    if len(universe_items_sorted) >= 10:
        for dt, scored in rs_scores_by_date.items():
            if len(scored) < 5:
                continue
            scored.sort(key=lambda x: (-x[0], x[1]))
            top_k = max(1, int(math.ceil(0.10 * len(scored))))
            xs_top_decile_by_date[dt] = {code for _, code in scored[:top_k]}
    rs_scores_by_date.clear()

    market_ctx: dict[str, Any] = {
        "hsi_regime_map": hsi_regime_map,
        "hsi_close_map": hsi_close_map,
        "hsi_ret60": hsi_ret60_map,
        "xs_top_decile_by_date": xs_top_decile_by_date,
    }
    print(f"[pass1] universe={len(universe_items_sorted)} count={effective_count} xs_dates={len(xs_top_decile_by_date)} elapsed={time.time()-t0:.1f}s", flush=True)

    # Step 3b: Official HKEX Southbound daily stats + CCASS shareholding (graceful degradation)
    southbound_summary: dict[str, Any] = {
        "status": "skipped" if skip_southbound else "unavailable",
        "source": "https://www.hkex.com.hk/eng/csm/DailyStat/",
        "ccassSource": "https://www3.hkexnews.hk/sdw/search/mutualmarket.aspx?t=hk",
        "latestDate": "",
        "ccassDate": "",
        "ccassPrev1dDate": "",
        "ccassPrev5dDate": "",
        "eligibleCount": 0,
        "sseNetInflowM": None,
        "szseNetInflowM": None,
        "totalNetInflowM": None,
        "totalTurnoverM": None,
        "buyTurnoverM": None,
        "sellTurnoverM": None,
        "cum5dNetInflowM": None,
        "cum20dNetInflowM": None,
        "dailyHistory": [],
        "topNetBuy": [],
        "topNetSell": [],
    }
    southbound_ccass_map: dict[str, dict[str, Any]] = {}
    southbound_top_map: dict[str, dict[str, Any]] = {}
    if not skip_southbound:
        try:
            sb_daily = fetch_hkex_southbound_daily_stats(
                market_latest_date,
                lookback_days=20,
                cache_dir=cache_dir,
                offline=offline,
                refresh=refresh,
            )
            southbound_top_map = sb_daily.get("topActive") or {}
            southbound_summary.update(
                {
                    "status": sb_daily.get("status", "unavailable"),
                    "source": sb_daily.get("source", southbound_summary["source"]),
                    "latestDate": sb_daily.get("latestDate", ""),
                    "sseNetInflowM": sb_daily.get("sseNetInflowM"),
                    "szseNetInflowM": sb_daily.get("szseNetInflowM"),
                    "totalNetInflowM": sb_daily.get("totalNetInflowM"),
                    "totalTurnoverM": sb_daily.get("totalTurnoverM"),
                    "buyTurnoverM": sb_daily.get("buyTurnoverM"),
                    "sellTurnoverM": sb_daily.get("sellTurnoverM"),
                    "cum5dNetInflowM": sb_daily.get("cum5dNetInflowM"),
                    "cum20dNetInflowM": sb_daily.get("cum20dNetInflowM"),
                    "dailyHistory": sb_daily.get("dailyHistory") or [],
                    "topNetBuy": sb_daily.get("topNetBuy") or [],
                    "topNetSell": sb_daily.get("topNetSell") or [],
                }
            )
        except Exception as exc:
            print(f"[southbound-daily] warning: {exc}", flush=True)
        try:
            sb_ccass = fetch_hkexnews_southbound_ccass(
                market_latest_date,
                cache_dir=cache_dir,
                offline=offline,
                refresh=refresh,
            )
            southbound_ccass_map = sb_ccass.get("byCode") or {}
            southbound_summary["ccassDate"] = sb_ccass.get("latestDate", "")
            southbound_summary["ccassPrev1dDate"] = sb_ccass.get("prev1dDate", "")
            southbound_summary["ccassPrev5dDate"] = sb_ccass.get("prev5dDate", "")
            southbound_summary["eligibleCount"] = int(sb_ccass.get("eligibleCount") or 0)
            if southbound_summary["status"] != "ok" and sb_ccass.get("status") == "ok":
                southbound_summary["status"] = "ccass_only"
        except Exception as exc:
            print(f"[southbound-ccass] warning: {exc}", flush=True)
        print(
            f"[southbound] status={southbound_summary['status']} date={southbound_summary['latestDate']} "
            f"netM={southbound_summary['totalNetInflowM']} ccassDate={southbound_summary['ccassDate']} "
            f"eligible={southbound_summary['eligibleCount']} elapsed={time.time()-t0:.1f}s",
            flush=True,
        )

    regime_section = _build_regime_section(benchmarks, summary_data)
    current_hsi_regime = str(regime_section.get("regime") or "sideways")
    rsi_div_map = _load_rsi_divergence_map(rsi_div_data)
    model_link_map = _load_model_link_map(mainboard_index_data, tech_screener_data)
    grouped_gens = _group_unique_generators()
    spec_by_id = {spec.id: spec for spec in STRATEGY_REGISTRY}
    spec_order = {spec.id: i for i, spec in enumerate(STRATEGY_REGISTRY)}

    # Step 4 (Pass 2): Stream one stock at a time from local disk cache for indicators & F1-F7
    stock_rows: list[dict[str, Any]] = []
    active_count = 0
    stale_count = 0
    sub1_hkd_count = 0
    liquid_10m_count = 0
    sb_eligible_count = 0

    for item in universe_items_sorted:
        code = str(item["code"]).zfill(5)
        raw_bars = _read_cached_kline(cache_dir, f"hk{code}", count=effective_count)
        row, is_stale, is_sub1, is_liq10m = _process_single_stock(
            item,
            raw_bars,
            market_latest_date=market_latest_date,
            market_ctx=market_ctx,
            current_hsi_regime=current_hsi_regime,
            rsi_div_map=rsi_div_map,
            model_link_map=model_link_map,
            southbound_ccass_map=southbound_ccass_map,
            southbound_top_map=southbound_top_map,
            grouped_gens=grouped_gens,
            spec_by_id=spec_by_id,
            spec_order=spec_order,
        )
        stock_rows.append(row)
        if row["sbEligible"]:
            sb_eligible_count += 1
        if is_sub1:
            sub1_hkd_count += 1
        if is_stale:
            stale_count += 1
        else:
            active_count += 1
            if is_liq10m:
                liquid_10m_count += 1

    print(f"[pass2] processed={len(stock_rows)} sbEligible={sb_eligible_count} elapsed={time.time()-t0:.1f}s", flush=True)

    # Active first -> triggered strategy count desc -> 20D avg turnover desc -> code asc
    stock_rows.sort(
        key=lambda row: (
            1 if row["isStale"] else 0,
            -len(row["triggeredStrategies"]),
            -(row["avgTurnover20dHkd"] or 0.0),
            row["code"],
        )
    )

    # Step 4b: Delisted & long-suspended archive sync (append-only, survivorship mitigation)
    delisted_archive_count = 0
    if archive_out and not skip_archive:
        try:
            arch_payload = sync_delisted_archive(
                active_universe_items=universe_items_sorted,
                prev_daily_payload=prev_daily_payload if isinstance(prev_daily_payload, dict) else None,
                current_daily_rows=stock_rows,
                archive_path=archive_out,
                cache_dir=cache_dir,
                offline=offline,
                refresh_registry=refresh,
                workers=max(1, min(int(workers), 20)),
                as_of_date=market_latest_date,
            )
            delisted_archive_count = int(arch_payload.get("meta", {}).get("inBacktestWindowCount") or 0)
            print(
                f"[archive] registry={arch_payload['meta']['totalRegistryDelisted']} "
                f"reused={arch_payload['meta']['reusedCodeCount']} "
                f"inWindow={delisted_archive_count} "
                f"longSusp={arch_payload['meta']['longSuspendedCount']} "
                f"out={archive_out} elapsed={time.time()-t0:.1f}s",
                flush=True,
            )
        except Exception as exc:
            print(f"[archive] warning: {exc}", flush=True)
    elif not skip_archive:
        sibling_arch = Path(out_path).parent / "hkex-delisted-archive.json"
        if sibling_arch.is_file():
            try:
                sibling_data = json.loads(sibling_arch.read_text(encoding="utf-8"))
                delisted_archive_count = int(
                    sibling_data.get("meta", {}).get("inBacktestWindowCount") or 0
                )
            except Exception as exc:
                print(f"[archive] sibling read warning: {exc}", flush=True)

    backtest_verified_trigger_count = sum(
        1 for r in stock_rows if len(r["triggeredStrategies"]) > 0 and bool(r["backtestVerifiedLiquidity"])
    )
    exploratory_illiquid_trigger_count = sum(
        1 for r in stock_rows if len(r["triggeredStrategies"]) > 0 and not bool(r["backtestVerifiedLiquidity"])
    )

    generated_at_hkt = datetime.datetime.now(HKT).strftime("%Y-%m-%d %H:%M HKT")
    payload: dict[str, Any] = {
        "meta": {
            "schemaVersion": SCHEMA_VERSION,
            "asOfDate": market_latest_date,
            "generatedAtHkt": generated_at_hkt,
            "listDate": list_date,
            "dataSource": TENCENT_KLINE_URL,
            "totalMainBoard": len(stock_rows),
            "totalMainboardActive": active_count,
            "staleCount": stale_count,
            "sub1HkdCount": sub1_hkd_count,
            "liquid10mCount": liquid_10m_count,
            "backtestVerifiedTriggerCount": backtest_verified_trigger_count,
            "exploratoryIlliquidTriggerCount": exploratory_illiquid_trigger_count,
            "southboundEligibleCount": sb_eligible_count,
            "delistedArchiveCount": delisted_archive_count,
            "minAvgTurnover20dHkd": MIN_AVG_TURNOVER_20D_HKD,
            "minPriceHkd": None,
            "priceFloorRemoved": True,
        },
        "regime": regime_section,
        "southbound": southbound_summary,
        "stocks": stock_rows,
    }

    validate_daily_payload(payload, min_active=min_active, min_sub1=min_sub1)
    _atomic_write_json(Path(out_path), payload, indent=2 if pretty else None)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Daily HKEX Main Board Quantitative Screener Pipeline (Pure Python 3.12 Stdlib)"
    )
    parser.add_argument(
        "--cache-dir",
        default=DEFAULT_CACHE_DIR,
        help=f"External cache directory for HKEX universe & kline JSONs (default: {DEFAULT_CACHE_DIR})",
    )
    parser.add_argument(
        "--out",
        default=str(DEFAULT_OUT_JSON),
        help=f"Output JSON path (default: {DEFAULT_OUT_JSON})",
    )
    parser.add_argument(
        "--archive-out",
        default=None,
        help=f"Optional output path for delisted/long-suspended archive JSON (e.g. {DEFAULT_ARCHIVE_JSON})",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=16,
        help="Max concurrent threads when fetching live klines on cold cache",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=MAX_KLINE_COUNT,
        help=f"Trading days per stock to fetch/read (clamped to 260..{MAX_KLINE_COUNT}, default: {MAX_KLINE_COUNT})",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Bypass disk cache and refresh universe + klines from live endpoints",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Read strictly from --cache-dir without making any network requests",
    )
    parser.add_argument(
        "--skip-southbound",
        action="store_true",
        help="Skip HKEX Southbound daily stats and CCASS shareholding enrichment",
    )
    parser.add_argument(
        "--skip-archive",
        action="store_true",
        help="Skip HKEXnews delisted archive synchronization",
    )
    parser.add_argument(
        "--summary-json",
        default=str(DEFAULT_SUMMARY_JSON),
        help="Path to hkex-backtest-summary.json for regime/strategy alignment",
    )
    parser.add_argument(
        "--rsi-div-json",
        default=str(DEFAULT_RSI_DIV_JSON),
        help="Path to hkex-rsi-divergence.json for divergence alert merge",
    )
    parser.add_argument(
        "--mainboard-index-json",
        default=str(DEFAULT_MAINBOARD_INDEX_JSON),
        help="Path to hkex-mainboard-index.json for modelLink merge",
    )
    parser.add_argument(
        "--tech-screener-json",
        default=str(DEFAULT_TECH_SCREENER_JSON),
        help="Path to tech-screener.json for supplemental modelLink merge",
    )
    parser.add_argument(
        "--min-active",
        type=int,
        default=None,
        help="Optional sanity gate requiring totalMainboardActive > this value",
    )
    parser.add_argument(
        "--min-sub1",
        type=int,
        default=None,
        help="Optional sanity gate requiring sub1HkdCount > this value",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Pretty-print output JSON with 2-space indentation",
    )
    args = parser.parse_args(argv)

    payload = build_daily_screener(
        cache_dir=args.cache_dir,
        out_path=args.out,
        archive_out=args.archive_out,
        workers=args.workers,
        count=args.count,
        refresh=args.refresh,
        offline=args.offline,
        skip_southbound=args.skip_southbound,
        skip_archive=args.skip_archive,
        summary_json=args.summary_json,
        rsi_div_json=args.rsi_div_json,
        mainboard_index_json=args.mainboard_index_json,
        tech_screener_json=args.tech_screener_json,
        min_active=args.min_active,
        min_sub1=args.min_sub1,
        pretty=args.pretty,
    )
    m = payload["meta"]
    print(
        f"DONE asOfDate={m['asOfDate']} total={m['totalMainBoard']} "
        f"active={m['totalMainboardActive']} stale={m['staleCount']} "
        f"sub1Hkd={m['sub1HkdCount']} liquid10m={m['liquid10mCount']} "
        f"sbEligible={m['southboundEligibleCount']} delistedInWin={m['delistedArchiveCount']} "
        f"regime={payload['regime']['regime']} out={args.out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
