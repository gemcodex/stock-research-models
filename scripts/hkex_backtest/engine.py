"""Zero-Look-Ahead HKEX Backtest Simulation Engine (Pure Python 3.12 Stdlib).

Key execution guarantees:
  - Lagged ``[t-20, t-1]`` 20D average daily turnover >= ``min_avg_turnover_20d_hkd``
    (bar ``t`` excluded from eligibility check).
  - ZERO share-price floor by default (``min_price_hkd: float | None = None``, 2A amended).
  - Next-day ``Open_{t+1}`` entry; cancelled if ``Volume_{t+1} == 0``.
  - Gap-through stop fill at ``Open_k`` when ``Open_k <= stop_price``.
  - Conservative intrabar tie-break: stop checked strictly before target.
  - Multi-day suspension hold-through until first resumed ``Open`` (``Volume > 0``).
  - Exact 50 / 75 / 100 bps round-trip cost stress (additive convention).
  - Chronological IS / 60-day Purge Gap / Sealed OOS split with zero cross-split leakage.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Mapping, Sequence

from .microstructure import STATUTORY_ROUND_TRIP_RATE, get_tick_size_2026
from .strategies import StrategySpec, build_stock_indicators, classify_hsi_regime


def _field(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def classify_price_tier(raw_price: float) -> str:
    """Half-open raw HKD price tier bucket."""
    if raw_price < 1.0:
        return "lt_1_hkd"
    if raw_price < 5.0:
        return "1_to_5_hkd"
    if raw_price < 20.0:
        return "5_to_20_hkd"
    return "gte_20_hkd"


def classify_mcap_tier(mcap_yi: float | None) -> str:
    """Classify HKEX stock market cap (in 100M HKD / 億港元) into tiers."""
    if mcap_yi is None or not math.isfinite(mcap_yi) or mcap_yi <= 0:
        return "unknown"
    if mcap_yi >= 500.0:
        return "large_cap"
    if mcap_yi >= 100.0:
        return "mid_cap"
    return "small_cap"


def _estimate_micro_cost_bps(raw_price: float) -> int:
    """Estimate round-trip microstructure friction (bps): statutory + 6 bps buffer + 1 tick spread."""
    if not isinstance(raw_price, (int, float)) or isinstance(raw_price, bool):
        return 50
    px = float(raw_price)
    if px <= 0.0 or not math.isfinite(px):
        return 50
    val = STATUTORY_ROUND_TRIP_RATE * 10_000.0 + 6.0 + (get_tick_size_2026(px) / px) * 10_000.0
    return max(28, min(2500, int(math.floor(val + 0.5))))


def _point_in_time_mcap_tier(bars: Sequence[Any], t: int, fallback_mcap_yi: Any) -> str:
    """Infer causal trailing 20-bar market-cap tier (億港元) from amount_hkd / turnover_pct."""
    samples: list[float] = []
    start_idx = max(0, t - 19)
    for bar in bars[start_idx : t + 1]:
        amt = _field(bar, "amount_hkd", 0.0)
        tp = _field(bar, "turnover_pct", 0.0)
        if (
            isinstance(amt, (int, float))
            and not isinstance(amt, bool)
            and isinstance(tp, (int, float))
            and not isinstance(tp, bool)
        ):
            amt_f = float(amt)
            tp_f = float(tp)
            if math.isfinite(amt_f) and math.isfinite(tp_f) and amt_f > 0.0 and tp_f > 0.0001:
                implied_yi = amt_f / (tp_f * 1_000_000.0)
                if math.isfinite(implied_yi) and implied_yi > 0.0:
                    samples.append(implied_yi)
    if samples:
        samples.sort()
        mid = len(samples) // 2
        median_yi = 0.5 * (samples[mid - 1] + samples[mid]) if len(samples) % 2 == 0 else samples[mid]
        return classify_mcap_tier(median_yi)
    return classify_mcap_tier(fallback_mcap_yi)


@dataclass
class BacktestConfig:
    """Backtest simulation configuration (defaults honor amended 2A & 3A rules)."""

    min_avg_turnover_20d_hkd: float = 10_000_000.0
    min_price_hkd: float | None = None  # Amended 2A: NO >= 1 HKD price floor!
    round_trip_cost_bps: float = 50.0
    cost_stress_bps: tuple[float, ...] = (50.0, 75.0, 100.0)
    is_start: str = "2019-11-01"
    is_end: str = "2023-12-31"
    purge_days: int = 60
    oos_start: str = "2024-04-01"
    oos_end: str = "2026-12-31"
    warmup_bars: int = 20


@dataclass
class TradeRecord:
    """Single closed simulated trade with full audit metadata."""

    code: str
    strategy_id: str
    signal_date: str
    entry_date: str
    exit_date: str
    entry_price: float
    exit_price: float
    raw_entry_price: float
    hold_days: int
    exit_reason: str
    price_tier: str
    mcap_tier: str
    regime: str
    split: str
    gross_return: float
    net_returns: dict[str, float]
    signal_rs_pct: int = 500
    signal_adt20_m: float = 0.0
    signal_atr14_bps: int = 350
    micro_cost_bps: int = 50


@dataclass
class StrategyRunResult:
    """Full output of simulating one ``StrategySpec`` across a dataset."""

    strategy_id: str
    family: str
    name_zh: str
    horizon: str
    regime_gated: bool
    trades: list[TradeRecord]
    eligible_stock_days: int = 0
    is_metrics: dict[str, Any] = field(default_factory=dict)
    oos_metrics: dict[str, Any] = field(default_factory=dict)
    regime_breakdown: dict[str, Any] = field(default_factory=dict)
    price_tier_breakdown: dict[str, Any] = field(default_factory=dict)
    mcap_tier_breakdown: dict[str, Any] = field(default_factory=dict)
    concentration_audit: dict[str, Any] = field(default_factory=dict)


def build_market_context(
    dataset: Mapping[str, Any],
    config: BacktestConfig,
    precomputed_ind: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build causal market-wide context (HSI regime, benchmark returns, cross-sectional RS)."""
    benchmarks = dataset.get("benchmarks") or {}
    hsi_bars = list(benchmarks.get("hkHSI") or [])
    hsi_regime_map: dict[str, str] = {}
    hsi_close_map: dict[str, float] = {}
    hsi_ret60: dict[str, float] = {}

    if hsi_bars:
        regimes = classify_hsi_regime(hsi_bars)
        hsi_closes = [float(_field(b, "close")) for b in hsi_bars]
        for idx, b in enumerate(hsi_bars):
            dt = str(_field(b, "date"))
            hsi_regime_map[dt] = regimes[idx]
            hsi_close_map[dt] = hsi_closes[idx]
            if idx >= 60 and hsi_closes[idx - 60] > 0.0:
                hsi_ret60[dt] = hsi_closes[idx] / hsi_closes[idx - 60] - 1.0

    # Causal cross-sectional RS (60D return skipping last 5D, normalized by 60D vol)
    stocks = dataset.get("stocks") or {}
    rs_scores_by_date: dict[str, list[tuple[float, str]]] = {}
    if len(stocks) >= 10:
        for code, bars in stocks.items():
            if len(bars) < 70:
                continue
            ind = precomputed_ind.get(code) if precomputed_ind else None
            closes = ind["closes"] if ind else [float(_field(b, "close")) for b in bars]
            dates = ind["dates"] if ind else [str(_field(b, "date")) for b in bars]
            vols = ind["vols"] if ind else [float(_field(b, "volume")) for b in bars]
            amounts = ind["amounts"] if (ind and "amounts" in ind) else [float(_field(b, "amount_hkd", 0.0)) for b in bars]
            if ind and "prefix_amt" in ind:
                prefix = ind["prefix_amt"]
            else:
                prefix = [0.0]
                for a in amounts:
                    prefix.append(prefix[-1] + a)
            prefix_abs = [0.0] * len(bars)
            for j in range(1, len(bars)):
                if closes[j - 1] > 0.0:
                    prefix_abs[j] = prefix_abs[j - 1] + abs(closes[j] / closes[j - 1] - 1.0)
                else:
                    prefix_abs[j] = prefix_abs[j - 1]
            for i in range(65, len(bars)):
                if vols[i] <= 0.0:
                    continue
                adt20 = (prefix[i] - prefix[i - 20]) / 20.0
                if adt20 < config.min_avg_turnover_20d_hkd:
                    continue
                if config.min_price_hkd is not None and float(_field(bars[i], "raw_close")) < config.min_price_hkd:
                    continue
                p_end = closes[i - 5]
                p_start = closes[i - 65]
                if p_start <= 0.0 or p_end <= 0.0:
                    continue
                r60 = p_end / p_start - 1.0
                avg_vol_move = (prefix_abs[i - 5] - prefix_abs[i - 65]) / 60.0
                score = r60 / max(avg_vol_move, 0.005)
                rs_scores_by_date.setdefault(dates[i], []).append((score, code))

    xs_top_decile_by_date: dict[str, set[str]] = {}
    rs_pct_by_date: dict[str, dict[str, int]] = {}
    for dt, scored in rs_scores_by_date.items():
        if len(scored) < 5:
            continue
        scored.sort(key=lambda x: (-x[0], x[1]))
        n_scored = len(scored)
        top_k = max(1, int(math.ceil(0.10 * n_scored)))
        xs_top_decile_by_date[dt] = {code for _, code in scored[:top_k]}
        denom = n_scored - 1
        rs_pct_by_date[dt] = {
            code: (int(round((denom - rank_idx) * 1000.0 / denom)) if denom > 0 else 500)
            for rank_idx, (_, code) in enumerate(scored)
        }

    return {
        "hsi_regime_map": hsi_regime_map,
        "hsi_close_map": hsi_close_map,
        "hsi_ret60": hsi_ret60,
        "xs_top_decile_by_date": xs_top_decile_by_date,
        "rs_pct_by_date": rs_pct_by_date,
    }


def _assign_split(entry_date: str, exit_date: str, config: BacktestConfig) -> str:
    if config.is_start <= entry_date <= config.is_end:
        if exit_date < config.oos_start:
            return "IS"
        return "CROSS_BOUNDARY"
    if config.oos_start <= entry_date <= config.oos_end:
        return "OOS"
    if config.is_end < entry_date < config.oos_start:
        return "PURGE"
    return "PRE_IS" if entry_date < config.is_start else "POST_OOS"


def _compute_cost_block(trades: Sequence[TradeRecord], bps_key: str) -> dict[str, float]:
    n = len(trades)
    if n == 0:
        return {
            "nTrades": 0.0,
            "winRate": 0.0,
            "profitFactor": 0.0,
            "expectancy": 0.0,
            "netExpectancy": 0.0,
            "grossExpectancy": 0.0,
            "avgWin": 0.0,
            "avgLoss": 0.0,
            "totalReturn": 0.0,
            "cagr": 0.0,
            "sharpe": 0.0,
            "sortino": 0.0,
            "maxDrawdown": 0.0,
            "avgHoldDays": 0.0,
        }
    rets = [t.net_returns[bps_key] for t in trades]
    gross_rets = [t.gross_return for t in trades]
    wins = [r for r in rets if r > 0.0]
    losses = [r for r in rets if r <= 0.0]
    sum_w = sum(wins)
    sum_l = abs(sum(losses))
    pf = (sum_w / sum_l) if sum_l > 0.0 else (99.0 if sum_w > 0.0 else 0.0)
    mean_r = sum(rets) / n
    var_r = sum((r - mean_r) ** 2 for r in rets) / max(1, n - 1)
    sd_r = math.sqrt(var_r)
    downside_sq = sum(r * r for r in losses) / n
    down_sd = math.sqrt(downside_sq)

    avg_hold = sum(t.hold_days for t in trades) / n
    trades_per_year = min(252.0 / max(1.0, avg_hold), float(n))
    sharpe = (mean_r / sd_r) * math.sqrt(trades_per_year) if sd_r > 0.0 else 0.0
    sortino = (mean_r / down_sd) * math.sqrt(trades_per_year) if down_sd > 0.0 else 0.0

    # Equal-slot 10-position portfolio curve ordered chronologically by exit_date
    ordered = sorted(trades, key=lambda x: (x.exit_date, x.entry_date, x.code))
    eq = 1.0
    peak = 1.0
    max_dd = 0.0
    for t in ordered:
        r = t.net_returns[bps_key]
        eq *= max(0.01, 1.0 + r * 0.10)
        if eq > peak:
            peak = eq
        dd = (peak - eq) / peak if peak > 0.0 else 0.0
        if dd > max_dd:
            max_dd = dd

    # Span years from earliest entry to latest exit (min 0.5 yr)
    min_dt = min(t.entry_date for t in trades)
    max_dt = max(t.exit_date for t in trades)
    try:
        import datetime
        span_days = (datetime.date.fromisoformat(max_dt) - datetime.date.fromisoformat(min_dt)).days
        years = max(span_days / 365.25, 0.5)
    except ValueError:
        years = 1.0
    cagr = (eq ** (1.0 / years) - 1.0) if eq > 0.0 else -1.0

    return {
        "nTrades": float(n),
        "winRate": round(len(wins) / n, 6),
        "profitFactor": round(min(pf, 99.0), 4),
        "expectancy": round(mean_r, 6),
        "netExpectancy": round(mean_r, 6),
        "grossExpectancy": round(sum(gross_rets) / n, 6),
        "avgWin": round((sum_w / len(wins)) if wins else 0.0, 6),
        "avgLoss": round((sum(losses) / len(losses)) if losses else 0.0, 6),
        "totalReturn": round(eq - 1.0, 6),
        "cagr": round(cagr, 6),
        "sharpe": round(sharpe, 4),
        "sortino": round(sortino, 4),
        "maxDrawdown": round(max_dd, 6),
        "avgHoldDays": round(avg_hold, 2),
    }


def _compute_concentration(trades: Sequence[TradeRecord], bps_key: str = "50") -> dict[str, Any]:
    if not trades:
        return {
            "distinctStocks": 0,
            "maxSingleStockPnlShare": 0.0,
            "maxSingleYearPnlShare": 0.0,
            "topStockCode": None,
            "topYear": None,
        }
    stock_pnl: dict[str, float] = {}
    year_pnl: dict[str, float] = {}
    pos_total = 0.0
    for t in trades:
        r = t.net_returns[bps_key]
        if r > 0.0:
            pos_total += r
            stock_pnl[t.code] = stock_pnl.get(t.code, 0.0) + r
            yr = t.exit_date[:4]
            year_pnl[yr] = year_pnl.get(yr, 0.0) + r
    distinct = len({t.code for t in trades})
    if pos_total <= 0.0:
        return {
            "distinctStocks": distinct,
            "maxSingleStockPnlShare": 1.0,
            "maxSingleYearPnlShare": 1.0,
            "topStockCode": None,
            "topYear": None,
        }
    top_stock, top_s_val = max(stock_pnl.items(), key=lambda kv: kv[1])
    top_year, top_y_val = max(year_pnl.items(), key=lambda kv: kv[1])
    return {
        "distinctStocks": distinct,
        "maxSingleStockPnlShare": round(top_s_val / pos_total, 4),
        "maxSingleYearPnlShare": round(top_y_val / pos_total, 4),
        "topStockCode": top_stock,
        "topYear": top_year,
    }


def _aggregate_metrics(trades: Sequence[TradeRecord], stress_bps: tuple[float, ...]) -> dict[str, Any]:
    by_cost: dict[str, dict[str, float]] = {}
    for bps in stress_bps:
        key = str(int(round(bps)))
        by_cost[key] = _compute_cost_block(trades, key)
    base_key = "50" if "50" in by_cost else next(iter(by_cost.keys()))
    base = by_cost[base_key]
    conc = _compute_concentration(trades, bps_key=base_key)
    n_trades = len(trades)
    if n_trades > 0:
        micro_exp = sum(t.gross_return - t.micro_cost_bps / 10_000.0 for t in trades) / n_trades
        delist_haircut_exp = (
            sum(
                (t.net_returns.get("50", t.net_returns[base_key]) - 0.50)
                if t.exit_reason == "delisted_last_bar"
                else t.net_returns.get("50", t.net_returns[base_key])
                for t in trades
            )
            / n_trades
        )
        delisted_exit_count = sum(1 for t in trades if t.exit_reason == "delisted_last_bar")
    else:
        micro_exp = 0.0
        delist_haircut_exp = 0.0
        delisted_exit_count = 0
    out: dict[str, Any] = {
        **base,
        "byCostBps": by_cost,
        "expectancy_50bps": by_cost.get("50", base)["expectancy"],
        "expectancy_75bps": by_cost.get("75", base)["expectancy"],
        "expectancy_100bps": by_cost.get("100", base)["expectancy"],
        "netExpectancyMicroCost": round(micro_exp, 6),
        "delistingHaircut50Expectancy": round(delist_haircut_exp, 6),
        "delistedExitCount": int(delisted_exit_count),
        "distinctStocks": conc["distinctStocks"],
        "maxSingleStockPnlShare": conc["maxSingleStockPnlShare"],
        "maxSingleYearPnlShare": conc["maxSingleYearPnlShare"],
        "concentrationAudit": conc,
    }
    return out


def _group_breakdown(trades: Sequence[TradeRecord], key_fn: Any, labels: Sequence[str]) -> dict[str, Any]:
    grouped: dict[str, list[TradeRecord]] = {lbl: [] for lbl in labels}
    for t in trades:
        lbl = key_fn(t)
        grouped.setdefault(lbl, []).append(t)
    return {lbl: _compute_cost_block(lst, "50") for lbl, lst in grouped.items()}


def simulate_strategy(
    strategy: StrategySpec,
    dataset: Mapping[str, Any],
    config: BacktestConfig | None = None,
    *,
    market_ctx: Mapping[str, Any] | None = None,
    precomputed_ind: Mapping[str, dict[str, Any]] | None = None,
) -> StrategyRunResult:
    """Simulate a single ``StrategySpec`` across ``dataset`` with zero look-ahead."""
    cfg = config or BacktestConfig()
    stocks = dataset.get("stocks") or {}
    universe = dataset.get("universe") or {}

    if market_ctx is None:
        mctx = build_market_context(dataset, cfg, precomputed_ind=dict(precomputed_ind) if precomputed_ind else None)
    else:
        mctx = market_ctx
    rs_pct_by_date = mctx.get("rs_pct_by_date") or {}

    hsi_regime_map: dict[str, str] = mctx.get("hsi_regime_map") or {}
    stress_bps = tuple(cfg.cost_stress_bps) if cfg.cost_stress_bps else (50.0, 75.0, 100.0)

    trades: list[TradeRecord] = []
    eligible_stock_days = 0

    for code in sorted(stocks.keys()):
        bars = stocks[code]
        n = len(bars)
        if n < 22:
            continue

        ind = precomputed_ind.get(code) if precomputed_ind else None
        if ind is None:
            ind = build_stock_indicators(bars)

        dates = ind["dates"]
        opens = ind["opens"]
        highs = ind["highs"]
        lows = ind["lows"]
        closes = ind["closes"]
        vols = ind["vols"]
        atr14 = ind["atr14"]
        amounts = ind.get("amounts")
        if amounts is None:
            amounts = [float(_field(b, "amount_hkd", 0.0)) for b in bars]
        raw_closes = ind.get("raw_closes")
        if raw_closes is None:
            raw_closes = [float(_field(b, "raw_close", closes[idx])) for idx, b in enumerate(bars)]
        raw_opens = ind.get("raw_opens")
        if raw_opens is None:
            raw_opens = [float(_field(b, "raw_open", opens[idx])) for idx, b in enumerate(bars)]

        prefix_amt = ind.get("prefix_amt")
        if prefix_amt is None:
            prefix_amt = [0.0]
            for a in amounts:
                prefix_amt.append(prefix_amt[-1] + a)

        # Count eligible stock-days strictly lagged [t-20, t-1] with NO price floor by default
        for t in range(20, n):
            if vols[t] <= 0.0:
                continue
            adt20 = (prefix_amt[t] - prefix_amt[t - 20]) / 20.0
            if adt20 < cfg.min_avg_turnover_20d_hkd:
                continue
            if cfg.min_price_hkd is not None and raw_closes[t] < cfg.min_price_hkd:
                continue
            eligible_stock_days += 1

        meta_info = universe.get(code) or {}
        is_delisted = bool(meta_info.get("isDelisted"))
        mcap_tier = classify_mcap_tier(meta_info.get("mcapYi"))

        stock_ctx = {"code": code, "bars": bars, "ind": ind, "universe": meta_info}
        raw_signals = strategy.generate_signals(stock_ctx, mctx) or []

        # Normalize & sort signals chronologically by bar_idx
        norm_signals: list[tuple[int, Any]] = []
        for sig in raw_signals:
            s_idx = _field(sig, "bar_idx")
            if s_idx is None:
                s_idx = _field(sig, "index")
            if s_idx is None:
                continue
            s_idx_int = int(s_idx)
            if 20 <= s_idx_int < n - 1:
                norm_signals.append((s_idx_int, sig))
        norm_signals.sort(key=lambda x: x[0])

        busy_until = -1
        for t, sig in norm_signals:
            if t <= busy_until:
                continue
            if vols[t] <= 0.0:
                continue
            # Strictly lagged [t-20, t-1] ADT filter (bar t excluded!)
            adt20 = (prefix_amt[t] - prefix_amt[t - 20]) / 20.0
            if adt20 < cfg.min_avg_turnover_20d_hkd:
                continue
            # Amended 2A: NO price floor when min_price_hkd is None
            if cfg.min_price_hkd is not None and raw_closes[t] < cfg.min_price_hkd:
                continue

            entry_regime = hsi_regime_map.get(dates[t], "sideways")
            if strategy.regime_gated and entry_regime == "bear":
                continue

            entry_idx = t + 1
            if entry_idx >= n or vols[entry_idx] <= 0.0 or opens[entry_idx] <= 0.0:
                # Cancel order if next bar is suspended (Volume == 0)
                continue

            entry_price = opens[entry_idx]
            raw_entry_price = raw_opens[entry_idx] if raw_opens[entry_idx] > 0.0 else entry_price

            sig_stop = _field(sig, "stop_price")
            sig_target = _field(sig, "target_price")
            sig_hold = _field(sig, "max_hold_days")
            max_hold = int(sig_hold) if sig_hold is not None else int(strategy.max_hold_days)
            if max_hold < 1:
                max_hold = 1

            stop_price: float | None = float(sig_stop) if sig_stop is not None else None
            target_price: float | None = float(sig_target) if sig_target is not None else None

            if stop_price is None and strategy.stop_atr_mult is not None:
                atr_val = atr14[t]
                if atr_val is not None and atr_val > 0.0:
                    cand_stop = entry_price - strategy.stop_atr_mult * atr_val
                    stop_price = cand_stop if cand_stop > 0.0 else entry_price * 0.50

            if (
                target_price is None
                and strategy.target_r_mult is not None
                and stop_price is not None
                and entry_price > stop_price
            ):
                target_price = entry_price + strategy.target_r_mult * (entry_price - stop_price)

            exit_idx: int | None = None
            exit_price: float = entry_price
            exit_reason: str = "time_stop"
            pending_ind_exit = False

            for k in range(entry_idx, n):
                if vols[k] <= 0.0:
                    # Multi-day suspension hold-through until first resumed bar with Volume > 0
                    continue

                time_due = (k - entry_idx) >= max_hold
                if pending_ind_exit:
                    exit_idx = k
                    exit_price = opens[k]
                    exit_reason = "indicator_exit"
                    break

                # Gap-through stop fill at Open_k (including overdue stop during suspension)
                if stop_price is not None and opens[k] <= stop_price:
                    exit_idx = k
                    exit_price = opens[k]
                    exit_reason = "stop_gap"
                    break

                # Time stop matured (including maturing during suspension -> fill at resumed Open_k)
                if time_due:
                    exit_idx = k
                    exit_price = opens[k]
                    exit_reason = "time_stop"
                    break

                # Conservative intrabar tie-break: STOP checked strictly BEFORE TARGET
                if stop_price is not None and lows[k] <= stop_price:
                    exit_idx = k
                    exit_price = stop_price
                    exit_reason = "stop_hit"
                    break

                if target_price is not None and highs[k] >= target_price:
                    exit_idx = k
                    exit_price = target_price
                    exit_reason = "target_hit"
                    break

                # Causal end-of-bar dynamic exit rule -> fills strictly at next active Open
                if strategy.exit_check is not None and k >= entry_idx:
                    if strategy.exit_check(k, ind):
                        pending_ind_exit = True

                # Causal trailing stop update -> takes effect strictly starting bar k + 1
                if strategy.trailing_atr_mult is not None and atr14[k] is not None and atr14[k] > 0.0:
                    new_trail = highs[k] - strategy.trailing_atr_mult * atr14[k]
                    if stop_price is None or new_trail > stop_price:
                        stop_price = new_trail

            if exit_idx is None:
                # Close out at final active bar
                last_active = n - 1
                while last_active > entry_idx and vols[last_active] <= 0.0:
                    last_active -= 1
                exit_idx = last_active
                exit_price = closes[last_active]
                exit_reason = "delisted_last_bar" if is_delisted else "end_of_data"

            gross_ret = exit_price / entry_price - 1.0
            net_returns = {
                str(int(round(bps))): round(gross_ret - (bps / 10_000.0), 8)
                for bps in stress_bps
            }
            hold_days = max(1, exit_idx - entry_idx)
            split_label = _assign_split(dates[entry_idx], dates[exit_idx], cfg)
            atr_t = atr14[t]
            if atr_t is not None and atr_t > 0.0 and closes[t] > 0.0:
                sig_atr_bps = max(25, min(3000, int(math.floor((atr_t / closes[t]) * 10_000.0 + 0.5))))
            else:
                sig_atr_bps = 350
            trades.append(
                TradeRecord(
                    code=code,
                    strategy_id=strategy.id,
                    signal_date=dates[t],
                    entry_date=dates[entry_idx],
                    exit_date=dates[exit_idx],
                    entry_price=round(entry_price, 6),
                    exit_price=round(exit_price, 6),
                    raw_entry_price=round(raw_entry_price, 6),
                    hold_days=hold_days,
                    exit_reason=exit_reason,
                    price_tier=classify_price_tier(raw_entry_price),
                    mcap_tier=_point_in_time_mcap_tier(bars, t, meta_info.get("mcapYi")),
                    regime=entry_regime,
                    split=split_label,
                    gross_return=round(gross_ret, 8),
                    net_returns=net_returns,
                    signal_rs_pct=int(rs_pct_by_date.get(dates[t], {}).get(code, 500)),
                    signal_adt20_m=round(adt20 / 1_000_000.0, 2),
                    signal_atr14_bps=sig_atr_bps,
                    micro_cost_bps=_estimate_micro_cost_bps(raw_entry_price),
                )
            )
            if split_label == "PURGE" and dates[exit_idx] >= cfg.oos_start:
                # Sealed OOS window starts fresh; do not suppress OOS entries with a Purge Gap trade
                busy_until = -1
                for j in range(entry_idx, exit_idx):
                    if dates[j] < cfg.oos_start:
                        busy_until = j
            else:
                busy_until = exit_idx

    is_trades = [tr for tr in trades if tr.split == "IS"]
    oos_trades = [tr for tr in trades if tr.split == "OOS"]
    eval_oos = oos_trades if oos_trades else trades

    is_metrics = _aggregate_metrics(is_trades, stress_bps)
    oos_metrics = _aggregate_metrics(oos_trades, stress_bps)
    regime_breakdown = _group_breakdown(eval_oos, lambda tr: tr.regime, ("bull", "sideways", "bear"))
    price_tier_breakdown = _group_breakdown(
        eval_oos,
        lambda tr: tr.price_tier,
        ("lt_1_hkd", "1_to_5_hkd", "5_to_20_hkd", "gte_20_hkd"),
    )
    gte_1_trades = [tr for tr in eval_oos if tr.price_tier != "lt_1_hkd"]
    price_tier_breakdown["gte_1_hkd_agg"] = _compute_cost_block(gte_1_trades, "50")
    mcap_tier_breakdown = _group_breakdown(
        eval_oos,
        lambda tr: tr.mcap_tier,
        ("large_cap", "mid_cap", "small_cap", "unknown"),
    )
    conc = _compute_concentration(eval_oos, bps_key="50")

    return StrategyRunResult(
        strategy_id=strategy.id,
        family=strategy.family,
        name_zh=strategy.name_zh,
        horizon=strategy.horizon,
        regime_gated=strategy.regime_gated,
        trades=trades,
        eligible_stock_days=eligible_stock_days,
        is_metrics=is_metrics,
        oos_metrics=oos_metrics,
        regime_breakdown=regime_breakdown,
        price_tier_breakdown=price_tier_breakdown,
        mcap_tier_breakdown=mcap_tier_breakdown,
        concentration_audit=conc,
    )
