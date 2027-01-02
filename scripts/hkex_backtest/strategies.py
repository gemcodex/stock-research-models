"""Pre-Registered HKEX Technical Analysis Strategy Families (F1-F7) & Regime Classifier.

Pure Python 3.12 stdlib ONLY. Every indicator read at decision bar ``t`` depends
strictly on ``0..t`` (causal ``L3/R2`` pivots confirmed at ``p + 2``, completed prior-week
bars only, lagged ``[t-20, t-1]`` cross-sectional liquidity).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable, Mapping, Sequence

from .indicators import (
    bollinger_bands,
    bollinger_bandwidth,
    causal_pivots_high,
    causal_pivots_low,
    donchian_high,
    ema,
    macd,
    obv,
    rolling_mean,
    sma,
    weekly_indicators_aligned_causal,
    wilder_atr,
    wilder_rsi,
)


def _field(obj: Any, name: str) -> Any:
    if isinstance(obj, Mapping):
        return obj[name]
    return getattr(obj, name)


@dataclass
class SignalEvent:
    """Causal entry signal emitted at close of bar ``bar_idx`` for ``Open_{bar_idx+1}`` fill."""

    bar_idx: int
    date: str
    code: str
    side: str = "long"
    stop_price: float | None = None
    target_price: float | None = None
    max_hold_days: int | None = None
    reason: str = ""
    score: float = 1.0
    atr: float | None = None


@dataclass
class StrategySpec:
    """Pre-registered strategy specification."""

    id: str
    family: str
    name_zh: str
    horizon: str  # "short_3_15d" | "medium_15_60d"
    regime_gated: bool
    max_hold_days: int
    stop_atr_mult: float | None
    target_r_mult: float | None
    generate_signals: Callable[[Any, Any], list[SignalEvent]]
    trailing_atr_mult: float | None = None
    exit_check: Callable[[int, Mapping[str, Any]], bool] | None = None
    description_zh: str = ""


def classify_hsi_regime(hsi_bars: Sequence[Any]) -> list[str]:
    """Classify each bar as ``'bull'``, ``'sideways'``, or ``'bear'`` strictly causally.

    Rule:
      - ``bull``: ``close > sma200 and sma50 > sma200``
      - ``bear``: ``close < sma200 and sma50 < sma200``
      - ``sideways``: warmup (``sma200 is None``) or mixed alignment
    """
    if not hsi_bars:
        return []
    first = hsi_bars[0]
    if isinstance(first, (int, float)) and not isinstance(first, bool):
        closes = [float(x) for x in hsi_bars]
    else:
        closes = [float(_field(b, "close")) for b in hsi_bars]
    s50 = sma(closes, 50)
    s200 = sma(closes, 200)
    out: list[str] = []
    for c, m50, m200 in zip(closes, s50, s200):
        if m50 is None or m200 is None:
            out.append("sideways")
        elif c > m200 and m50 > m200:
            out.append("bull")
        elif c < m200 and m50 < m200:
            out.append("bear")
        else:
            out.append("sideways")
    return out


def _extract_adj_vol(b: Any) -> float:
    """Return split/dilution-adjusted volume when raw volume > 0, else 0.0 for suspensions."""
    raw_raw = b.get("volume") if isinstance(b, Mapping) else getattr(b, "volume", None)
    if raw_raw is None or isinstance(raw_raw, bool):
        raw_v = float(raw_raw) if isinstance(raw_raw, bool) else 0.0
    else:
        raw_v = float(raw_raw)
    if not math.isfinite(raw_v) or raw_v <= 0.0:
        return 0.0
    for key in ("adj_volume", "adjVolume"):
        av = b.get(key) if isinstance(b, Mapping) else getattr(b, key, None)
        if av is not None and not isinstance(av, bool):
            try:
                av_f = float(av)
            except (TypeError, ValueError):
                continue
            if math.isfinite(av_f) and av_f > 0.0:
                return av_f
    return raw_v


def build_stock_indicators(bars: Sequence[Any]) -> dict[str, Any]:
    """Precompute strictly causal daily & weekly indicator arrays for one stock."""
    opens = [float(_field(b, "open")) for b in bars]
    highs = [float(_field(b, "high")) for b in bars]
    lows = [float(_field(b, "low")) for b in bars]
    closes = [float(_field(b, "close")) for b in bars]
    vols = [_extract_adj_vol(b) for b in bars]
    dates = [str(_field(b, "date")) for b in bars]

    sma5 = sma(closes, 5)
    sma20 = sma(closes, 20)
    sma50 = sma(closes, 50)
    sma150 = sma(closes, 150)
    sma200 = sma(closes, 200)
    ema10 = ema(closes, 10)
    ema20 = ema(closes, 20)
    ema50 = ema(closes, 50)
    rsi2 = wilder_rsi(closes, 2)
    rsi6 = wilder_rsi(closes, 6)
    rsi9 = wilder_rsi(closes, 9)
    rsi14 = wilder_rsi(closes, 14)
    dif, dea, hist = macd(closes, 12, 26, 9)
    bb_u20, bb_m20, bb_l20 = bollinger_bands(closes, 20, 2.0)
    bb_l22 = [
        (m - 1.1 * (m - l)) if (m is not None and l is not None) else None
        for m, l in zip(bb_m20, bb_l20)
    ]
    bbw20 = [
        ((u - l) / m) if (u is not None and m is not None and l is not None and m > 0.0) else None
        for u, m, l in zip(bb_u20, bb_m20, bb_l20)
    ]
    atr14 = wilder_atr(highs, lows, closes, 14)
    vol_ma20 = rolling_mean(vols, 20)
    obv_s = obv(closes, vols)
    don20_h = donchian_high(highs, 20)
    don55_h = donchian_high(highs, 55)
    hi252 = donchian_high(highs, 252)
    obv60_h = donchian_high(obv_s, 60)
    wk_c, wk_ema10, wk_prev_ema10, wk_rsi14 = weekly_indicators_aligned_causal(bars, 10, 14)

    piv_lows_by_confirm: dict[int, list[int]] = {}
    for conf_idx, p_idx in causal_pivots_low(lows, left=3, right=2):
        piv_lows_by_confirm.setdefault(conf_idx, []).append(p_idx)
    piv_highs_by_confirm: dict[int, list[int]] = {}
    for conf_idx, p_idx in causal_pivots_high(highs, left=3, right=2):
        piv_highs_by_confirm.setdefault(conf_idx, []).append(p_idx)

    return {
        "dates": dates,
        "opens": opens,
        "highs": highs,
        "lows": lows,
        "closes": closes,
        "vols": vols,
        "sma5": sma5,
        "sma20": sma20,
        "sma50": sma50,
        "sma150": sma150,
        "sma200": sma200,
        "ema10": ema10,
        "ema20": ema20,
        "ema50": ema50,
        "rsi2": rsi2,
        "rsi6": rsi6,
        "rsi9": rsi9,
        "rsi14": rsi14,
        "macd_dif": dif,
        "macd_dea": dea,
        "macd_hist": hist,
        "bb_u20": bb_u20,
        "bb_m20": bb_m20,
        "bb_l20": bb_l20,
        "bb_l22": bb_l22,
        "bbw20": bbw20,
        "atr14": atr14,
        "vol_ma20": vol_ma20,
        "obv": obv_s,
        "don20_h": don20_h,
        "don55_h": don55_h,
        "hi252": hi252,
        "obv60_h": obv60_h,
        "wk_c": wk_c,
        "wk_ema10": wk_ema10,
        "wk_prev_ema10": wk_prev_ema10,
        "wk_rsi14": wk_rsi14,
        "piv_lows_by_confirm": piv_lows_by_confirm,
        "piv_highs_by_confirm": piv_highs_by_confirm,
    }


def _unpack_ctx(stock_ctx: Any) -> tuple[str, list[Any], dict[str, Any]]:
    if isinstance(stock_ctx, Mapping):
        bars = list(stock_ctx["bars"])
        code = str(stock_ctx.get("code", "00000"))
        ind = stock_ctx.get("ind")
        if not isinstance(ind, dict):
            ind = build_stock_indicators(bars)
        return code, bars, ind
    bars = list(stock_ctx)
    return "00000", bars, build_stock_indicators(bars)


def _hsi_return_map(market_ctx: Any) -> dict[str, float]:
    if not isinstance(market_ctx, Mapping):
        return {}
    m = market_ctx.get("hsi_ret60")
    return m if isinstance(m, dict) else {}


def _hsi_close_map(market_ctx: Any) -> dict[str, float]:
    if not isinstance(market_ctx, Mapping):
        return {}
    m = market_ctx.get("hsi_close_map")
    return m if isinstance(m, dict) else {}


def _is_bbw_squeeze(bbw: Sequence[float | None], idx: int, lookback: int = 120) -> bool:
    cur = bbw[idx]
    if cur is None:
        return False
    start = max(0, idx - lookback)
    hist_vals = [v for v in bbw[start:idx] if v is not None]
    if len(hist_vals) < 20:
        return False
    hist_sorted = sorted(hist_vals)
    p20_idx = max(0, int(0.20 * len(hist_sorted)) - 1)
    # Check if recent 3 bars (prior to or on breakout bar) were compressed
    recent = [bbw[k] for k in range(max(0, idx - 3), idx) if bbw[k] is not None]
    if recent and min(recent) <= hist_sorted[p20_idx]:
        return True
    return cur <= hist_sorted[p20_idx]


def _make_event(code: str, ind: dict[str, Any], idx: int, reason: str, score: float = 1.0) -> SignalEvent:
    return SignalEvent(
        bar_idx=idx,
        date=ind["dates"][idx],
        code=code,
        reason=reason,
        score=score,
        atr=ind["atr14"][idx],
    )


# ---------------------------------------------------------------------------
# F1: Trend Following & Moving Average Alignment
# ---------------------------------------------------------------------------

def _gen_f1a_ema_pullback(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    closes, lows, vols = ind["closes"], ind["lows"], ind["vols"]
    e10, e20, e50, s200 = ind["ema10"], ind["ema20"], ind["ema50"], ind["sma200"]
    out: list[SignalEvent] = []
    for i in range(201, len(closes)):
        if vols[i] <= 0 or e10[i] is None or e20[i] is None or e50[i] is None or s200[i] is None:
            continue
        if e10[i - 1] is None or e20[i - 1] is None:
            continue
        aligned = e20[i] > e50[i] > s200[i]
        pulled_back = min(lows[i], lows[i - 1]) <= e20[i] * 1.015
        bounced = closes[i] > e10[i] and closes[i - 1] <= e10[i - 1]
        if aligned and pulled_back and bounced:
            out.append(_make_event(code, ind, i, "EMA20回踩反彈"))
    return out


def _gen_f1b_minervini_s2(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    closes, vols = ind["closes"], ind["vols"]
    s50, s150, s200, hi252, vma20 = ind["sma50"], ind["sma150"], ind["sma200"], ind["hi252"], ind["vol_ma20"]
    hsi_r60 = _hsi_return_map(market_ctx)
    dates = ind["dates"]
    out: list[SignalEvent] = []
    for i in range(220, len(closes)):
        if vols[i] <= 0 or s50[i] is None or s150[i] is None or s200[i] is None or s200[i - 20] is None:
            continue
        if hi252[i] is None or vma20[i] is None or vma20[i] <= 0:
            continue
        stage2 = closes[i] > s50[i] > s150[i] > s200[i] and s200[i] > s200[i - 20]
        near_high = closes[i] >= 0.75 * hi252[i]
        prev_r60 = closes[i] / closes[i - 60] - 1.0
        bench_r60 = hsi_r60.get(dates[i], 0.0)
        rs_ok = prev_r60 > bench_r60 + 0.05
        trigger = closes[i] > max(closes[i - 20 : i]) and vols[i] >= 1.2 * vma20[i]
        if stage2 and near_high and rs_ok and trigger:
            out.append(_make_event(code, ind, i, "Minervini第二階段突破", score=prev_r60 - bench_r60))
    return out


def _gen_f1c_ema10_sma50(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    closes, vols = ind["closes"], ind["vols"]
    e10, s50 = ind["ema10"], ind["sma50"]
    out: list[SignalEvent] = []
    for i in range(52, len(closes)):
        if vols[i] <= 0 or e10[i] is None or s50[i] is None or e10[i - 1] is None or s50[i - 1] is None:
            continue
        if e10[i] > s50[i] and e10[i - 1] <= s50[i - 1]:
            out.append(_make_event(code, ind, i, "EMA10上穿SMA50"))
    return out


# ---------------------------------------------------------------------------
# F2: Volatility Contraction & Breakout (VCP / Squeeze / Donchian)
# ---------------------------------------------------------------------------

def _gen_f2a_bb_squeeze_bo(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    closes, vols = ind["closes"], ind["vols"]
    bbw, don20_h, vma20 = ind["bbw20"], ind["don20_h"], ind["vol_ma20"]
    out: list[SignalEvent] = []
    for i in range(60, len(closes)):
        if vols[i] <= 0 or don20_h[i - 1] is None or vma20[i - 1] is None or vma20[i - 1] <= 0:
            continue
        if _is_bbw_squeeze(bbw, i, lookback=120) and closes[i] > don20_h[i - 1] and vols[i] >= 1.5 * vma20[i - 1]:
            out.append(_make_event(code, ind, i, "布林擠壓放量突破20日高"))
    return out


def _gen_f2b_donchian_55(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    closes, vols = ind["closes"], ind["vols"]
    don55_h = ind["don55_h"]
    out: list[SignalEvent] = []
    for i in range(56, len(closes)):
        if vols[i] <= 0 or don55_h[i - 1] is None:
            continue
        if closes[i] > don55_h[i - 1] and closes[i - 1] <= (don55_h[i - 2] if don55_h[i - 2] is not None else float("inf")):
            out.append(_make_event(code, ind, i, "海龜55日突破"))
    return out


# ---------------------------------------------------------------------------
# F3: Mean-Reversion & Oversold Rebound
# ---------------------------------------------------------------------------

def _gen_f3a_connors_rsi2(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    closes, vols = ind["closes"], ind["vols"]
    s200, r2, r6 = ind["sma200"], ind["rsi2"], ind["rsi6"]
    out: list[SignalEvent] = []
    for i in range(200, len(closes)):
        if vols[i] <= 0 or s200[i] is None or r2[i] is None or r6[i] is None:
            continue
        if closes[i] > s200[i] and (r2[i] < 10.0 or r6[i] < 20.0):
            out.append(_make_event(code, ind, i, "Connors短期超賣", score=100.0 - r2[i]))
    return out


def _exit_f3a_connors(k: int, ind: Mapping[str, Any]) -> bool:
    c = ind["closes"][k]
    s5 = ind["sma5"][k]
    r2 = ind["rsi2"][k]
    return (s5 is not None and c > s5) or (r2 is not None and r2 > 70.0)


def _gen_f3b_deep_oversold_bb(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    opens, closes, vols = ind["opens"], ind["closes"], ind["vols"]
    bb_l22, r14 = ind["bb_l22"], ind["rsi14"]
    out: list[SignalEvent] = []
    for i in range(25, len(closes)):
        if vols[i] <= 0 or bb_l22[i] is None or r14[i] is None:
            continue
        if closes[i] < bb_l22[i] and r14[i] < 30.0 and closes[i] > opens[i]:
            out.append(_make_event(code, ind, i, "深度超賣破布林收陽", score=30.0 - r14[i]))
    return out


def _exit_f3b_bb_mid(k: int, ind: Mapping[str, Any]) -> bool:
    m20 = ind["bb_m20"][k]
    return m20 is not None and ind["closes"][k] >= m20


# ---------------------------------------------------------------------------
# F4: Momentum Divergence & Early Reversal (Strictly Causal L3/R2)
# ---------------------------------------------------------------------------

def _gen_f4a_rsi_div_v2(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    lows, closes, vols = ind["lows"], ind["closes"], ind["vols"]
    r14, r9 = ind["rsi14"], ind["rsi9"]
    piv_map = ind["piv_lows_by_confirm"]
    confirmed_pivots: list[int] = []
    out: list[SignalEvent] = []

    for i in range(20, len(closes)):
        new_p = piv_map.get(i)
        if not new_p:
            continue
        for p2 in new_p:
            if len(confirmed_pivots) >= 1 and vols[i] > 0:
                p1 = confirmed_pivots[-1]
                gap = p2 - p1
                if 5 <= gap <= 60:
                    r14_1, r14_2 = r14[p1], r14[p2]
                    r9_1, r9_2 = r9[p1], r9[p2]
                    div14 = (
                        r14_1 is not None and r14_2 is not None
                        and lows[p2] < lows[p1] and r14_2 > r14_1 + 2.0 and r14_1 < 45.0
                    )
                    div9 = (
                        r9_1 is not None and r9_2 is not None
                        and lows[p2] < lows[p1] and r9_2 > r9_1 + 3.0 and r9_1 < 40.0
                    )
                    if div14 or div9:
                        is_triple = False
                        if len(confirmed_pivots) >= 2:
                            p0 = confirmed_pivots[-2]
                            if (p1 - p0) <= 60 and lows[p1] < lows[p0] and r14[p0] is not None and r14_1 is not None and r14_1 > r14[p0]:
                                is_triple = True
                        tag = "RSI三底背馳v2(L3R2確認)" if is_triple else "RSI雙底背馳v2(L3R2確認)"
                        out.append(_make_event(code, ind, i, tag, score=2.0 if is_triple else 1.0))
            confirmed_pivots.append(p2)
    return out


def _gen_f4b_macd_div(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    lows, closes, vols = ind["lows"], ind["closes"], ind["vols"]
    hist = ind["macd_hist"]
    piv_map = ind["piv_lows_by_confirm"]
    confirmed: list[int] = []
    out: list[SignalEvent] = []
    for i in range(35, len(closes)):
        new_p = piv_map.get(i)
        if not new_p:
            continue
        for p2 in new_p:
            if len(confirmed) >= 1 and vols[i] > 0:
                p1 = confirmed[-1]
                if 5 <= (p2 - p1) <= 65:
                    h1, h2 = hist[p1], hist[p2]
                    h_cur, h_prev = hist[i], hist[i - 1]
                    if (
                        h1 is not None and h2 is not None and h_cur is not None and h_prev is not None
                        and lows[p2] < lows[p1] and h1 < 0.0 and h2 > h1 and h_cur > h_prev
                    ):
                        out.append(_make_event(code, ind, i, "MACD柱底背馳(L3R2確認)"))
            confirmed.append(p2)
    return out


# ---------------------------------------------------------------------------
# F5: Volume-Price & Liquidity Confirmation
# ---------------------------------------------------------------------------

def _gen_f5a_pocket_pivot(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    highs, lows, closes, vols = ind["highs"], ind["lows"], ind["closes"], ind["vols"]
    e10, e20, s50 = ind["ema10"], ind["ema20"], ind["sma50"]
    out: list[SignalEvent] = []
    for i in range(51, len(closes)):
        if vols[i] <= 0 or e10[i] is None or e20[i] is None or s50[i] is None:
            continue
        if closes[i] <= closes[i - 1] or closes[i] <= s50[i]:
            continue
        rng = highs[i] - lows[i]
        if rng <= 0 or (closes[i] - lows[i]) / rng < 0.65:
            continue
        near_ma = abs(closes[i] - e10[i]) / e10[i] <= 0.04 or abs(lows[i] - e20[i]) / e20[i] <= 0.03
        if not near_ma:
            continue
        down_vols = [vols[j] for j in range(i - 10, i) if closes[j] < closes[j - 1]]
        if down_vols and vols[i] > max(down_vols):
            out.append(_make_event(code, ind, i, "口袋支點放量"))
    return out


def _gen_f5b_obv_60d_lead(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    closes, vols = ind["closes"], ind["vols"]
    obv_s, obv60_h, vma20, s50 = ind["obv"], ind["obv60_h"], ind["vol_ma20"], ind["sma50"]
    out: list[SignalEvent] = []
    for i in range(62, len(closes)):
        if vols[i] <= 0 or obv60_h[i - 1] is None or vma20[i - 1] is None or vma20[i - 1] <= 0 or s50[i] is None:
            continue
        if obv_s[i] > obv60_h[i - 1] and closes[i] > max(closes[i - 10 : i]) and closes[i] > s50[i] and vols[i] >= 1.5 * vma20[i - 1]:
            out.append(_make_event(code, ind, i, "OBV創60日新高突破"))
    return out


# ---------------------------------------------------------------------------
# F6: Multi-Timeframe Confluence (Strictly Completed Prior-Week Only)
# ---------------------------------------------------------------------------

def _gen_f6a_mtf_wk_ema10_d_pb(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    closes, lows, vols = ind["closes"], ind["lows"], ind["vols"]
    e20, r14 = ind["ema20"], ind["rsi14"]
    wk_c, wk_e10, wk_pe10 = ind["wk_c"], ind["wk_ema10"], ind["wk_prev_ema10"]
    dif, dea = ind["macd_dif"], ind["macd_dea"]
    out: list[SignalEvent] = []
    for i in range(60, len(closes)):
        if vols[i] <= 0 or wk_c[i] is None or wk_e10[i] is None or wk_pe10[i] is None:
            continue
        if e20[i] is None or r14[i] is None:
            continue
        wk_up = wk_c[i] > wk_e10[i] and wk_e10[i] > wk_pe10[i]
        d_pb = lows[i] <= e20[i] * 1.01 and closes[i] > e20[i] and 40.0 <= r14[i] <= 58.0
        macd_cross = (
            dif[i] is not None and dea[i] is not None and dif[i - 1] is not None and dea[i - 1] is not None
            and dif[i] > dea[i] and dif[i - 1] <= dea[i - 1]
        )
        if wk_up and (d_pb or macd_cross):
            out.append(_make_event(code, ind, i, "週線EMA10向上+日線回踩/MACD金叉"))
    return out


def _gen_f6b_mtf_wk_rsi50_sqz(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    closes, vols = ind["closes"], ind["vols"]
    wk_r14, bbw, don20_h, vma20 = ind["wk_rsi14"], ind["bbw20"], ind["don20_h"], ind["vol_ma20"]
    out: list[SignalEvent] = []
    for i in range(80, len(closes)):
        if vols[i] <= 0 or wk_r14[i] is None or don20_h[i - 1] is None or vma20[i - 1] is None or vma20[i - 1] <= 0:
            continue
        if wk_r14[i] > 50.0 and _is_bbw_squeeze(bbw, i, lookback=120) and closes[i] > don20_h[i - 1] and vols[i] >= 1.3 * vma20[i - 1]:
            out.append(_make_event(code, ind, i, "週線RSI>50+日線布林擠壓突破"))
    return out


# ---------------------------------------------------------------------------
# F7: Cross-Sectional & Time-Series Relative Strength vs HSI
# ---------------------------------------------------------------------------

def _gen_f7a_xs_rs_mom(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    closes, vols, dates = ind["closes"], ind["vols"], ind["dates"]
    xs_top = market_ctx.get("xs_top_decile_by_date") if isinstance(market_ctx, Mapping) else None
    out: list[SignalEvent] = []
    if isinstance(xs_top, dict):
        for i in range(125, len(closes)):
            if vols[i] <= 0:
                continue
            dt = dates[i]
            top_set = xs_top.get(dt)
            if top_set and code in top_set:
                prev_dt = dates[i - 1]
                prev_top = xs_top.get(prev_dt) or ()
                if dt[:7] != prev_dt[:7] or code not in prev_top:
                    out.append(_make_event(code, ind, i, "跨截面RS動能前10%輪動"))
        return out

    # Single-stock fallback when market_ctx lacks cross-sectional map (e.g. isolated probes)
    hsi_r60 = _hsi_return_map(market_ctx)
    for i in range(125, len(closes)):
        if vols[i] <= 0:
            continue
        r60_skip5 = closes[i - 5] / closes[i - 65] - 1.0
        bench = hsi_r60.get(dates[i], 0.0)
        if r60_skip5 > bench + 0.08:
            prev_ok = (i - 1 >= 125) and (
                closes[i - 6] / closes[i - 66] - 1.0 > hsi_r60.get(dates[i - 1], 0.0) + 0.08
            )
            if dates[i][:7] != dates[i - 1][:7] or not prev_ok:
                out.append(_make_event(code, ind, i, "RS動能領先恒指(跳過近5日)", score=r60_skip5 - bench))
    return out


def _gen_f7b_rs_new_high(stock_ctx: Any, market_ctx: Any = None) -> list[SignalEvent]:
    code, _, ind = _unpack_ctx(stock_ctx)
    closes, vols, dates, hi252 = ind["closes"], ind["vols"], ind["dates"], ind["hi252"]
    hsi_close = _hsi_close_map(market_ctx)
    out: list[SignalEvent] = []
    rs_series: list[float | None] = [None] * len(closes)
    for i, dt in enumerate(dates):
        hc = hsi_close.get(dt)
        if hc is not None and hc > 0.0:
            rs_series[i] = closes[i] / hc
    for i in range(65, len(closes)):
        if vols[i] <= 0 or hi252[i] is None:
            continue
        if closes[i] < 0.90 * hi252[i]:
            continue
        cur_rs = rs_series[i]
        if cur_rs is not None:
            prev_vals = [v for v in rs_series[i - 60 : i] if v is not None]
            if len(prev_vals) >= 40 and cur_rs > max(prev_vals):
                out.append(_make_event(code, ind, i, "相對恒指RS創60日新高"))
        else:
            # Isolated fallback if no benchmark dates align
            if closes[i] > max(closes[i - 60 : i]):
                out.append(_make_event(code, ind, i, "相對強勢60日新高"))
    return out


# ---------------------------------------------------------------------------
# Pre-Registered Canonical Strategy Registry (Exact N_trials = len(STRATEGY_REGISTRY))
# ---------------------------------------------------------------------------

STRATEGY_REGISTRY: list[StrategySpec] = [
    StrategySpec("F1a_EMA_PULLBACK", "F1", "EMA20回踩反彈（無體制）", "medium_15_60d", False, 40, 2.5, 2.5, _gen_f1a_ema_pullback),
    StrategySpec("F1a_EMA_PULLBACK_RG", "F1", "EMA20回踩反彈（熊市防守）", "medium_15_60d", True, 40, 2.5, 2.5, _gen_f1a_ema_pullback),
    StrategySpec("F1b_MINERVINI_S2", "F1", "Minervini第二階段（無體制）", "medium_15_60d", False, 55, 2.5, 3.0, _gen_f1b_minervini_s2),
    StrategySpec("F1b_MINERVINI_S2_RG", "F1", "Minervini第二階段（熊市防守）", "medium_15_60d", True, 55, 2.5, 3.0, _gen_f1b_minervini_s2),
    StrategySpec("F1c_EMA10_SMA50", "F1", "EMA10/SMA50金叉（無體制）", "medium_15_60d", False, 45, 2.5, 2.5, _gen_f1c_ema10_sma50),
    StrategySpec("F2a_BB_SQUEEZE_BO", "F2", "布林擠壓放量突破（無體制）", "short_3_15d", False, 15, 2.0, 2.2, _gen_f2a_bb_squeeze_bo),
    StrategySpec("F2a_BB_SQUEEZE_BO_RG", "F2", "布林擠壓放量突破（熊市防守）", "short_3_15d", True, 15, 2.0, 2.2, _gen_f2a_bb_squeeze_bo),
    StrategySpec("F2b_DONCHIAN_55", "F2", "Donchian 55日突破（無體制）", "medium_15_60d", False, 55, 2.5, None, _gen_f2b_donchian_55, trailing_atr_mult=2.5),
    StrategySpec("F2b_DONCHIAN_55_RG", "F2", "Donchian 55日突破（熊市防守）", "medium_15_60d", True, 55, 2.5, None, _gen_f2b_donchian_55, trailing_atr_mult=2.5),
    StrategySpec("F3a_CONNORS_RSI2", "F3", "Connors RSI(2)超賣反彈（無體制）", "short_3_15d", False, 10, 3.0, None, _gen_f3a_connors_rsi2, exit_check=_exit_f3a_connors),
    StrategySpec("F3a_CONNORS_RSI2_RG", "F3", "Connors RSI(2)超賣反彈（熊市防守）", "short_3_15d", True, 10, 3.0, None, _gen_f3a_connors_rsi2, exit_check=_exit_f3a_connors),
    StrategySpec("F3b_DEEP_OVERSOLD_BB", "F3", "布林2.2深度超賣反彈（無體制）", "short_3_15d", False, 15, 2.5, None, _gen_f3b_deep_oversold_bb, exit_check=_exit_f3b_bb_mid),
    StrategySpec("F3b_DEEP_OVERSOLD_BB_RG", "F3", "布林2.2深度超賣反彈（熊市防守）", "short_3_15d", True, 15, 2.5, None, _gen_f3b_deep_oversold_bb, exit_check=_exit_f3b_bb_mid),
    StrategySpec("F4a_RSI_DIV_V2", "F4", "RSI雙/三底背馳v2（無體制）", "short_3_15d", False, 15, 2.5, 2.0, _gen_f4a_rsi_div_v2),
    StrategySpec("F4a_RSI_DIV_V2_RG", "F4", "RSI雙/三底背馳v2（熊市防守）", "short_3_15d", True, 15, 2.5, 2.0, _gen_f4a_rsi_div_v2),
    StrategySpec("F4b_MACD_DIV", "F4", "MACD柱底背馳（無體制）", "short_3_15d", False, 15, 2.5, 2.0, _gen_f4b_macd_div),
    StrategySpec("F5a_POCKET_PIVOT", "F5", "口袋支點放量（無體制）", "short_3_15d", False, 15, 2.0, 2.2, _gen_f5a_pocket_pivot),
    StrategySpec("F5b_OBV_60D_LEAD", "F5", "OBV 60日領先突破（無體制）", "medium_15_60d", False, 30, 2.5, 2.5, _gen_f5b_obv_60d_lead),
    StrategySpec("F5b_OBV_60D_LEAD_RG", "F5", "OBV 60日領先突破（熊市防守）", "medium_15_60d", True, 30, 2.5, 2.5, _gen_f5b_obv_60d_lead),
    StrategySpec("F6a_MTF_WK_EMA10_D_PB", "F6", "週線EMA10+日線回踩/金叉（無體制）", "medium_15_60d", False, 40, 2.5, 2.5, _gen_f6a_mtf_wk_ema10_d_pb),
    StrategySpec("F6b_MTF_WK_RSI50_SQZ", "F6", "週線RSI>50+布林擠壓（熊市防守）", "medium_15_60d", True, 40, 2.5, 2.5, _gen_f6b_mtf_wk_rsi50_sqz),
    StrategySpec("F7a_XS_RS_MOM_RAW", "F7", "跨截面RS動能前10%（無體制）", "medium_15_60d", False, 25, 3.0, None, _gen_f7a_xs_rs_mom),
    StrategySpec("F7a_XS_RS_MOM", "F7", "跨截面RS動能前10%（熊市防守）", "medium_15_60d", True, 25, 3.0, None, _gen_f7a_xs_rs_mom),
    StrategySpec("F7b_RS_NEW_HIGH", "F7", "相對恒指RS創60日新高（熊市防守）", "medium_15_60d", True, 45, 2.5, 2.5, _gen_f7b_rs_new_high),
]


def evaluate_bearish_risk_signals(
    dataset: Mapping[str, Any],
    min_avg_turnover_20d_hkd: float = 10_000_000.0,
    min_price_hkd: float | None = None,
    oos_start: str = "2024-04-01",
    oos_end: str = "2026-12-31",
    precomputed_ind: Mapping[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Empirical hit-rate audit for bearish RSI top divergence & bear-regime warning alerts."""
    stocks = dataset.get("stocks") or {}
    benchmarks = dataset.get("benchmarks") or {}
    hsi_bars = benchmarks.get("hkHSI") or []
    hsi_regime_map = {}
    if hsi_bars:
        regimes = classify_hsi_regime(hsi_bars)
        for b, r in zip(hsi_bars, regimes):
            hsi_regime_map[str(_field(b, "date"))] = r

    top_div_fwd10: list[float] = []
    top_div_fwd20: list[float] = []
    bear_fwd20: list[float] = []
    bull_fwd20: list[float] = []

    for code, bars in stocks.items():
        if len(bars) < 60:
            continue
        amounts = [float(_field(b, "amount_hkd")) for b in bars]
        prefix = [0.0]
        for a in amounts:
            prefix.append(prefix[-1] + a)
        ind = precomputed_ind.get(code) if precomputed_ind else None
        if ind is None:
            ind = build_stock_indicators(bars)
        highs, closes, vols, dates = ind["highs"], ind["closes"], ind["vols"], ind["dates"]
        r14 = ind["rsi14"]
        piv_highs = ind["piv_highs_by_confirm"]
        confirmed_h: list[int] = []

        for i in range(25, len(bars) - 21):
            dt = dates[i]
            if not (oos_start <= dt <= oos_end) or vols[i] <= 0:
                if i in piv_highs:
                    confirmed_h.extend(piv_highs[i])
                continue
            adt20 = (prefix[i] - prefix[i - 20]) / 20.0
            if adt20 < min_avg_turnover_20d_hkd:
                if i in piv_highs:
                    confirmed_h.extend(piv_highs[i])
                continue
            raw_c = float(_field(bars[i], "raw_close"))
            if min_price_hkd is not None and raw_c < min_price_hkd:
                if i in piv_highs:
                    confirmed_h.extend(piv_highs[i])
                continue

            entry_px = float(_field(bars[i + 1], "open"))
            exit20 = float(_field(bars[i + 20], "close"))
            exit10 = float(_field(bars[i + 10], "close"))
            if entry_px <= 0:
                continue
            f20 = exit20 / entry_px - 1.0
            reg = hsi_regime_map.get(dt, "sideways")
            if reg == "bear":
                bear_fwd20.append(f20)
            elif reg == "bull":
                bull_fwd20.append(f20)

            new_ph = piv_highs.get(i)
            if new_ph:
                for p2 in new_ph:
                    if confirmed_h:
                        p1 = confirmed_h[-1]
                        if 5 <= (p2 - p1) <= 60 and r14[p1] is not None and r14[p2] is not None:
                            if highs[p2] > highs[p1] and r14[p2] < r14[p1] - 2.0 and r14[p1] > 55.0:
                                top_div_fwd10.append(exit10 / entry_px - 1.0)
                                top_div_fwd20.append(f20)
                    confirmed_h.append(p2)

    def _summ(vals: list[float]) -> dict[str, float]:
        if not vals:
            return {"count": 0.0, "avgReturn": 0.0, "negRate": 0.0}
        return {
            "count": float(len(vals)),
            "avgReturn": round(sum(vals) / len(vals), 6),
            "negRate": round(sum(1 for v in vals if v < 0.0) / len(vals), 6),
        }

    return {
        "rsiTopDivergenceOos": {
            "fwd10d": _summ(top_div_fwd10),
            "fwd20d": _summ(top_div_fwd20),
        },
        "hsiBearRegimeFwd20d": _summ(bear_fwd20),
        "hsiBullRegimeFwd20d": _summ(bull_fwd20),
    }
