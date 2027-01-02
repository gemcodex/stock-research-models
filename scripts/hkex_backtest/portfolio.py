"""Portfolio-Level OOS Equity Curve Tape Builder & Slot-Constrained Simulator.

Pure Python 3.12 standard library implementation mirroring ``screener/portfolio-sim.js``
deterministically (< 1e-6 numerical tolerance). Zero leverage, realized-on-exit book
NAV (no synthetic intratrade interpolation), strict 2A default (includes < 1 HKD).
"""

from __future__ import annotations

import datetime
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

PRICE_TIER_ENUM: tuple[str, ...] = ("lt_1_hkd", "1_to_5_hkd", "5_to_20_hkd", "gte_20_hkd")
REGIME_ENUM: tuple[str, ...] = ("bear", "sideways", "bull")
RANK_MODES: tuple[str, ...] = ("rs_liq_blend", "rs_desc", "liq_desc", "fifo_code")
IMPACT_MODES: tuple[str, ...] = ("fixed", "sqrt_hkex", "sqrt_stress", "micro_tick")
SIZING_MODES: tuple[str, ...] = (
    "equal_slot",
    "inv_atr_400",
    "inv_atr_300_def",
    "risk_1pct_2atr",
    "inv_atr_400_balanced",
)
DEFAULT_ALPHA_TOP4: tuple[str, ...] = (
    "F7b_RS_NEW_HIGH",
    "F1b_MINERVINI_S2_RG",
    "F7a_XS_RS_MOM",
    "F6b_MTF_WK_RSI50_SQZ",
)

_PRICE_TIER_INDEX: dict[str, int] = {k: i for i, k in enumerate(PRICE_TIER_ENUM)}
_REGIME_INDEX: dict[str, int] = {k: i for i, k in enumerate(REGIME_ENUM)}


def calc_liq_score_int(liq_m: float) -> int:
    """Map lagged 20D ADT (HKD millions) onto [0, 1000] log10 scale matching JS exactly."""
    val = float(liq_m) if (isinstance(liq_m, (int, float)) and math.isfinite(liq_m)) else 10.0
    v = math.log10(max(10.0, val))
    raw = max(0.0, min(1000.0, ((v - 1.0) / 3.0) * 1000.0))
    return int(math.floor(raw + 0.5))


def _field(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _norm_benchmark_nav(bars: Sequence[Any], dates: Sequence[str]) -> list[float]:
    if not dates:
        return []
    close_by_date: dict[str, float] = {}
    for b in bars:
        dt = str(_field(b, "date", ""))
        c = _field(b, "close")
        if dt and isinstance(c, (int, float)) and math.isfinite(c) and c > 0:
            close_by_date[dt] = float(c)

    last_close: float | None = None
    first_close: float | None = None
    nav: list[float] = []
    for dt in dates:
        c = close_by_date.get(dt)
        if c is not None:
            last_close = c
        if last_close is None:
            nav.append(1.0)
            continue
        if first_close is None:
            first_close = last_close
        nav.append(round(last_close / first_close, 6) if first_close > 0 else 1.0)
    return nav


def build_portfolio_oos_tape(
    raw_results: Sequence[tuple[Any, Any]],
    benchmarks: Mapping[str, Sequence[Any]],
    config: Any,
    *,
    hsi_regime_map: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Build a compact columnar RFC 8259 OOS closed-trade tape for all strategies."""
    oos_start = str(_field(config, "oos_start", "2024-04-01"))
    oos_end = str(_field(config, "oos_end", "2026-12-31"))

    hsi_bars = list(benchmarks.get("hkHSI") or [])
    tracker_bars = list(benchmarks.get("hk02800") or [])

    dates = sorted(
        {
            str(_field(b, "date", ""))
            for b in hsi_bars
            if oos_start <= str(_field(b, "date", "")) <= oos_end
        }
    )
    if not dates:
        # Fallback to trade dates if benchmark series is empty (e.g. tiny synthetic test)
        dt_set: set[str] = set()
        for _, res in raw_results:
            for tr in _field(res, "trades", []):
                if _field(tr, "split") == "OOS":
                    ed = str(_field(tr, "entry_date", ""))
                    xd = str(_field(tr, "exit_date", ""))
                    if ed:
                        dt_set.add(ed)
                    if xd:
                        dt_set.add(xd)
        dates = sorted(dt_set)

    date_idx_map = {d: i for i, d in enumerate(dates)}

    # Build HSI regime integer series aligned to dates
    if hsi_regime_map is None:
        from .strategies import classify_hsi_regime

        reg_map: dict[str, str] = {}
        if hsi_bars:
            regimes = classify_hsi_regime(hsi_bars)
            for b, reg in zip(hsi_bars, regimes):
                reg_map[str(_field(b, "date", ""))] = str(reg)
    else:
        reg_map = {str(k): str(v) for k, v in hsi_regime_map.items()}

    hsi_regime: list[int] = []
    last_reg_idx = 1  # sideways default
    for d in dates:
        if d in reg_map:
            last_reg_idx = _REGIME_INDEX.get(reg_map[d], 1)
        hsi_regime.append(last_reg_idx)

    # Collect codes deterministically
    codes_set: set[str] = set()
    for _, res in raw_results:
        for tr in _field(res, "trades", []):
            if _field(tr, "split") == "OOS":
                c = str(_field(tr, "code", "")).zfill(5)
                codes_set.add(c)
    codes = sorted(codes_set)
    code_idx_map = {c: i for i, c in enumerate(codes)}

    strategies_out: dict[str, dict[str, list[int]]] = {}
    total_oos_trades = 0

    for spec, res in raw_results:
        sid = str(_field(spec, "id", _field(res, "strategy_id", "")))
        e_arr: list[int] = []
        x_arr: list[int] = []
        r_arr: list[int] = []
        p_arr: list[int] = []
        g_arr: list[int] = []
        c_arr: list[int] = []
        rs_arr: list[int] = []
        l_arr: list[int] = []
        a_arr: list[int] = []
        m_arr: list[int] = []

        oos_trades = [tr for tr in _field(res, "trades", []) if _field(tr, "split") == "OOS"]
        oos_trades.sort(
            key=lambda tr: (
                str(_field(tr, "entry_date", "")),
                str(_field(tr, "exit_date", "")),
                str(_field(tr, "code", "")),
            )
        )
        for tr in oos_trades:
            ed = str(_field(tr, "entry_date", ""))
            xd = str(_field(tr, "exit_date", ""))
            if ed not in date_idx_map or xd not in date_idx_map:
                continue
            ei = date_idx_map[ed]
            xi = date_idx_map[xd]
            if xi < ei:
                xi = ei
            gross_ret = float(_field(tr, "gross_return", 0.0))
            if not math.isfinite(gross_ret):
                continue
            code = str(_field(tr, "code", "")).zfill(5)
            pt = str(_field(tr, "price_tier", "lt_1_hkd"))
            reg = str(_field(tr, "regime", "sideways"))
            rs_val = max(0, min(1000, int(round(float(_field(tr, "signal_rs_pct", 500))))))
            liq_val = max(0, int(round(float(_field(tr, "signal_adt20_m", 0.0)))))
            atr_raw = _field(tr, "signal_atr14_bps", 350)
            atr_f = float(atr_raw) if isinstance(atr_raw, (int, float)) and math.isfinite(atr_raw) else 350.0
            atr_val = max(25, min(3000, int(math.floor(atr_f + 0.5))))
            micro_raw = _field(tr, "micro_cost_bps", 50)
            micro_f = (
                float(micro_raw)
                if isinstance(micro_raw, (int, float)) and not isinstance(micro_raw, bool) and math.isfinite(micro_raw)
                else 50.0
            )
            micro_val = max(0, min(5000, int(math.floor(micro_f + 0.5))))
            e_arr.append(ei)
            x_arr.append(xi)
            r_arr.append(int(round(gross_ret * 10_000.0)))
            p_arr.append(_PRICE_TIER_INDEX.get(pt, 0))
            g_arr.append(_REGIME_INDEX.get(reg, 1))
            c_arr.append(code_idx_map[code])
            rs_arr.append(rs_val)
            l_arr.append(liq_val)
            a_arr.append(atr_val)
            m_arr.append(micro_val)

        strategies_out[sid] = {
            "e": e_arr,
            "x": x_arr,
            "r": r_arr,
            "p": p_arr,
            "g": g_arr,
            "c": c_arr,
            "rs": rs_arr,
            "l": l_arr,
            "a": a_arr,
            "m": m_arr,
        }
        total_oos_trades += len(e_arr)

    return {
        "meta": {
            "schemaVersion": "1.3.0",
            "v6Calibrated": True,
            "oosStart": oos_start,
            "oosEnd": oos_end,
            "tradingDays": len(dates),
            "strategyCount": len(strategies_out),
            "totalOosTrades": total_oos_trades,
            "priceTierEnum": list(PRICE_TIER_ENUM),
            "regimeEnum": list(REGIME_ENUM),
            "rankModes": list(RANK_MODES),
            "impactModes": list(IMPACT_MODES),
            "sizingModes": list(SIZING_MODES),
            "returnUnit": "gross_bps",
            "accountingBasis": "realized_on_exit_book_nav",
            "minPriceHkd": None,
            "priceFloorRemoved": True,
        },
        "dates": dates,
        "codes": codes,
        "benchmarks": {
            "hsi": _norm_benchmark_nav(hsi_bars, dates),
            "tracker02800": _norm_benchmark_nav(tracker_bars, dates),
        },
        "hsiRegime": hsi_regime,
        "strategies": strategies_out,
    }


def _calc_impact_bps(impact_mode: str, alloc_hkd: float, adt_hkd: float) -> float:
    if impact_mode == "fixed" or alloc_hkd <= 0.0 or adt_hkd <= 0.0:
        return 0.0
    part = alloc_hkd / adt_hkd
    if impact_mode == "sqrt_hkex":
        return min(500.0, 42.0 * math.sqrt(part / 0.01))
    if impact_mode == "sqrt_stress":
        return min(1000.0, 84.0 * math.sqrt(part / 0.01))
    return 0.0


def _calc_target_alloc(sizing_mode: str, book_eq: float, max_pos: int, atr_bps: int) -> float:
    base_slot = book_eq / max_pos
    if sizing_mode == "inv_atr_400":
        return base_slot * max(0.25, min(1.50, 400.0 / max(50.0, float(atr_bps))))
    if sizing_mode == "inv_atr_300_def":
        return base_slot * max(0.25, min(1.00, 300.0 / max(50.0, float(atr_bps))))
    if sizing_mode == "risk_1pct_2atr":
        atr_pct = max(0.005, float(atr_bps) / 10_000.0)
        return min(base_slot * 1.50, (book_eq * 0.01) / (2.0 * atr_pct))
    if sizing_mode == "inv_atr_400_balanced":
        return base_slot * max(0.35, min(1.15, 400.0 / max(50.0, float(atr_bps))))
    return base_slot


def simulate_portfolio_curve(
    tape: Mapping[str, Any],
    *,
    strategy_ids: Sequence[str],
    initial_capital_hkd: float = 500_000.0,
    max_positions: int = 10,
    cost_bps: float = 50.0,
    bear_overlay: str = "native",
    price_filter: str = "all",
    rank_mode: str = "fifo_code",
    impact_mode: str = "fixed",
    max_participation_pct: float | None = None,
    sizing_mode: str = "equal_slot",
) -> dict[str, Any]:
    """Deterministically simulate a zero-leverage slot-constrained OOS portfolio."""
    dates: list[str] = list(tape.get("dates") or [])
    n_days = len(dates)
    codes_list: list[str] = [str(c) for c in (tape.get("codes") or [])]
    hsi_regime: list[int] = list(tape.get("hsiRegime") or [1] * n_days)
    strategies_map: Mapping[str, Mapping[str, Sequence[int]]] = tape.get("strategies") or {}

    init_cap = max(1.0, float(initial_capital_hkd))
    max_pos = max(1, int(max_positions))
    base_cost_bps = float(cost_bps)
    overlay = bear_overlay if bear_overlay in {"native", "cash_100", "half_slots"} else "native"
    p_flt = price_filter if price_filter in {"all", "gte_1_hkd", "lt_1_hkd"} else "all"
    r_mode = rank_mode if rank_mode in RANK_MODES else "fifo_code"
    imp_mode = impact_mode if impact_mode in IMPACT_MODES else "fixed"
    sz_mode = sizing_mode if sizing_mode in SIZING_MODES else "equal_slot"
    part_cap_pct: float | None = None
    if isinstance(max_participation_pct, (int, float)) and not isinstance(max_participation_pct, bool):
        f_cap = float(max_participation_pct)
        if math.isfinite(f_cap) and f_cap > 0.0:
            part_cap_pct = f_cap

    # Build day-indexed candidate entries: (s_order, code_idx, exit_idx, gross_ret, rs_val, liq_val, atr_bps, micro_bps)
    entries_by_day: list[list[tuple[int, int, int, float, int, int, int, int]]] = [[] for _ in range(n_days)]
    for s_order, sid in enumerate(strategy_ids):
        col = strategies_map.get(sid)
        if not col:
            continue
        e_arr = col.get("e") or []
        x_arr = col.get("x") or []
        r_arr = col.get("r") or []
        p_arr = col.get("p") or []
        c_arr = col.get("c") or []
        rs_arr = col.get("rs")
        l_arr = col.get("l")
        a_arr = col.get("a")
        m_arr = col.get("m")
        for idx in range(len(e_arr)):
            ei = int(e_arr[idx])
            if ei < 0 or ei >= n_days:
                continue
            pi = int(p_arr[idx])
            if p_flt == "gte_1_hkd" and pi == 0:
                continue
            if p_flt == "lt_1_hkd" and pi != 0:
                continue
            xi = int(x_arr[idx])
            if xi < ei:
                xi = ei
            if xi >= n_days:
                xi = n_days - 1
            ci = int(c_arr[idx])
            rs_val = int(rs_arr[idx]) if (rs_arr is not None and idx < len(rs_arr)) else 500
            liq_val = int(l_arr[idx]) if (l_arr is not None and idx < len(l_arr)) else 0
            atr_val = int(a_arr[idx]) if (a_arr is not None and idx < len(a_arr)) else 350
            micro_bps = int(m_arr[idx]) if (m_arr is not None and idx < len(m_arr)) else int(round(base_cost_bps))
            gross_ret = float(r_arr[idx]) / 10_000.0
            entries_by_day[ei].append((s_order, ci, xi, gross_ret, rs_val, liq_val, atr_val, micro_bps))

    for d in range(n_days):
        if len(entries_by_day[d]) > 1:
            if r_mode == "rs_liq_blend":
                entries_by_day[d].sort(
                    key=lambda t: (-(t[4] + calc_liq_score_int(t[5])), -t[4], -t[5], t[0], t[1])
                )
            elif r_mode == "rs_desc":
                entries_by_day[d].sort(key=lambda t: (-t[4], -t[5], t[0], t[1]))
            elif r_mode == "liq_desc":
                entries_by_day[d].sort(key=lambda t: (-t[5], -t[4], t[0], t[1]))
            else:
                entries_by_day[d].sort(key=lambda t: (t[0], t[1]))

    cash = init_cap
    # open_positions entries: (exit_idx, code_idx, alloc_hkd, net_ret, liq_val)
    open_positions: list[tuple[int, int, float, float, int]] = []

    equity_hkd: list[float] = []
    drawdown_pct: list[float] = []
    open_slots: list[int] = []
    trades_closed_per_day: list[int] = [0] * n_days

    peak = init_cap
    max_dd = 0.0
    cur_dd_days = 0
    max_dd_days = 0

    executed_trades = 0
    winning_trades = 0
    skipped_full_slot = 0
    skipped_dup_code = 0
    skipped_bear = 0
    liquidity_capped_trades = 0
    executed_adts: list[int] = []
    executed_atrs: list[int] = []
    executed_impact_bps: list[float] = []
    by_code: dict[str, dict[str, Any]] = {}

    def _record_closed_trade(ci_val: int, pnl_val: float, liq_m_val: int) -> None:
        code_key = codes_list[ci_val] if 0 <= ci_val < len(codes_list) else str(ci_val)
        entry = by_code.get(code_key)
        if entry is None:
            by_code[code_key] = {"pnl": pnl_val, "trades": 1, "adt_sum": float(liq_m_val)}
        else:
            entry["pnl"] += pnl_val
            entry["trades"] += 1
            entry["adt_sum"] += float(liq_m_val)

    for d in range(n_days):
        # (a) Close maturing positions on exit day d
        if open_positions:
            still_open: list[tuple[int, int, float, float, int]] = []
            for pos in open_positions:
                xi, ci, alloc, net_ret, liq_v = pos
                if xi == d:
                    proceeds = alloc * max(0.0, 1.0 + net_ret)
                    cash += proceeds
                    trades_closed_per_day[d] += 1
                    _record_closed_trade(ci, proceeds - alloc, liq_v)
                    if net_ret > 0.0:
                        winning_trades += 1
                else:
                    still_open.append(pos)
            open_positions = still_open

        # (b)-(e) Process day d candidates
        cands = entries_by_day[d]
        if cands:
            is_bear = hsi_regime[d] == 0
            eff_max_pos = max(1, max_pos // 2) if (overlay == "half_slots" and is_bear) else max_pos
            open_codes = {pos[1] for pos in open_positions}
            for _, ci, xi, gross_ret, _, liq_v, atr_v, micro_bps in cands:
                if ci in open_codes:
                    skipped_dup_code += 1
                    continue
                if overlay == "cash_100" and is_bear:
                    skipped_bear += 1
                    continue
                if len(open_positions) >= eff_max_pos:
                    skipped_full_slot += 1
                    continue
                book_eq = cash + sum(pos[2] for pos in open_positions)
                target_alloc = _calc_target_alloc(sz_mode, book_eq, max_pos, atr_v)
                if sz_mode == "inv_atr_400_balanced":
                    target_alloc = min(target_alloc, (cash / max(1, eff_max_pos - len(open_positions))) * 1.15)
                alloc = min(cash, target_alloc)
                adt_hkd = max(1.0, float(liq_v)) * 1_000_000.0
                if part_cap_pct is not None and liq_v > 0:
                    cap_alloc = adt_hkd * (part_cap_pct / 100.0)
                    if alloc > cap_alloc:
                        alloc = cap_alloc
                        liquidity_capped_trades += 1
                if alloc <= 0.0:
                    skipped_full_slot += 1
                    continue
                if imp_mode == "micro_tick":
                    effective_total_bps = max(base_cost_bps, float(micro_bps)) + _calc_impact_bps(
                        "sqrt_hkex", alloc, adt_hkd
                    )
                    extra_bps = effective_total_bps - base_cost_bps
                    net_ret = gross_ret - effective_total_bps / 10_000.0
                else:
                    extra_bps = _calc_impact_bps(imp_mode, alloc, adt_hkd)
                    net_ret = gross_ret - (base_cost_bps + extra_bps) / 10_000.0
                cash -= alloc
                open_codes.add(ci)
                executed_trades += 1
                executed_adts.append(liq_v)
                executed_atrs.append(atr_v)
                executed_impact_bps.append(extra_bps)
                if xi <= d:
                    proceeds = alloc * max(0.0, 1.0 + net_ret)
                    cash += proceeds
                    trades_closed_per_day[d] += 1
                    _record_closed_trade(ci, proceeds - alloc, liq_v)
                    if net_ret > 0.0:
                        winning_trades += 1
                else:
                    open_positions.append((xi, ci, alloc, net_ret, liq_v))

        book_eq_eod = cash + sum(pos[2] for pos in open_positions)
        equity_hkd.append(book_eq_eod)
        open_slots.append(len(open_positions))
        if book_eq_eod > peak:
            peak = book_eq_eod
            cur_dd_days = 0
        else:
            if peak > 0.0 and book_eq_eod < peak:
                cur_dd_days += 1
                if cur_dd_days > max_dd_days:
                    max_dd_days = cur_dd_days
        dd = (peak - book_eq_eod) / peak if peak > 0.0 else 0.0
        if dd > max_dd:
            max_dd = dd
        drawdown_pct.append(dd)

    final_eq = equity_hkd[-1] if equity_hkd else init_cap
    total_return = (final_eq / init_cap) - 1.0

    # Daily return series for Sharpe / Sortino
    daily_rets: list[float] = []
    for i in range(1, n_days):
        prev_e = equity_hkd[i - 1]
        daily_rets.append((equity_hkd[i] / prev_e - 1.0) if prev_e > 0.0 else 0.0)

    if n_days >= 2:
        try:
            span_days = (datetime.date.fromisoformat(dates[-1]) - datetime.date.fromisoformat(dates[0])).days
            years = max(span_days / 365.25, 0.25)
        except ValueError:
            years = max(n_days / 252.0, 0.25)
    else:
        years = 1.0
    cagr = (final_eq / init_cap) ** (1.0 / years) - 1.0 if (final_eq > 0.0 and init_cap > 0.0) else -1.0

    if len(daily_rets) >= 2:
        mean_r = sum(daily_rets) / len(daily_rets)
        var_r = sum((r - mean_r) ** 2 for r in daily_rets) / (len(daily_rets) - 1)
        sd_r = math.sqrt(var_r)
        sharpe = (mean_r / sd_r) * math.sqrt(252.0) if sd_r > 0.0 else 0.0
        downside_sq = sum(r * r for r in daily_rets if r < 0.0) / len(daily_rets)
        down_sd = math.sqrt(downside_sq)
        sortino = (mean_r / down_sd) * math.sqrt(252.0) if down_sd > 0.0 else 0.0
    else:
        sharpe = 0.0
        sortino = 0.0

    calmar = (cagr / max_dd) if max_dd > 0.0 else 0.0

    # Anti-smoothing metrics: weekly Sharpe, monthly Sharpe, and active zero-return day %
    wk_eq = [init_cap] + [equity_hkd[i] for i in range(4, n_days, 5)]
    # Avoid duplicating equity_hkd[-1] when n_days is an exact multiple of 5 ((n_days - 1) % 5 == 4)
    if n_days > 0 and (n_days - 1) % 5 == 3:
        wk_eq.append(equity_hkd[-1])
    wk_rets = [
        (wk_eq[k] / wk_eq[k - 1] - 1.0) if wk_eq[k - 1] > 0.0 else 0.0
        for k in range(1, len(wk_eq))
    ]
    if len(wk_rets) >= 2:
        wk_mean = sum(wk_rets) / len(wk_rets)
        wk_var = sum((r - wk_mean) ** 2 for r in wk_rets) / (len(wk_rets) - 1)
        wk_sd = math.sqrt(wk_var)
        weekly_sharpe = (wk_mean / wk_sd) * math.sqrt(52.0) if wk_sd > 0.0 else 0.0
    else:
        weekly_sharpe = 0.0

    mo_indices = [
        i for i in range(n_days) if i == n_days - 1 or dates[i][:7] != dates[i + 1][:7]
    ]
    mo_eq = [init_cap] + [equity_hkd[i] for i in mo_indices]
    mo_rets = [
        (mo_eq[k] / mo_eq[k - 1] - 1.0) if mo_eq[k - 1] > 0.0 else 0.0
        for k in range(1, len(mo_eq))
    ]
    if len(mo_rets) >= 2:
        mo_mean = sum(mo_rets) / len(mo_rets)
        mo_var = sum((r - mo_mean) ** 2 for r in mo_rets) / (len(mo_rets) - 1)
        mo_sd = math.sqrt(mo_var)
        monthly_sharpe = (mo_mean / mo_sd) * math.sqrt(12.0) if mo_sd > 0.0 else 0.0
    else:
        monthly_sharpe = 0.0

    active_days = 0
    zero_ret_days = 0
    for i in range(1, n_days):
        if open_slots[i] > 0:
            active_days += 1
            if abs(daily_rets[i - 1]) < 1e-12:
                zero_ret_days += 1
    zero_return_day_pct = (zero_ret_days / active_days) * 100.0 if active_days > 0 else 0.0

    avg_slot_util_pct = (
        (sum(open_slots) / (n_days * max_pos)) * 100.0 if n_days > 0 else 0.0
    )

    closed_trades = sum(trades_closed_per_day)
    win_rate = (winning_trades / closed_trades) if closed_trades > 0 else 0.0

    # Liquidity, slippage & top-5 contributor attribution
    if executed_adts:
        s_adts = sorted(executed_adts)
        mid = len(s_adts) // 2
        if len(s_adts) % 2 == 0:
            median_adt_m = round(0.5 * (s_adts[mid - 1] + s_adts[mid]), 1)
        else:
            median_adt_m = round(float(s_adts[mid]), 1)
    else:
        median_adt_m = 0.0

    if executed_atrs:
        s_atrs = sorted(executed_atrs)
        mid_a = len(s_atrs) // 2
        if len(s_atrs) % 2 == 0:
            median_atr_bps = 0.5 * (s_atrs[mid_a - 1] + s_atrs[mid_a])
        else:
            median_atr_bps = float(s_atrs[mid_a])
        median_atr_pct = round(median_atr_bps / 100.0, 2)
    else:
        median_atr_pct = 0.0

    avg_impact_bps = (
        round(sum(executed_impact_bps) / len(executed_impact_bps), 2)
        if executed_impact_bps
        else 0.0
    )
    avg_total_cost_bps = round(base_cost_bps + avg_impact_bps, 2)

    pos_contributors = [
        (code, info) for code, info in by_code.items() if info["pnl"] > 0.0
    ]
    pos_contributors.sort(key=lambda kv: (-kv[1]["pnl"], kv[0]))
    top5_contributors = [
        {
            "code": code,
            "netPnlHkd": round(info["pnl"], 2),
            "trades": int(info["trades"]),
            "avgAdt20M": round(info["adt_sum"] / info["trades"], 1) if info["trades"] > 0 else 0.0,
        }
        for code, info in pos_contributors[:5]
    ]
    net_closed_pnl = sum(info["pnl"] for info in by_code.values())
    if net_closed_pnl > 0.0:
        top5_profit_share_pct: float | None = round(
            sum(c["netPnlHkd"] for c in top5_contributors) / net_closed_pnl * 100.0, 1
        )
        top1_profit_share_pct: float | None = (
            round(top5_contributors[0]["netPnlHkd"] / net_closed_pnl * 100.0, 1)
            if top5_contributors
            else None
        )
    else:
        top5_profit_share_pct = None
        top1_profit_share_pct = None

    # Yearly breakdown
    yearly_returns: list[dict[str, Any]] = []
    if n_days > 0:
        years_order: list[str] = []
        year_indices: dict[str, list[int]] = {}
        for i, d in enumerate(dates):
            yr = d[:4]
            if yr not in year_indices:
                years_order.append(yr)
                year_indices[yr] = []
            year_indices[yr].append(i)
        prev_yr_end = init_cap
        for yr in years_order:
            idxs = year_indices[yr]
            start_eq = prev_yr_end
            end_eq = equity_hkd[idxs[-1]]
            yr_ret = (end_eq / start_eq - 1.0) if start_eq > 0.0 else 0.0
            yr_closed = sum(trades_closed_per_day[i] for i in idxs)
            yearly_returns.append(
                {
                    "year": yr,
                    "startEquityHkd": round(start_eq, 2),
                    "endEquityHkd": round(end_eq, 2),
                    "returnPct": round(yr_ret * 100.0, 2),
                    "tradesClosed": yr_closed,
                }
            )
            prev_yr_end = end_eq

    return {
        "rankMode": r_mode,
        "impactMode": imp_mode,
        "sizingMode": sz_mode,
        "maxParticipationPct": part_cap_pct,
        "topContributors": top5_contributors,
        "equityHkd": [round(v, 2) for v in equity_hkd],
        "drawdownPct": [round(v * 100.0, 4) for v in drawdown_pct],
        "openSlots": open_slots,
        "metrics": {
            "initialCapitalHkd": round(init_cap, 2),
            "finalEquityHkd": round(final_eq, 2),
            "totalReturn": round(total_return, 6),
            "cagr": round(cagr, 6),
            "sharpe": round(sharpe, 4),
            "weeklySharpe": round(weekly_sharpe, 4),
            "monthlySharpe": round(monthly_sharpe, 4),
            "zeroReturnDayPct": round(zero_return_day_pct, 2),
            "sortino": round(sortino, 4),
            "calmar": round(calmar, 4),
            "maxDrawdown": round(max_dd, 6),
            "maxDrawdownDays": int(max_dd_days),
            "avgSlotUtilPct": round(avg_slot_util_pct, 2),
            "winRate": round(win_rate, 6),
            "executedTrades": int(executed_trades),
            "closedTrades": int(closed_trades),
            "openAtEnd": int(len(open_positions)),
            "skippedFullSlot": int(skipped_full_slot),
            "skippedDupCode": int(skipped_dup_code),
            "skippedBear": int(skipped_bear),
            "medianExecutedAdtM": median_adt_m,
            "medianExecutedAtrPct": median_atr_pct,
            "avgImpactBps": avg_impact_bps,
            "avgTotalCostBps": avg_total_cost_bps,
            "liquidityCappedTrades": int(liquidity_capped_trades),
            "top5ProfitSharePct": top5_profit_share_pct,
            "top1ProfitSharePct": top1_profit_share_pct,
        },
        "yearlyReturns": yearly_returns,
    }


def _pack_audit_row(
    sim: Mapping[str, Any],
    *,
    rank_mode: str,
    bear_overlay: str,
    capital_hkd: float,
    impact_mode: str,
    max_part_pct: float | None,
    sizing_mode: str = "equal_slot",
) -> dict[str, Any]:
    sm = sim["metrics"]
    return {
        "rankMode": rank_mode,
        "bearOverlay": bear_overlay,
        "sizingMode": sizing_mode,
        "initialCapitalHkd": int(round(capital_hkd)),
        "impactMode": impact_mode,
        "maxParticipationPct": max_part_pct,
        "finalEquityHkd": sm["finalEquityHkd"],
        "totalReturn": sm["totalReturn"],
        "cagr": sm["cagr"],
        "sharpe": sm["sharpe"],
        "weeklySharpe": sm["weeklySharpe"],
        "monthlySharpe": sm["monthlySharpe"],
        "zeroReturnDayPct": sm["zeroReturnDayPct"],
        "maxDrawdown": sm["maxDrawdown"],
        "executedTrades": sm["executedTrades"],
        "skippedFullSlot": sm["skippedFullSlot"],
        "medianExecutedAdtM": sm["medianExecutedAdtM"],
        "medianExecutedAtrPct": sm["medianExecutedAtrPct"],
        "avgImpactBps": sm["avgImpactBps"],
        "avgTotalCostBps": sm["avgTotalCostBps"],
        "liquidityCappedTrades": sm["liquidityCappedTrades"],
        "top5ProfitSharePct": sm["top5ProfitSharePct"],
        "top1ProfitSharePct": sm["top1ProfitSharePct"],
        "topContributors": list(sim.get("topContributors") or []),
    }


def build_portfolio_audit_tables(
    tape: Mapping[str, Any],
    *,
    strategy_ids: Sequence[str] = DEFAULT_ALPHA_TOP4,
) -> dict[str, Any]:
    """Compute v4/v5/v6 rank, sqrt/micro_tick impact scalability, and causal ATR14% sizing audit tables."""
    rank_audit: dict[str, Any] = {}
    for r_mode in RANK_MODES:
        for ov in ("native", "cash_100"):
            sim = simulate_portfolio_curve(
                tape,
                strategy_ids=strategy_ids,
                initial_capital_hkd=500_000.0,
                max_positions=10,
                cost_bps=50.0,
                bear_overlay=ov,
                price_filter="all",
                rank_mode=r_mode,
                impact_mode="fixed",
                max_participation_pct=None,
                sizing_mode="equal_slot",
            )
            rank_audit[f"{r_mode}__{ov}"] = _pack_audit_row(
                sim,
                rank_mode=r_mode,
                bear_overlay=ov,
                capital_hkd=500_000.0,
                impact_mode="fixed",
                max_part_pct=None,
                sizing_mode="equal_slot",
            )

    scalability_audit: dict[str, Any] = {}
    for cap in (500_000.0, 2_000_000.0, 5_000_000.0, 10_000_000.0):
        cap_tag = f"{int(cap // 1_000)}k" if cap < 1_000_000.0 else f"{int(cap // 1_000_000)}m"
        for r_mode in RANK_MODES:
            sim = simulate_portfolio_curve(
                tape,
                strategy_ids=strategy_ids,
                initial_capital_hkd=cap,
                max_positions=10,
                cost_bps=50.0,
                bear_overlay="native",
                price_filter="all",
                rank_mode=r_mode,
                impact_mode="sqrt_hkex",
                max_participation_pct=None,
                sizing_mode="equal_slot",
            )
            scalability_audit[f"{cap_tag}__{r_mode}__sqrt_hkex"] = _pack_audit_row(
                sim,
                rank_mode=r_mode,
                bear_overlay="native",
                capital_hkd=cap,
                impact_mode="sqrt_hkex",
                max_part_pct=None,
                sizing_mode="equal_slot",
            )

    for cap in (500_000.0, 10_000_000.0):
        cap_tag = f"{int(cap // 1_000)}k" if cap < 1_000_000.0 else f"{int(cap // 1_000_000)}m"
        for r_mode in RANK_MODES:
            sim = simulate_portfolio_curve(
                tape,
                strategy_ids=strategy_ids,
                initial_capital_hkd=cap,
                max_positions=10,
                cost_bps=50.0,
                bear_overlay="native",
                price_filter="all",
                rank_mode=r_mode,
                impact_mode="micro_tick",
                max_participation_pct=None,
                sizing_mode="equal_slot",
            )
            scalability_audit[f"{cap_tag}__{r_mode}__micro_tick"] = _pack_audit_row(
                sim,
                rank_mode=r_mode,
                bear_overlay="native",
                capital_hkd=cap,
                impact_mode="micro_tick",
                max_part_pct=None,
                sizing_mode="equal_slot",
            )

    for r_mode in RANK_MODES:
        sim = simulate_portfolio_curve(
            tape,
            strategy_ids=strategy_ids,
            initial_capital_hkd=10_000_000.0,
            max_positions=10,
            cost_bps=50.0,
            bear_overlay="native",
            price_filter="all",
            rank_mode=r_mode,
            impact_mode="sqrt_hkex",
            max_participation_pct=2.0,
            sizing_mode="equal_slot",
        )
        scalability_audit[f"10m__{r_mode}__sqrt_hkex__cap2pct"] = _pack_audit_row(
            sim,
            rank_mode=r_mode,
            bear_overlay="native",
            capital_hkd=10_000_000.0,
            impact_mode="sqrt_hkex",
            max_part_pct=2.0,
            sizing_mode="equal_slot",
        )

    sizing_audit: dict[str, Any] = {}
    sizing_specs = (
        ("rs_liq_blend", "native"),
        ("rs_desc", "native"),
        ("liq_desc", "native"),
        ("rs_liq_blend", "cash_100"),
        ("rs_desc", "cash_100"),
    )
    for r_mode, ov in sizing_specs:
        for sz_mode in SIZING_MODES:
            sim = simulate_portfolio_curve(
                tape,
                strategy_ids=strategy_ids,
                initial_capital_hkd=500_000.0,
                max_positions=10,
                cost_bps=50.0,
                bear_overlay=ov,
                price_filter="all",
                rank_mode=r_mode,
                impact_mode="fixed",
                max_participation_pct=None,
                sizing_mode=sz_mode,
            )
            sizing_audit[f"{r_mode}__{ov}__{sz_mode}"] = _pack_audit_row(
                sim,
                rank_mode=r_mode,
                bear_overlay=ov,
                capital_hkd=500_000.0,
                impact_mode="fixed",
                max_part_pct=None,
                sizing_mode=sz_mode,
            )

    return {
        "portfolioRankAudit": rank_audit,
        "portfolioScalabilityAudit": scalability_audit,
        "portfolioSizingAudit": sizing_audit,
    }


def backfill_tape_atr14_from_cache(tape: dict[str, Any], cache_dir: str | Path) -> dict[str, int]:
    """Backfill strictly causal signal-day Wilder ATR14% bps column ``a`` from cached 2,000-bar JSONs."""
    from .corporate_actions import build_multiplicative_adjusted_bars
    from .data_loader import parse_kline_payload
    from .indicators import wilder_atr

    root = Path(cache_dir)
    kline_dir = root if any(root.glob("hk*_2000.json")) else (root / "klines")
    dates: list[str] = list(tape.get("dates") or [])
    codes: list[str] = [str(c).zfill(5) for c in (tape.get("codes") or [])]

    atr_by_code_date: dict[int, dict[str, int]] = {}
    codes_loaded = 0
    for ci, code in enumerate(codes):
        p = kline_dir / f"hk{code}_2000.json"
        if not p.is_file():
            continue
        try:
            payload = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        raw_bars = parse_kline_payload(payload, code)
        if not raw_bars:
            continue
        adj_bars, _ = build_multiplicative_adjusted_bars(raw_bars)
        if not adj_bars:
            continue
        highs = [float(b.high) for b in adj_bars]
        lows = [float(b.low) for b in adj_bars]
        closes = [float(b.close) for b in adj_bars]
        atr14 = wilder_atr(highs, lows, closes, 14)

        date_map: dict[str, int] = {}
        last_active_idx = -1
        for i, bar in enumerate(adj_bars):
            if last_active_idx >= 0:
                atr_t = atr14[last_active_idx]
                c_t = closes[last_active_idx]
                if atr_t is not None and atr_t > 0.0 and c_t > 0.0:
                    bps = max(25, min(3000, int(math.floor((atr_t / c_t) * 10_000.0 + 0.5))))
                    date_map[bar.date] = bps
            if float(bar.volume) > 0.0:
                last_active_idx = i
        atr_by_code_date[ci] = date_map
        codes_loaded += 1

    exact_hits = 0
    total_trades = 0
    for col in (tape.get("strategies") or {}).values():
        e_arr = col.get("e") or []
        c_arr = col.get("c") or []
        a_arr: list[int] = []
        for idx in range(len(e_arr)):
            total_trades += 1
            ei = int(e_arr[idx])
            ci = int(c_arr[idx])
            entry_dt = dates[ei] if 0 <= ei < len(dates) else ""
            hit = atr_by_code_date.get(ci, {}).get(entry_dt)
            if hit is not None:
                exact_hits += 1
                a_arr.append(hit)
            else:
                a_arr.append(350)
        col["a"] = a_arr

    return {
        "codesLoaded": codes_loaded,
        "exactHits": exact_hits,
        "totalTrades": total_trades,
    }
