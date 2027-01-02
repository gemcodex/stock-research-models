#!/usr/bin/env python3
"""CLI Runner: HKEX 8-Year Empirical Technical Analysis Backtest (Pure Python 3.12 Stdlib).

Fetches/reads cached 2,000-bar raw HKEX Main Board OHLCV + corporate actions via
``proxy.finance.qq.com``, builds multiplicative total-return adjusted bars, executes
all 24 pre-registered strategies across F1-F7 (NO >= 1 HKD share-price floor per 2A
amendment; lagged 20D ADT >= 10,000,000 HKD gate; 50/75/100 bps cost stress), computes
Bailey & Lopez de Prado (2014) DSR, Newey-West HAC t-stat, and 3 baselines, and writes
strict RFC 8259 JSON summary to ``--output-json``.
"""

from __future__ import annotations

import argparse
from bisect import bisect_right
import datetime
import json
import math
from pathlib import Path
import sys
from typing import Any

# Ensure repo scripts/ is importable when invoked directly as `python3 scripts/run_hkex_backtest.py`
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from hkex_backtest.data_loader import (
    DEFAULT_CACHE_DIR,
    TENCENT_KLINE_URL,
    load_full_dataset,
    load_full_dataset_with_delisted,
)
from hkex_backtest.engine import BacktestConfig, build_market_context, simulate_strategy
from hkex_backtest.indicators import sma
from hkex_backtest.portfolio import (
    IMPACT_MODES,
    RANK_MODES,
    SIZING_MODES,
    backfill_tape_atr14_from_cache,
    build_portfolio_audit_tables,
    build_portfolio_oos_tape,
)
from hkex_backtest.stats import (
    _norm_cdf,
    compute_baselines,
    deflated_sharpe_ratio,
    evaluate_promotion_gate,
    newey_west_tstat,
)
from hkex_backtest.strategies import (
    STRATEGY_REGISTRY,
    build_stock_indicators,
    classify_hsi_regime,
    evaluate_bearish_risk_signals,
)

HKT = datetime.timezone(datetime.timedelta(hours=8))

_FORK_CTX: dict[str, Any] = {}


def _run_strategy_fork_worker(idx: int) -> tuple[int, Any]:
    spec = STRATEGY_REGISTRY[idx]
    res = simulate_strategy(
        spec,
        _FORK_CTX["eval_dataset"],
        _FORK_CTX["config"],
        market_ctx=_FORK_CTX["market_ctx"],
        precomputed_ind=_FORK_CTX["precomputed_ind"],
    )
    return idx, res


def _atomic_write_json(path: Path, data: Any, *, compact: bool = False) -> None:
    import os

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    if compact:
        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
    else:
        encoded = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False, sort_keys=False) + "\n"
    tmp.write_text(encoded, encoding="utf-8")
    os.chmod(tmp, 0o644)
    tmp.replace(path)


def _summarize_current_regime(benchmarks: dict[str, list[Any]], strategy_rows: list[dict[str, Any]]) -> dict[str, Any]:
    hsi = benchmarks.get("hkHSI") or []
    hstech = benchmarks.get("hkHSTECH") or []

    def _bench_info(bars: list[Any]) -> dict[str, Any]:
        if not bars:
            return {"regime": "sideways", "latestDate": "", "close": 0.0, "sma50": 0.0, "sma200": 0.0, "ret60d": 0.0}
        closes = [float(b.close) for b in bars]
        s50 = sma(closes, 50)
        s200 = sma(closes, 200)
        reg = classify_hsi_regime(bars)[-1]
        ret60 = (closes[-1] / closes[-61] - 1.0) if len(closes) >= 61 and closes[-61] > 0 else 0.0
        return {
            "regime": reg,
            "latestDate": bars[-1].date,
            "close": round(closes[-1], 2),
            "sma50": round(s50[-1], 2) if s50[-1] is not None else 0.0,
            "sma200": round(s200[-1], 2) if s200[-1] is not None else 0.0,
            "ret60d": round(ret60, 6),
        }

    hsi_info = _bench_info(hsi)
    hstech_info = _bench_info(hstech)
    active_ids = [
        r["id"]
        for r in strategy_rows
        if r["promotionStatus"] in {"verified", "watch"}
        and (hsi_info["regime"] != "bear" or not r["regimeGated"])
    ][:5]
    return {
        "regime": hsi_info["regime"],
        "hsi": hsi_info,
        "hstech": hstech_info,
        "recommendedActiveStrategies": active_ids,
    }


def _aggregate_daily_returns(trades: list[Any], bps_key: str = "50") -> list[float]:
    by_date: dict[str, list[float]] = {}
    for t in trades:
        by_date.setdefault(t.exit_date, []).append(t.net_returns[bps_key])
    return [sum(by_date[d]) / len(by_date[d]) for d in sorted(by_date.keys())]


def _build_sorted_bench_series(bars: list[Any]) -> tuple[list[str], list[float]]:
    pairs: dict[str, float] = {}
    for b in bars:
        dt = str(b.get("date", "")) if isinstance(b, dict) else str(getattr(b, "date", ""))
        c = b.get("close", 0.0) if isinstance(b, dict) else getattr(b, "close", 0.0)
        if dt and isinstance(c, (int, float)) and not isinstance(c, bool):
            cf = float(c)
            if math.isfinite(cf) and cf > 0.0:
                pairs[dt] = cf
    sorted_dates = sorted(pairs.keys())
    return sorted_dates, [pairs[d] for d in sorted_dates]


def _horizon_benchmark_return(
    bench_dates: list[str],
    bench_closes: list[float],
    entry_date: str,
    exit_date: str,
) -> float:
    if not bench_dates or not bench_closes:
        return 0.0
    idx_entry = bisect_right(bench_dates, entry_date) - 1
    idx_exit = bisect_right(bench_dates, exit_date) - 1
    if idx_entry < 0 or idx_exit < 0:
        return 0.0
    c_entry = bench_closes[idx_entry]
    c_exit = bench_closes[idx_exit]
    if c_entry > 0.0 and c_exit > 0.0 and math.isfinite(c_entry) and math.isfinite(c_exit):
        return c_exit / c_entry - 1.0
    return 0.0


def run_backtest(
    cache_dir: str,
    output_json: str,
    output_trades_dir: str | None = None,
    output_portfolio_json: str | None = None,
    include_delisted_archive: str | None = None,
    baseline_summary_json: str | Path | None = None,
    workers: int = 16,
    refresh: bool = False,
    sample_codes: list[str] | None = None,
) -> dict[str, Any]:
    config = BacktestConfig()
    if include_delisted_archive:
        dataset = load_full_dataset_with_delisted(
            cache_dir=cache_dir,
            max_workers=workers,
            refresh=refresh,
            limit_codes=sample_codes,
            delisted_archive_path=include_delisted_archive,
        )
    else:
        dataset = load_full_dataset(
            cache_dir=cache_dir,
            max_workers=workers,
            refresh=refresh,
            limit_codes=sample_codes,
        )

    stocks = dataset["stocks"]
    benchmarks = dataset["benchmarks"]
    anomalies = dataset["anomalies"]

    # Precompute causal indicator arrays once per stock that ever reaches lagged 20D ADT >= threshold
    # (mathematically lossless: stocks with 0 eligible days can never trigger trades or risk alerts).
    import multiprocessing as _mp
    import os as _os
    import threading as _threading
    import time as _time

    t_start = _time.time()
    precomputed_ind: dict[str, dict[str, Any]] = {}
    filtered_stocks: dict[str, list[Any]] = {}
    for code, bars in stocks.items():
        if len(bars) < 22:
            continue
        amounts = [float(b.amount_hkd) for b in bars]
        prefix = [0.0]
        for a in amounts:
            prefix.append(prefix[-1] + a)
        ever_eligible = any(
            bars[t].volume > 0.0 and ((prefix[t] - prefix[t - 20]) / 20.0) >= config.min_avg_turnover_20d_hkd
            for t in range(20, len(bars))
        )
        if ever_eligible:
            filtered_stocks[code] = bars
            ind = build_stock_indicators(bars)
            ind["amounts"] = amounts
            ind["prefix_amt"] = prefix
            ind["raw_closes"] = [float(b.raw_close) for b in bars]
            ind["raw_opens"] = [float(b.raw_open) for b in bars]
            precomputed_ind[code] = ind

    print(
        f"[stage] precomputed {len(precomputed_ind)}/{len(stocks)} ever-eligible stocks in {_time.time() - t_start:.1f}s",
        flush=True,
    )
    eval_dataset = {**dataset, "stocks": filtered_stocks}
    market_ctx = build_market_context(eval_dataset, config, precomputed_ind=precomputed_ind)
    print(f"[stage] market_ctx built in {_time.time() - t_start:.1f}s", flush=True)
    baselines = compute_baselines(eval_dataset, config, seed=42)
    print(f"[stage] baselines built in {_time.time() - t_start:.1f}s", flush=True)

    raw_results = []
    per_strategy_oos_returns: list[list[float]] = []
    per_strategy_per_period_sr: list[float] = []
    max_eligible_stock_days = 0

    n_strats = len(STRATEGY_REGISTRY)
    use_fork_pool = (
        _os.name == "posix"
        and len(filtered_stocks) > 50
        and _threading.active_count() == 1
        and n_strats >= 4
    )
    sim_by_idx: dict[int, Any] = {}
    if use_fork_pool:
        n_procs = max(2, min(_os.cpu_count() or 2, 4))
        _FORK_CTX.clear()
        _FORK_CTX.update(
            {
                "eval_dataset": eval_dataset,
                "config": config,
                "market_ctx": market_ctx,
                "precomputed_ind": precomputed_ind,
            }
        )
        try:
            ctx = _mp.get_context("fork")
            with ctx.Pool(processes=n_procs) as pool:
                for done, (idx, res) in enumerate(
                    pool.imap_unordered(_run_strategy_fork_worker, range(n_strats)),
                    start=1,
                ):
                    sim_by_idx[idx] = res
                    spec = STRATEGY_REGISTRY[idx]
                    print(
                        f"[stage] simulated {done}/{n_strats} {spec.id} trades={len(res.trades)} elapsed={_time.time() - t_start:.1f}s",
                        flush=True,
                    )
        finally:
            _FORK_CTX.clear()
    else:
        for idx, spec in enumerate(STRATEGY_REGISTRY):
            res = simulate_strategy(
                spec,
                eval_dataset,
                config,
                market_ctx=market_ctx,
                precomputed_ind=precomputed_ind,
            )
            sim_by_idx[idx] = res
            print(
                f"[stage] simulated {idx + 1}/{n_strats} {spec.id} trades={len(res.trades)} elapsed={_time.time() - t_start:.1f}s",
                flush=True,
            )

    for idx, spec in enumerate(STRATEGY_REGISTRY):
        res = sim_by_idx[idx]
        raw_results.append((spec, res))
        if res.eligible_stock_days > max_eligible_stock_days:
            max_eligible_stock_days = res.eligible_stock_days
        oos_trades = [t for t in res.trades if t.split == "OOS"]
        daily_rets = _aggregate_daily_returns(oos_trades, "50")
        per_strategy_oos_returns.append(daily_rets)
        if len(daily_rets) >= 2:
            m = sum(daily_rets) / len(daily_rets)
            v = sum((r - m) ** 2 for r in daily_rets) / (len(daily_rets) - 1)
            per_strategy_per_sr = (m / math.sqrt(v)) if v > 0 else 0.0
        else:
            per_strategy_per_sr = 0.0
        per_strategy_per_period_sr.append(per_strategy_per_sr)

    n_trials = len(STRATEGY_REGISTRY)
    if len(per_strategy_per_period_sr) >= 2:
        sr_mean = sum(per_strategy_per_period_sr) / len(per_strategy_per_period_sr)
        var_sr_trials = sum((s - sr_mean) ** 2 for s in per_strategy_per_period_sr) / (
            len(per_strategy_per_period_sr) - 1
        )
    else:
        var_sr_trials = 0.0

    # Sorted benchmark series for horizon-matched excess-return Newey-West HAC
    hsi_dates, hsi_closes = _build_sorted_bench_series(list(benchmarks.get("hkHSI") or []))
    raw_2800_bars = (
        benchmarks.get("hk02800")
        or (dataset.get("stocks") or {}).get("02800")
        or benchmarks.get("02800")
        or []
    )
    d2800, c2800 = _build_sorted_bench_series(list(raw_2800_bars))
    has_2800 = len(d2800) >= 2
    prim_dates, prim_closes = (d2800, c2800) if has_2800 else (hsi_dates, hsi_closes)
    nw_bench_label = "02800_horizon_matched" if has_2800 else "hkHSI_horizon_matched"

    trades_out_path = Path(output_trades_dir) if output_trades_dir else None
    strategy_rows: list[dict[str, Any]] = []

    for (spec, res), oos_rets in zip(raw_results, per_strategy_oos_returns):
        dsr_info = deflated_sharpe_ratio(oos_rets, n_trials=n_trials, var_sr_trials=var_sr_trials)
        clean_oos = [float(r) for r in oos_rets if math.isfinite(float(r))]
        n_oos = len(clean_oos)
        denom_ac = 0.0
        if n_oos >= 3:
            m_oos = sum(clean_oos) / n_oos
            diffs_oos = [r - m_oos for r in clean_oos]
            denom_ac = sum(d * d for d in diffs_oos)
            if denom_ac > 0.0:
                num_ac = sum(diffs_oos[k] * diffs_oos[k - 1] for k in range(1, n_oos))
                rho1 = num_ac / denom_ac
            else:
                rho1 = 0.0
        else:
            rho1 = 0.0
        if n_oos >= 2:
            n_eff = max(2.0, min(float(n_oos), n_oos * (1.0 - rho1) / max(0.05, 1.0 + rho1)))
        else:
            n_eff = float(n_oos)
        sr_v = dsr_info["sr"]
        sr0_v = dsr_info["sr_0"]
        skew_v = dsr_info["skew"]
        kurt_v = dsr_info["kurtosis"]
        denom_sq_eff = 1.0 - skew_v * sr_v + ((kurt_v - 1.0) / 4.0) * (sr_v * sr_v)
        denom_eff = math.sqrt(max(denom_sq_eff, 1e-12))
        if n_eff >= 2.0 and dsr_info["n_obs"] >= 2.0 and not (dsr_info["sr"] == 0.0 and dsr_info["dsr"] == 0.0):
            z_eff = (sr_v - sr0_v) * math.sqrt(max(1.0, n_eff - 1.0)) / denom_eff
            dsr_eff = _norm_cdf(z_eff)
        else:
            dsr_eff = 0.0

        oos_trades = [t for t in res.trades if t.split == "OOS"]
        # Horizon-matched excess returns averaged by chronological exit date
        by_dt_prim: dict[str, list[float]] = {}
        by_dt_hsi: dict[str, list[float]] = {}
        for t in oos_trades:
            r_net = t.net_returns["50"]
            ret_prim = _horizon_benchmark_return(prim_dates, prim_closes, t.entry_date, t.exit_date)
            ret_hsi = _horizon_benchmark_return(hsi_dates, hsi_closes, t.entry_date, t.exit_date)
            by_dt_prim.setdefault(t.exit_date, []).append(r_net - ret_prim)
            by_dt_hsi.setdefault(t.exit_date, []).append(r_net - ret_hsi)
        excess_prim = [sum(by_dt_prim[d]) / len(by_dt_prim[d]) for d in sorted(by_dt_prim.keys())]
        excess_hsi = [sum(by_dt_hsi[d]) / len(by_dt_hsi[d]) for d in sorted(by_dt_hsi.keys())]
        nw_t = newey_west_tstat(excess_prim) if len(excess_prim) >= 3 else 0.0
        nw_t_hsi = newey_west_tstat(excess_hsi) if len(excess_hsi) >= 3 else 0.0
        gate = evaluate_promotion_gate(
            res.oos_metrics,
            dsr=dsr_info["dsr"],
            nw_tstat=nw_t,
            baselines=baselines,
        )

        if trades_out_path is not None:
            _atomic_write_json(
                trades_out_path / f"{spec.id}.json",
                [
                    {
                        "code": t.code,
                        "signalDate": t.signal_date,
                        "entryDate": t.entry_date,
                        "exitDate": t.exit_date,
                        "entryPrice": t.entry_price,
                        "exitPrice": t.exit_price,
                        "rawEntryPrice": t.raw_entry_price,
                        "holdDays": t.hold_days,
                        "exitReason": t.exit_reason,
                        "priceTier": t.price_tier,
                        "mcapTier": t.mcap_tier,
                        "regime": t.regime,
                        "split": t.split,
                        "grossReturn": t.gross_return,
                        "netReturns": t.net_returns,
                    }
                    for t in res.trades
                ],
            )

        strategy_rows.append(
            {
                "id": spec.id,
                "family": spec.family,
                "nameZh": spec.name_zh,
                "horizon": spec.horizon,
                "regimeGated": spec.regime_gated,
                "maxHoldDays": spec.max_hold_days,
                "stopAtrMult": spec.stop_atr_mult,
                "targetRMult": spec.target_r_mult,
                "promotionStatus": gate["status"],
                "promotionLabelZh": gate["labelZh"],
                "promotionChecks": gate["checks"],
                "isMetrics": res.is_metrics,
                "oosMetrics": res.oos_metrics,
                "dsr": round(dsr_info["dsr"], 6),
                "dsrDetails": {
                    "srPerPeriod": round(dsr_info["sr"], 6),
                    "sr0Threshold": round(dsr_info["sr_0"], 6),
                    "skew": round(dsr_info["skew"], 4),
                    "pearsonKurtosis": round(dsr_info["kurtosis"], 4),
                    "zScore": round(dsr_info["z"], 4),
                    "nObs": int(dsr_info["n_obs"]),
                    "lag1Autocorr": round(rho1, 4),
                    "effectiveSampleSize": round(n_eff, 1),
                    "dsrEffective": round(dsr_eff, 6),
                },
                "neweyWestTstat": round(nw_t, 4),
                "neweyWestBenchmark": nw_bench_label,
                "neweyWestTstatVsHsi": round(nw_t_hsi, 4),
                "regimeBreakdown": res.regime_breakdown,
                "priceTierBreakdown": res.price_tier_breakdown,
                "mcapTierBreakdown": res.mcap_tier_breakdown,
                "concentrationAudit": res.concentration_audit,
            }
        )

    status_rank = {"verified": 0, "watch": 1, "ineffective": 2}
    strategy_rows.sort(
        key=lambda r: (
            status_rank.get(r["promotionStatus"], 9),
            -r["dsr"],
            -r["oosMetrics"]["expectancy"],
            r["id"],
        )
    )

    anomaly_counts: dict[str, int] = {}
    for _, alist in anomalies.items():
        for a in alist:
            t_key = str(a.get("type", "other"))
            anomaly_counts[t_key] = anomaly_counts.get(t_key, 0) + 1

    risk_signals = evaluate_bearish_risk_signals(
        eval_dataset,
        min_avg_turnover_20d_hkd=config.min_avg_turnover_20d_hkd,
        min_price_hkd=config.min_price_hkd,
        oos_start=config.oos_start,
        oos_end=config.oos_end,
        precomputed_ind=precomputed_ind,
    )
    print(f"[stage] strategies + risk_signals done in {_time.time() - t_start:.1f}s", flush=True)

    now_hkt = datetime.datetime.now(HKT).strftime("%Y-%m-%d %H:%M HKT")
    summary: dict[str, Any] = {
        "meta": {
            "generatedAtHkt": now_hkt,
            "schemaVersion": "1.0.0",
            "dataSource": TENCENT_KLINE_URL,
            "adjustmentMethod": "multiplicative_total_return",
            "universeRule": {
                "minAvgTurnover20dHkd": config.min_avg_turnover_20d_hkd,
                "minPriceHkd": None,
                "priceFloorRemoved": True,
            },
            "universeRuleNoteZh": "依最新拍板（2A 修訂），僅設 20 日均成交額達 1,000 萬港元流動性門檻，徹底取消股價至少 1 港元限制。",
            "costStressBps": [50, 75, 100],
            "statutoryOneWayRate2026": 0.001127,
            "statutoryRoundTripRate2026": 0.002254,
            "splits": {
                "isStart": config.is_start,
                "isEnd": config.is_end,
                "purgeDays": config.purge_days,
                "oosStart": config.oos_start,
                "oosEnd": config.oos_end,
            },
            "totalStocksInUniverse": dataset["meta"]["universe_count"],
            "totalStocksFetched": dataset["meta"]["stocks_loaded"],
            "activeStocksCount": dataset["meta"]["active_stocks_count"],
            "staleStocksCount": dataset["meta"]["stale_stocks_count"],
            "sub1HkdStocksInUniverse": dataset["meta"]["sub1_hkd_count"],
            "totalEligibleStockDays": max_eligible_stock_days,
            "totalTrialsN": n_trials,
            "varSrAcrossTrials": round(var_sr_trials, 8),
            "survivorshipDisclosureZh": (
                "本回測股票池採用現行港交所主板證券名單（含 HKD 股本及房託），未包含 2018 年至 2026 年間已除牌或私有化股份，"
                "存在倖存者偏差（Survivorship Bias），真實歷史長倉年化回報可能低於回測數字；判讀時應著重樣本外相對基準表現與成本壓力測試。"
            ),
            "anomalySummary": {
                "total": dataset["meta"]["total_anomalies"],
                "byType": dict(sorted(anomaly_counts.items())),
            },
        },
        "currentRegime": _summarize_current_regime(benchmarks, strategy_rows),
        "baselines": baselines,
        "strategies": strategy_rows,
        "riskSignals": risk_signals,
    }

    if include_delisted_archive:
        uni_map = dataset.get("universe") or {}
        delisted_codes_all = {c for c, info in uni_map.items() if info.get("isDelisted")}
        delisted_eligible_count = sum(1 for c in filtered_stocks if c in delisted_codes_all)
        delisted_included_count = int(dataset["meta"].get("delisted_included_count") or len(delisted_codes_all))
        delisted_loaded_count = int(dataset["meta"].get("delisted_loaded_count") or 0)
        active_mb_count = int(dataset["meta"].get("active_mainboard_count") or (dataset["meta"]["universe_count"] - delisted_included_count))

        summary["meta"]["activeMainBoardCount"] = active_mb_count
        summary["meta"]["delistedIncludedCount"] = delisted_included_count
        summary["meta"]["delistedLoadedCount"] = delisted_loaded_count
        summary["meta"]["delistedEligibleCount"] = delisted_eligible_count
        summary["meta"]["survivorshipMitigated"] = True
        summary["meta"]["survivorshipDisclosureZh"] = (
            f"本回測已納入披露易官方非重用已除牌主板股共 {delisted_included_count} 隻"
            f"（成功讀取歷史 K 線 {delisted_loaded_count} 隻、具合格流動性 {delisted_eligible_count} 隻）"
            "以緩解倖存者偏差（Survivorship Bias）；仍須留意 172 個現役重用代碼未能歸入，"
            "以及清盤退市對比私有化要約的殘餘偏差（最後交易日平倉記為 delisted_last_bar）。"
        )

        baseline_e50_by_id: dict[str, float] = {}
        if baseline_summary_json and Path(baseline_summary_json).is_file():
            try:
                base_data = json.loads(Path(baseline_summary_json).read_text(encoding="utf-8"))
                for br in base_data.get("strategies") or []:
                    sid_b = str(br.get("id") or "")
                    oos_m = br.get("oosMetrics") or {}
                    if sid_b and isinstance(oos_m.get("expectancy"), (int, float)):
                        baseline_e50_by_id[sid_b] = float(oos_m["expectancy"])
            except (OSError, ValueError):
                pass

        res_by_id = {spec.id: res for spec, res in raw_results}
        total_delisted_is = 0
        total_delisted_oos = 0
        total_delisted_last_bar_oos = 0
        strategy_deltas: list[dict[str, Any]] = []
        for row in strategy_rows:
            sid = row["id"]
            res_obj = res_by_id.get(sid)
            d_is = 0
            d_oos = 0
            d_last_oos = 0
            if res_obj is not None:
                for tr in res_obj.trades:
                    if tr.code in delisted_codes_all:
                        if tr.split == "IS":
                            d_is += 1
                        elif tr.split == "OOS":
                            d_oos += 1
                            if tr.exit_reason == "delisted_last_bar":
                                d_last_oos += 1
            total_delisted_is += d_is
            total_delisted_oos += d_oos
            total_delisted_last_bar_oos += d_last_oos
            cur_e50 = float(row["oosMetrics"].get("expectancy") or 0.0)
            base_e50 = baseline_e50_by_id.get(sid)
            delta_bps = round((cur_e50 - base_e50) * 10_000.0, 2) if base_e50 is not None else None
            strategy_deltas.append(
                {
                    "id": sid,
                    "nameZh": row["nameZh"],
                    "activeOosE50": round(base_e50, 6) if base_e50 is not None else None,
                    "withDelistedOosE50": round(cur_e50, 6),
                    "deltaBps": delta_bps,
                    "delistedOosTrades": d_oos,
                    "delistedLastBarOos": d_last_oos,
                }
            )

        summary["survivorshipAudit"] = {
            "delistedIncludedCount": delisted_included_count,
            "delistedLoadedCount": delisted_loaded_count,
            "delistedEligibleCount": delisted_eligible_count,
            "totalDelistedTradesIs": total_delisted_is,
            "totalDelistedTradesOos": total_delisted_oos,
            "totalDelistedLastBarOos": total_delisted_last_bar_oos,
            "strategyDeltas": strategy_deltas,
        }

    if output_portfolio_json:
        tape = build_portfolio_oos_tape(
            raw_results,
            benchmarks,
            config,
            hsi_regime_map=market_ctx.get("hsi_regime_map"),
        )
        _atomic_write_json(Path(output_portfolio_json), tape, compact=True)
        print(
            f"[stage] portfolio_oos_tape days={tape['meta']['tradingDays']} "
            f"trades={tape['meta']['totalOosTrades']} out={output_portfolio_json}",
            flush=True,
        )
        audits = build_portfolio_audit_tables(tape)
        if "survivorshipAudit" in summary:
            summary["survivorshipAudit"]["portfolioRankAudit"] = audits["portfolioRankAudit"]
            summary["survivorshipAudit"]["portfolioScalabilityAudit"] = audits["portfolioScalabilityAudit"]
            summary["survivorshipAudit"]["portfolioSizingAudit"] = audits["portfolioSizingAudit"]
        else:
            summary["portfolioRankAudit"] = audits["portfolioRankAudit"]
            summary["portfolioScalabilityAudit"] = audits["portfolioScalabilityAudit"]
            summary["portfolioSizingAudit"] = audits["portfolioSizingAudit"]

    _atomic_write_json(Path(output_json), summary)
    return summary


def refresh_portfolio_audit_only(
    *,
    output_json: str,
    output_portfolio_json: str,
    cache_dir: str = DEFAULT_CACHE_DIR,
) -> dict[str, Any]:
    """Upgrade existing OOS tape metadata to v1.3.0, backfill ATR14 column, and refresh v5 audit tables."""
    tape_path = Path(output_portfolio_json)
    summary_path = Path(output_json)
    if not tape_path.is_file():
        raise FileNotFoundError(f"Missing portfolio tape: {tape_path}")
    if not summary_path.is_file():
        raise FileNotFoundError(f"Missing summary JSON: {summary_path}")

    tape = json.loads(tape_path.read_text(encoding="utf-8"))
    summary = json.loads(summary_path.read_text(encoding="utf-8"))

    needs_atr = any(
        (not isinstance(col.get("a"), list)) or len(col.get("a") or []) != len(col.get("e") or [])
        for col in (tape.get("strategies") or {}).values()
    )
    if needs_atr:
        stats = backfill_tape_atr14_from_cache(tape, cache_dir)
        print(
            f"[stage] backfilled ATR14 codesLoaded={stats['codesLoaded']} "
            f"exactHits={stats['exactHits']}/{stats['totalTrades']}",
            flush=True,
        )
        if stats["exactHits"] != stats["totalTrades"]:
            raise RuntimeError(
                f"ATR14 backfill incomplete: {stats['exactHits']}/{stats['totalTrades']} exact hits"
            )

    tape_meta = tape.setdefault("meta", {})
    tape_meta["schemaVersion"] = "1.3.0"
    tape_meta["rankModes"] = list(RANK_MODES)
    tape_meta["impactModes"] = list(IMPACT_MODES)
    tape_meta["sizingModes"] = list(SIZING_MODES)
    _atomic_write_json(tape_path, tape, compact=True)

    audits = build_portfolio_audit_tables(tape)
    summary.setdefault("meta", {})["generatedAtHkt"] = datetime.datetime.now(HKT).strftime("%Y-%m-%d %H:%M HKT")
    if isinstance(summary.get("survivorshipAudit"), dict):
        summary["survivorshipAudit"]["portfolioRankAudit"] = audits["portfolioRankAudit"]
        summary["survivorshipAudit"]["portfolioScalabilityAudit"] = audits["portfolioScalabilityAudit"]
        summary["survivorshipAudit"]["portfolioSizingAudit"] = audits["portfolioSizingAudit"]
    else:
        summary["portfolioRankAudit"] = audits["portfolioRankAudit"]
        summary["portfolioScalabilityAudit"] = audits["portfolioScalabilityAudit"]
        summary["portfolioSizingAudit"] = audits["portfolioSizingAudit"]
    _atomic_write_json(summary_path, summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="HKEX 8-Year Empirical Technical Analysis Backtest Engine (Pure Python 3.12 Stdlib)"
    )
    parser.add_argument(
        "--cache-dir",
        default=DEFAULT_CACHE_DIR,
        help=f"External non-git directory caching HKEX XLSX, qt metadata, and 2,000-bar Tencent JSONs (default: {DEFAULT_CACHE_DIR})",
    )
    parser.add_argument(
        "--output-json",
        default="data/hkex-backtest-summary.json",
        help="Output path for strict RFC 8259 summary JSON",
    )
    parser.add_argument(
        "--output-trades-dir",
        default=None,
        help="Optional directory to write per-strategy detailed trade JSON files (keep outside git)",
    )
    parser.add_argument(
        "--output-portfolio-json",
        default=None,
        help="Optional output path for compact columnar OOS portfolio tape JSON",
    )
    parser.add_argument(
        "--include-delisted-archive",
        default=None,
        help="Optional path to hkex-delisted-archive.json to include non-reused delisted stocks",
    )
    parser.add_argument(
        "--baseline-summary-json",
        default=None,
        help="Optional active-only summary JSON path to compute survivorship-bias strategyDeltas",
    )
    parser.add_argument(
        "--refresh-portfolio-audit-only",
        action="store_true",
        help="Upgrade existing portfolio tape schemaVersion to 1.3.0, backfill ATR14 column, and recompute v5 audit tables without rerunning full 2,781-stock engine",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=16,
        help="Max concurrent threads for fetching Tencent 2,000-bar history",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Bypass local disk cache and refresh all data from live endpoints",
    )
    parser.add_argument(
        "--sample-codes",
        default=None,
        help="Optional comma-separated HKEX stock codes (e.g. 00700,00883,01211,02800,03800,00604)",
    )
    args = parser.parse_args(argv)

    if args.refresh_portfolio_audit_only:
        if not args.output_portfolio_json:
            raise SystemExit("--refresh-portfolio-audit-only requires --output-portfolio-json")
        summary = refresh_portfolio_audit_only(
            output_json=args.output_json,
            output_portfolio_json=args.output_portfolio_json,
            cache_dir=args.cache_dir,
        )
        target = summary.get("survivorshipAudit") if isinstance(summary.get("survivorshipAudit"), dict) else summary
        print(
            f"REFRESH_PORTFOLIO_AUDIT_OK "
            f"rank_rows={len(target.get('portfolioRankAudit') or {})} "
            f"scale_rows={len(target.get('portfolioScalabilityAudit') or {})} "
            f"sizing_rows={len(target.get('portfolioSizingAudit') or {})} "
            f"output={args.output_json}"
        )
        return 0

    sample_list = (
        [c.strip() for c in args.sample_codes.split(",") if c.strip()]
        if args.sample_codes
        else None
    )
    summary = run_backtest(
        cache_dir=args.cache_dir,
        output_json=args.output_json,
        output_trades_dir=args.output_trades_dir,
        output_portfolio_json=args.output_portfolio_json,
        include_delisted_archive=args.include_delisted_archive,
        baseline_summary_json=args.baseline_summary_json,
        workers=args.workers,
        refresh=args.refresh,
        sample_codes=sample_list,
    )
    print(
        f"DONE stocks_fetched={summary['meta']['totalStocksFetched']} "
        f"eligible_stock_days={summary['meta']['totalEligibleStockDays']} "
        f"trials={summary['meta']['totalTrialsN']} "
        f"output={args.output_json}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
