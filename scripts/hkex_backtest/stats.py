"""Anti-Overfitting Statistics, Baselines & Promotion Gate (Pure Python 3.12 Stdlib).

Implements:
  - Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio (DSR) using unannualised
    per-period Sharpe ratio, Pearson kurtosis (``fisher=False``), skewness, exact
    ``n_trials``, and cross-trial Sharpe variance ``var_sr_trials``.
  - Newey-West (1987) Bartlett-kernel HAC t-statistic.
  - Deterministic baselines: HSI / 02800.HK Buy-and-Hold, Equal-Weight Liquid
    Universe Buy-and-Hold (strictly honoring 2A NO >= 1 HKD price floor), and
    seeded Exposure-Matched Random-Entry Null.
  - Three-tier Promotion Gate (``verified`` / ``watch`` / ``ineffective``).
"""

from __future__ import annotations

import math
import random
from typing import Any, Mapping, Sequence

EULER_MASCHERONI: float = 0.5772156649015328606


def _norm_cdf(z: float) -> float:
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def _norm_inv_cdf(p: float) -> float:
    """Peter J. Acklam inverse normal CDF + 1 Halley refinement step."""
    if not (0.0 < p < 1.0):
        raise ValueError(f"p must lie strictly in (0, 1), got {p}")
    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        x = (
            (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5])
            / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
        )
    elif p <= phigh:
        q = p - 0.5
        r = q * q
        x = (
            (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5])
            * q
            / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
        )
    else:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        x = -(
            (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5])
            / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
        )
    err = _norm_cdf(x) - p
    pdf = math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)
    u = err / pdf
    return x - u / (1.0 + 0.5 * x * u)


def deflated_sharpe_ratio(
    returns: Sequence[float],
    n_trials: int,
    var_sr_trials: float,
    ddof: int = 1,
) -> dict[str, float]:
    """Compute Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio (DSR).

    Uses unannualised per-period Sharpe ratio and Pearson kurtosis (``fisher=False``).
    """
    clean = [float(r) for r in returns if math.isfinite(float(r))]
    n = len(clean)
    if n < 2:
        return {
            "dsr": 0.0,
            "sr": 0.0,
            "sr_0": 0.0,
            "skew": 0.0,
            "kurtosis": 3.0,
            "z": 0.0,
            "n_obs": float(n),
        }

    mean_r = sum(clean) / n
    diffs = [r - mean_r for r in clean]
    m2_pop = sum(d * d for d in diffs) / n
    m2_sr = sum(d * d for d in diffs) / max(1, n - ddof)

    sr_0 = 0.0
    if n_trials > 1 and var_sr_trials > 0.0 and math.isfinite(var_sr_trials):
        sr_0 = math.sqrt(var_sr_trials) * (
            (1.0 - EULER_MASCHERONI) * _norm_inv_cdf(1.0 - 1.0 / n_trials)
            + EULER_MASCHERONI * _norm_inv_cdf(1.0 - 1.0 / (n_trials * math.e))
        )

    if m2_pop <= 0.0 or m2_sr <= 0.0:
        return {
            "dsr": 0.0,
            "sr": 0.0,
            "sr_0": sr_0,
            "skew": 0.0,
            "kurtosis": 3.0,
            "z": 0.0,
            "n_obs": float(n),
        }

    sr = mean_r / math.sqrt(m2_sr)
    std_p = math.sqrt(m2_pop)
    skew = (sum(d ** 3 for d in diffs) / n) / (std_p ** 3)
    kurt = (sum(d ** 4 for d in diffs) / n) / (std_p ** 4)
    denom_sq = 1.0 - skew * sr + ((kurt - 1.0) / 4.0) * (sr * sr)
    denom = math.sqrt(max(denom_sq, 1e-12))
    z = (sr - sr_0) * math.sqrt(n - 1.0) / denom
    return {
        "dsr": _norm_cdf(z),
        "sr": sr,
        "sr_0": sr_0,
        "skew": skew,
        "kurtosis": kurt,
        "z": z,
        "n_obs": float(n),
    }


def newey_west_tstat(
    excess_returns: Sequence[float],
    max_lag: int | None = None,
) -> float:
    """Compute Newey-West (1987) Bartlett-kernel HAC t-statistic for mean == 0."""
    xs = [float(x) for x in excess_returns if math.isfinite(float(x))]
    n = len(xs)
    if n < 2:
        return 0.0
    mean_x = sum(xs) / n
    e = [x - mean_x for x in xs]
    if max_lag is None:
        lag_cap = int(math.floor(4.0 * ((n / 100.0) ** (2.0 / 9.0))))
    else:
        lag_cap = int(max_lag)
    lag_cap = max(0, min(lag_cap, n - 1))

    if lag_cap == 0:
        var_ols = sum(v * v for v in e) / (n - 1)
        if var_ols <= 0.0:
            return 0.0
        return mean_x / math.sqrt(var_ols / n)

    gamma0 = sum(v * v for v in e) / n
    if gamma0 <= 0.0:
        return 0.0
    lrv = gamma0
    for lag in range(1, lag_cap + 1):
        w = 1.0 - lag / (lag_cap + 1.0)
        gl = sum(e[t] * e[t - lag] for t in range(lag, n)) / n
        lrv += 2.0 * w * gl
    if lrv <= 0.0:
        return 0.0
    return mean_x / math.sqrt(lrv / n)


def _bar_val(bar: Any, key: str) -> Any:
    if isinstance(bar, Mapping):
        return bar[key]
    return getattr(bar, key)


def _series_metrics(daily_returns: Sequence[float], cost_bps: float = 0.0) -> dict[str, float]:
    """Compute buy-and-hold equity metrics from daily return sequence."""
    n = len(daily_returns)
    if n == 0:
        return {
            "tradingDays": 0.0,
            "totalReturn": 0.0,
            "cagr": 0.0,
            "sharpe": 0.0,
            "maxDrawdown": 0.0,
            "expectancy": 0.0,
            "netExpectancy": 0.0,
            "winRate": 0.0,
        }
    cost_frac = cost_bps / 10_000.0
    eq = 1.0 - (cost_frac / 2.0)
    peak = eq
    max_dd = 0.0
    wins = 0
    for r in daily_returns:
        eq *= 1.0 + r
        if r > 0.0:
            wins += 1
        if eq > peak:
            peak = eq
        dd = (peak - eq) / peak if peak > 0.0 else 0.0
        if dd > max_dd:
            max_dd = dd
    eq *= 1.0 - (cost_frac / 2.0)
    total_ret = eq - 1.0
    years = max(n / 252.0, 1.0 / 252.0)
    cagr = (eq ** (1.0 / years) - 1.0) if eq > 0.0 else -1.0
    mean_r = sum(daily_returns) / n
    var_r = sum((r - mean_r) ** 2 for r in daily_returns) / max(1, n - 1)
    sd_r = math.sqrt(var_r)
    sharpe = (mean_r / sd_r) * math.sqrt(252.0) if sd_r > 0.0 else 0.0
    return {
        "tradingDays": float(n),
        "totalReturn": round(total_ret, 6),
        "cagr": round(cagr, 6),
        "sharpe": round(sharpe, 6),
        "maxDrawdown": round(max_dd, 6),
        "expectancy": round(mean_r, 6),
        "netExpectancy": round(mean_r, 6),
        "winRate": round(wins / n, 6),
    }


def _bh_window_metrics(
    bars: Sequence[Any],
    start_date: str,
    end_date: str,
    cost_bps: float = 0.0,
) -> dict[str, float]:
    daily_rets: list[float] = []
    for i in range(1, len(bars)):
        dt = str(_bar_val(bars[i], "date"))
        if start_date <= dt <= end_date:
            prev_c = float(_bar_val(bars[i - 1], "close"))
            cur_c = float(_bar_val(bars[i], "close"))
            if prev_c > 0.0 and cur_c > 0.0:
                daily_rets.append(cur_c / prev_c - 1.0)
    return _series_metrics(daily_rets, cost_bps=cost_bps)


def _equal_weight_liquid_metrics(
    stocks: Mapping[str, Sequence[Any]],
    start_date: str,
    end_date: str,
    min_avg_turnover_20d_hkd: float,
    min_price_hkd: float | None,
) -> tuple[dict[str, float], int]:
    """Equal-weight daily rebalanced liquid universe baseline (lagged 20D ADT, NO price floor by default)."""
    rets_by_date: dict[str, list[float]] = {}
    distinct_eligible_codes: set[str] = set()
    for code, bars in stocks.items():
        if len(bars) < 22:
            continue
        amounts = [float(_bar_val(b, "amount_hkd")) for b in bars]
        prefix = [0.0]
        for a in amounts:
            prefix.append(prefix[-1] + a)
        for i in range(21, len(bars)):
            dt = str(_bar_val(bars[i], "date"))
            if not (start_date <= dt <= end_date):
                continue
            prev_vol = float(_bar_val(bars[i - 1], "volume"))
            cur_vol = float(_bar_val(bars[i], "volume"))
            if prev_vol <= 0.0 or cur_vol <= 0.0:
                continue
            # Strictly lagged [t-20, t-1] liquidity check relative to decision close t = i-1
            # i.e. bar i return depends on eligibility known at close of i-1 (window [i-20, i-1] exclusive of i)
            adt20 = (prefix[i] - prefix[i - 20]) / 20.0
            if adt20 < min_avg_turnover_20d_hkd:
                continue
            raw_c_prev = float(_bar_val(bars[i - 1], "raw_close"))
            if min_price_hkd is not None and raw_c_prev < min_price_hkd:
                continue
            prev_c = float(_bar_val(bars[i - 1], "close"))
            cur_c = float(_bar_val(bars[i], "close"))
            if prev_c > 0.0 and cur_c > 0.0:
                ret = cur_c / prev_c - 1.0
                if math.isfinite(ret) and -0.95 < ret < 5.0:
                    rets_by_date.setdefault(dt, []).append(ret)
                    distinct_eligible_codes.add(code)

    sorted_dates = sorted(rets_by_date.keys())
    daily_eq = [sum(rets_by_date[d]) / len(rets_by_date[d]) for d in sorted_dates]
    return _series_metrics(daily_eq, cost_bps=0.0), len(distinct_eligible_codes)


def _random_entry_null_metrics(
    stocks: Mapping[str, Sequence[Any]],
    start_date: str,
    end_date: str,
    min_avg_turnover_20d_hkd: float,
    min_price_hkd: float | None,
    hold_days: int = 15,
    cost_bps: float = 50.0,
    max_samples: int = 600,
    seed: int = 42,
) -> dict[str, float]:
    """Seeded exposure-matched random-entry null baseline net of cost_bps."""
    rng = random.Random(seed)
    candidates: list[tuple[str, int]] = []
    for code, bars in sorted(stocks.items()):
        if len(bars) < 25 + hold_days:
            continue
        amounts = [float(_bar_val(b, "amount_hkd")) for b in bars]
        prefix = [0.0]
        for a in amounts:
            prefix.append(prefix[-1] + a)
        for t in range(20, len(bars) - hold_days - 1):
            dt = str(_bar_val(bars[t], "date"))
            if not (start_date <= dt <= end_date):
                continue
            if float(_bar_val(bars[t], "volume")) <= 0.0:
                continue
            if float(_bar_val(bars[t + 1], "volume")) <= 0.0:
                continue
            # Strictly lagged [t-20, t-1] ADT
            adt20 = (prefix[t] - prefix[t - 20]) / 20.0
            if adt20 < min_avg_turnover_20d_hkd:
                continue
            raw_c = float(_bar_val(bars[t], "raw_close"))
            if min_price_hkd is not None and raw_c < min_price_hkd:
                continue
            candidates.append((code, t))

    if not candidates:
        return {
            "nTrades": 0.0,
            "expectancy": 0.0,
            "netExpectancy": 0.0,
            "grossExpectancy": 0.0,
            "winRate": 0.0,
            "totalReturn": 0.0,
            "cagr": 0.0,
            "sharpe": 0.0,
            "maxDrawdown": 0.0,
            "seed": float(seed),
            "holdDays": float(hold_days),
        }

    chosen = (
        rng.sample(candidates, max_samples)
        if len(candidates) > max_samples
        else list(candidates)
    )
    cost_frac = cost_bps / 10_000.0
    gross_rets: list[float] = []
    net_rets: list[float] = []
    for code, t in chosen:
        bars = stocks[code]
        entry_px = float(_bar_val(bars[t + 1], "open"))
        if entry_px <= 0.0:
            continue
        exit_idx = min(t + 1 + hold_days, len(bars) - 1)
        while exit_idx < len(bars) - 1 and float(_bar_val(bars[exit_idx], "volume")) <= 0.0:
            exit_idx += 1
        exit_px = float(_bar_val(bars[exit_idx], "open"))
        if exit_px <= 0.0:
            continue
        gross = exit_px / entry_px - 1.0
        # Additive round-trip cost convention matching engine.py
        net = gross - cost_frac
        gross_rets.append(gross)
        net_rets.append(net)

    n = len(net_rets)
    if n == 0:
        return {
            "nTrades": 0.0,
            "expectancy": 0.0,
            "netExpectancy": 0.0,
            "grossExpectancy": 0.0,
            "winRate": 0.0,
            "totalReturn": 0.0,
            "cagr": 0.0,
            "sharpe": 0.0,
            "maxDrawdown": 0.0,
            "seed": float(seed),
            "holdDays": float(hold_days),
        }

    mean_net = sum(net_rets) / n
    mean_gross = sum(gross_rets) / n
    wins = sum(1 for r in net_rets if r > 0.0)
    var_net = sum((r - mean_net) ** 2 for r in net_rets) / max(1, n - 1)
    sd_net = math.sqrt(var_net)
    sr_trade = (mean_net / sd_net) if sd_net > 0.0 else 0.0
    # Approximate compounded return at 1/10 slot sizing to avoid wild overflow
    eq = 1.0
    peak = 1.0
    max_dd = 0.0
    for r in net_rets:
        eq *= max(0.01, 1.0 + r * 0.1)
        if eq > peak:
            peak = eq
        dd = (peak - eq) / peak if peak > 0.0 else 0.0
        if dd > max_dd:
            max_dd = dd

    return {
        "nTrades": float(n),
        "expectancy": round(mean_net, 6),
        "netExpectancy": round(mean_net, 6),
        "grossExpectancy": round(mean_gross, 6),
        "winRate": round(wins / n, 6),
        "totalReturn": round(eq - 1.0, 6),
        "cagr": round((eq ** (1.0 / 2.7) - 1.0) if eq > 0 else -1.0, 6),
        "sharpe": round(sr_trade * math.sqrt(252.0 / max(1, hold_days)), 6),
        "maxDrawdown": round(max_dd, 6),
        "seed": float(seed),
        "holdDays": float(hold_days),
    }


def compute_baselines(
    dataset: Mapping[str, Any],
    config: Any,
    seed: int = 42,
) -> dict[str, Any]:
    """Compute deterministic IS & OOS baselines across HSI, 02800.HK, EW Liquid, and Random Null."""
    benchmarks = dataset.get("benchmarks") or {}
    stocks = dataset.get("stocks") or {}

    is_start = str(getattr(config, "is_start", "2019-11-01"))
    is_end = str(getattr(config, "is_end", "2023-12-31"))
    oos_start = str(getattr(config, "oos_start", "2024-04-01"))
    oos_end = str(getattr(config, "oos_end", "2026-12-31"))
    min_adt = float(getattr(config, "min_avg_turnover_20d_hkd", 10_000_000.0))
    min_px = getattr(config, "min_price_hkd", None)
    base_cost = float(getattr(config, "round_trip_cost_bps", 50.0))

    hsi_bars = benchmarks.get("hkHSI") or []
    t2800_bars = benchmarks.get("hk02800") or []

    hsi_is = _bh_window_metrics(hsi_bars, is_start, is_end, cost_bps=0.0)
    hsi_oos = _bh_window_metrics(hsi_bars, oos_start, oos_end, cost_bps=0.0)
    t2800_is = _bh_window_metrics(t2800_bars, is_start, is_end, cost_bps=0.0)
    t2800_oos = _bh_window_metrics(t2800_bars, oos_start, oos_end, cost_bps=0.0)

    ew_is, ew_is_n = _equal_weight_liquid_metrics(stocks, is_start, is_end, min_adt, min_px)
    ew_oos, ew_oos_n = _equal_weight_liquid_metrics(stocks, oos_start, oos_end, min_adt, min_px)
    ew_is["distinctStocks"] = float(ew_is_n)
    ew_oos["distinctStocks"] = float(ew_oos_n)

    rnd_is = _random_entry_null_metrics(
        stocks, is_start, is_end, min_adt, min_px, hold_days=15, cost_bps=base_cost, seed=seed
    )
    rnd_oos = _random_entry_null_metrics(
        stocks, oos_start, oos_end, min_adt, min_px, hold_days=15, cost_bps=base_cost, seed=seed + 1
    )

    return {
        "hsi": {"is": hsi_is, "oos": hsi_oos, "isMetrics": hsi_is, "oosMetrics": hsi_oos, **hsi_oos},
        "tracker_02800": {
            "is": t2800_is,
            "oos": t2800_oos,
            "isMetrics": t2800_is,
            "oosMetrics": t2800_oos,
            **t2800_oos,
        },
        "equal_weight_liquid": {
            "is": ew_is,
            "oos": ew_oos,
            "isMetrics": ew_is,
            "oosMetrics": ew_oos,
            **ew_oos,
        },
        "random_entry_null": {
            "is": rnd_is,
            "oos": rnd_oos,
            "isMetrics": rnd_is,
            "oosMetrics": rnd_oos,
            **rnd_oos,
        },
    }


def _extract_bps_expectancy(oos_metrics: Mapping[str, Any], bps: int) -> float:
    by_cost = oos_metrics.get("byCostBps")
    if isinstance(by_cost, Mapping) and str(bps) in by_cost:
        block = by_cost[str(bps)]
        if isinstance(block, Mapping):
            for k in ("expectancy", "netExpectancy", "avg_return"):
                if k in block and block[k] is not None:
                    return float(block[k])
    for k in (f"expectancy_{bps}bps", f"expectancy{bps}", f"netExpectancy{bps}"):
        if k in oos_metrics and oos_metrics[k] is not None:
            return float(oos_metrics[k])
    if bps == 50:
        for k in ("expectancy", "netExpectancy", "net_expectancy"):
            if k in oos_metrics and oos_metrics[k] is not None:
                return float(oos_metrics[k])
    if bps == 75 and "stress_1_5x_expectancy" in oos_metrics:
        return float(oos_metrics["stress_1_5x_expectancy"])
    if bps == 100 and "stress_2_0x_expectancy" in oos_metrics:
        return float(oos_metrics["stress_2_0x_expectancy"])
    return 0.0


def evaluate_promotion_gate(
    oos_metrics: Mapping[str, Any],
    dsr: float,
    nw_tstat: float,
    baselines: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Classify a strategy into ``verified`` (實證推薦), ``watch`` (觀察級), or ``ineffective`` (已驗證無效).

    Strict anti-overfitting gate checking net expectancy at 50/75 bps, profit factor,
    sample size, distinct stocks, concentration ceiling, statistical significance
    (DSR or Newey-West HAC t-stat), and outperformance vs Random-Entry Null.
    """
    exp50 = _extract_bps_expectancy(oos_metrics, 50)
    exp75 = _extract_bps_expectancy(oos_metrics, 75)
    exp100 = _extract_bps_expectancy(oos_metrics, 100)

    by50 = (
        oos_metrics.get("byCostBps", {}).get("50", {})
        if isinstance(oos_metrics.get("byCostBps"), Mapping)
        else {}
    )
    pf = float(
        oos_metrics.get("profitFactor")
        or oos_metrics.get("profit_factor")
        or by50.get("profitFactor")
        or 0.0
    )
    n_trades = int(
        oos_metrics.get("nTrades")
        or oos_metrics.get("n_trades")
        or oos_metrics.get("trades")
        or by50.get("nTrades")
        or 0
    )
    conc = oos_metrics.get("concentrationAudit") or {}
    distinct_stocks = int(
        oos_metrics.get("distinctStocks")
        or oos_metrics.get("distinct_stocks")
        or conc.get("distinctStocks")
        or 0
    )
    max_stock_share = float(
        oos_metrics.get("maxSingleStockPnlShare")
        if oos_metrics.get("maxSingleStockPnlShare") is not None
        else (
            oos_metrics.get("max_single_stock_pnl_share")
            if oos_metrics.get("max_single_stock_pnl_share") is not None
            else conc.get("maxSingleStockPnlShare", 1.0)
        )
    )
    max_year_share = float(
        oos_metrics.get("maxSingleYearPnlShare")
        if oos_metrics.get("maxSingleYearPnlShare") is not None
        else (
            oos_metrics.get("max_single_year_pnl_share")
            if oos_metrics.get("max_single_year_pnl_share") is not None
            else conc.get("maxSingleYearPnlShare", 1.0)
        )
    )

    rnd_oos_exp = 0.0
    if isinstance(baselines, Mapping):
        rnd = baselines.get("random_entry_null") or {}
        if isinstance(rnd, Mapping):
            rnd_oos = rnd.get("oos") or rnd.get("oosMetrics") or rnd
            if isinstance(rnd_oos, Mapping):
                for k in ("expectancy", "netExpectancy"):
                    if k in rnd_oos and rnd_oos[k] is not None:
                        rnd_oos_exp = float(rnd_oos[k])
                        break

    checks = {
        "positiveNet50bps": exp50 > 0.0,
        "positiveStress75bps": exp75 > 0.0,
        "positiveStress100bps": exp100 > 0.0,
        "profitFactorGte1_20": pf >= 1.20,
        "sampleTradesGte100": n_trades >= 100,
        "distinctStocksGte20": distinct_stocks >= 20,
        "beatsRandomNull": exp50 > rnd_oos_exp,
        "statSigDsrOrNw": (float(dsr) >= 0.85) or (float(nw_tstat) >= 2.0),
        "highConvictionDsr": float(dsr) >= 0.95,
        "stockConcentrationOk": max_stock_share <= 0.15,
        "yearConcentrationOk": max_year_share <= 0.50,
    }

    verified_ok = (
        checks["positiveNet50bps"]
        and checks["positiveStress75bps"]
        and checks["profitFactorGte1_20"]
        and checks["sampleTradesGte100"]
        and checks["distinctStocksGte20"]
        and checks["beatsRandomNull"]
        and checks["statSigDsrOrNw"]
        and checks["stockConcentrationOk"]
        and checks["yearConcentrationOk"]
    )

    if verified_ok:
        status = "verified"
        label_zh = "實證推薦"
    elif (
        checks["positiveNet50bps"]
        and pf >= 1.02
        and n_trades >= 20
        and distinct_stocks >= 5
        and max_stock_share <= 0.35
    ):
        status = "watch"
        label_zh = "觀察級"
    else:
        status = "ineffective"
        label_zh = "已驗證無效"

    return {
        "status": status,
        "labelZh": label_zh,
        "checks": checks,
        "inputs": {
            "expectancy50bps": round(exp50, 6),
            "expectancy75bps": round(exp75, 6),
            "expectancy100bps": round(exp100, 6),
            "profitFactor": round(pf, 4),
            "nTrades": n_trades,
            "distinctStocks": distinct_stocks,
            "dsr": round(float(dsr), 6),
            "neweyWestTstat": round(float(nw_tstat), 4),
            "maxSingleStockPnlShare": round(max_stock_share, 4),
            "maxSingleYearPnlShare": round(max_year_share, 4),
            "randomNullOosExpectancy": round(rnd_oos_exp, 6),
        },
    }
