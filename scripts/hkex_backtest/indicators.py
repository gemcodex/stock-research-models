"""Strictly Causal Technical Indicators, Pivots & Weekly Resampler (Pure Python 3.12 Stdlib).

Every series helper guarantees strict causality: ``output[t]`` depends solely on
``input[0..t]``. Pivots ``L/R`` are emitted strictly at confirmation index ``p + R``
(never retroactively at ``p``), and weekly bars are emitted strictly on each ISO
week's final trading day.
"""

from __future__ import annotations

import datetime
import math
from typing import Any, Mapping, Sequence


def _bar_field(bar: Any, name: str) -> Any:
    if isinstance(bar, Mapping):
        return bar[name]
    return getattr(bar, name)


def sma(values: Sequence[float], period: int) -> list[float | None]:
    """Causal simple moving average."""
    n = len(values)
    out: list[float | None] = [None] * n
    if period <= 0 or n < period:
        return out
    running = 0.0
    for i in range(period):
        running += float(values[i])
    out[period - 1] = running / period
    for i in range(period, n):
        running += float(values[i]) - float(values[i - period])
        out[i] = running / period
    return out


def rolling_mean(values: Sequence[float], period: int) -> list[float | None]:
    """Alias for causal simple moving average."""
    return sma(values, period)


def ema(values: Sequence[float], period: int) -> list[float | None]:
    """Causal exponential moving average seeded with initial SMA(period)."""
    n = len(values)
    out: list[float | None] = [None] * n
    if period <= 0 or n < period:
        return out
    k = 2.0 / (period + 1.0)
    cur = sum(float(v) for v in values[:period]) / period
    out[period - 1] = cur
    for i in range(period, n):
        cur = float(values[i]) * k + cur * (1.0 - k)
        out[i] = cur
    return out


def wilder_rsi(closes: Sequence[float], period: int = 14) -> list[float | None]:
    """Causal Wilder's Relative Strength Index."""
    n = len(closes)
    out: list[float | None] = [None] * n
    if period <= 0 or n <= period:
        return out
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        d = float(closes[i]) - float(closes[i - 1])
        if d > 0.0:
            gains += d
        else:
            losses -= d
    avg_g = gains / period
    avg_l = losses / period
    if avg_l == 0.0:
        out[period] = 100.0 if avg_g > 0.0 else 50.0
    else:
        rs = avg_g / avg_l
        out[period] = 100.0 - 100.0 / (1.0 + rs)
    for i in range(period + 1, n):
        d = float(closes[i]) - float(closes[i - 1])
        g = d if d > 0.0 else 0.0
        l = -d if d < 0.0 else 0.0
        avg_g = (avg_g * (period - 1) + g) / period
        avg_l = (avg_l * (period - 1) + l) / period
        if avg_l == 0.0:
            out[i] = 100.0 if avg_g > 0.0 else 50.0
        else:
            rs = avg_g / avg_l
            out[i] = 100.0 - 100.0 / (1.0 + rs)
    return out


def macd(
    closes: Sequence[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """Causal MACD returning ``(dif, dea, hist)`` where ``hist = dif - dea``."""
    n = len(closes)
    dif: list[float | None] = [None] * n
    dea: list[float | None] = [None] * n
    hist: list[float | None] = [None] * n
    if fast <= 0 or slow <= 0 or signal <= 0 or n < slow:
        return dif, dea, hist

    ema_fast = ema(closes, fast)
    ema_slow = ema(closes, slow)
    valid_dif_vals: list[float] = []
    valid_dif_idx: list[int] = []
    for i in range(n):
        f_val = ema_fast[i]
        s_val = ema_slow[i]
        if f_val is not None and s_val is not None:
            val = f_val - s_val
            dif[i] = val
            valid_dif_vals.append(val)
            valid_dif_idx.append(i)

    dea_compact = ema(valid_dif_vals, signal)
    for pos, idx in enumerate(valid_dif_idx):
        d_val = dea_compact[pos]
        if d_val is not None and dif[idx] is not None:
            dea[idx] = d_val
            hist[idx] = dif[idx] - d_val

    return dif, dea, hist


def bollinger_bands(
    closes: Sequence[float],
    period: int = 20,
    num_std: float = 2.0,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """Causal Bollinger Bands returning ``(upper, mid, lower)`` with population stddev."""
    n = len(closes)
    upper: list[float | None] = [None] * n
    mid: list[float | None] = [None] * n
    lower: list[float | None] = [None] * n
    if period <= 0 or n < period:
        return upper, mid, lower
    for i in range(period - 1, n):
        window = closes[i - period + 1 : i + 1]
        m = sum(float(v) for v in window) / period
        var = sum((float(v) - m) ** 2 for v in window) / period
        sd = math.sqrt(var)
        mid[i] = m
        upper[i] = m + num_std * sd
        lower[i] = m - num_std * sd
    return upper, mid, lower


def bollinger_bandwidth(
    closes: Sequence[float],
    period: int = 20,
    num_std: float = 2.0,
) -> list[float | None]:
    """Causal Bollinger Band width ``(upper - lower) / mid``."""
    upper, mid, lower = bollinger_bands(closes, period=period, num_std=num_std)
    out: list[float | None] = [None] * len(closes)
    for i, (u, m, l) in enumerate(zip(upper, mid, lower)):
        if u is not None and m is not None and l is not None and m > 0.0:
            out[i] = (u - l) / m
    return out


def wilder_atr(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    period: int = 14,
) -> list[float | None]:
    """Causal Wilder's Average True Range."""
    n = len(closes)
    out: list[float | None] = [None] * n
    if period <= 0 or n < period or len(highs) != n or len(lows) != n:
        return out
    trs: list[float] = [float(highs[0]) - float(lows[0])]
    for i in range(1, n):
        h = float(highs[i])
        l = float(lows[i])
        prev_c = float(closes[i - 1])
        trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
    cur = sum(trs[:period]) / period
    out[period - 1] = cur
    for i in range(period, n):
        cur = (cur * (period - 1) + trs[i]) / period
        out[i] = cur
    return out


def obv(closes: Sequence[float], volumes: Sequence[float]) -> list[float]:
    """Causal On-Balance Volume."""
    n = len(closes)
    if n == 0:
        return []
    out = [0.0] * n
    for i in range(1, n):
        c_cur = float(closes[i])
        c_prev = float(closes[i - 1])
        vol = float(volumes[i])
        if c_cur > c_prev:
            out[i] = out[i - 1] + vol
        elif c_cur < c_prev:
            out[i] = out[i - 1] - vol
        else:
            out[i] = out[i - 1]
    return out


def donchian_high(highs: Sequence[float], period: int = 20) -> list[float | None]:
    """Causal rolling maximum of highs over ``[t - period + 1, t]`` in O(n) time."""
    from collections import deque

    n = len(highs)
    out: list[float | None] = [None] * n
    if period <= 0 or n < period:
        return out
    dq: deque[tuple[int, float]] = deque()
    for i in range(n):
        v = float(highs[i])
        while dq and dq[-1][1] <= v:
            dq.pop()
        dq.append((i, v))
        cutoff = i - period
        while dq and dq[0][0] <= cutoff:
            dq.popleft()
        if i >= period - 1:
            out[i] = dq[0][1]
    return out


def donchian_low(lows: Sequence[float], period: int = 20) -> list[float | None]:
    """Causal rolling minimum of lows over ``[t - period + 1, t]`` in O(n) time."""
    from collections import deque

    n = len(lows)
    out: list[float | None] = [None] * n
    if period <= 0 or n < period:
        return out
    dq: deque[tuple[int, float]] = deque()
    for i in range(n):
        v = float(lows[i])
        while dq and dq[-1][1] >= v:
            dq.pop()
        dq.append((i, v))
        cutoff = i - period
        while dq and dq[0][0] <= cutoff:
            dq.popleft()
        if i >= period - 1:
            out[i] = dq[0][1]
    return out


def causal_pivots_low(
    values: Sequence[float],
    left: int = 3,
    right: int = 2,
) -> list[tuple[int, int]]:
    """Return ``(confirm_idx, pivot_idx)`` pairs strictly confirmed at ``pivot_idx + right``."""
    n = len(values)
    pivots: list[tuple[int, int]] = []
    if left < 0 or right < 0 or n < left + right + 1:
        return pivots
    for p in range(left, n - right):
        v = float(values[p])
        if not math.isfinite(v):
            continue
        is_pivot = True
        strictly_less = False
        for j in range(p - left, p + right + 1):
            if j == p:
                continue
            w = float(values[j])
            if v > w:
                is_pivot = False
                break
            if v < w:
                strictly_less = True
        if is_pivot and strictly_less:
            pivots.append((p + right, p))
    return pivots


def causal_pivots_high(
    values: Sequence[float],
    left: int = 3,
    right: int = 2,
) -> list[tuple[int, int]]:
    """Return ``(confirm_idx, pivot_idx)`` pairs strictly confirmed at ``pivot_idx + right``."""
    n = len(values)
    pivots: list[tuple[int, int]] = []
    if left < 0 or right < 0 or n < left + right + 1:
        return pivots
    for p in range(left, n - right):
        v = float(values[p])
        if not math.isfinite(v):
            continue
        is_pivot = True
        strictly_greater = False
        for j in range(p - left, p + right + 1):
            if j == p:
                continue
            w = float(values[j])
            if v < w:
                is_pivot = False
                break
            if v > w:
                strictly_greater = True
        if is_pivot and strictly_greater:
            pivots.append((p + right, p))
    return pivots


_ISO_WEEK_CACHE: dict[str, tuple[int, int]] = {}


def _iso_week_key(b_date: str) -> tuple[int, int]:
    wk = _ISO_WEEK_CACHE.get(b_date)
    if wk is not None:
        return wk
    iso = datetime.date.fromisoformat(b_date).isocalendar()
    wk = (iso[0], iso[1])
    if len(_ISO_WEEK_CACHE) < 10000:
        _ISO_WEEK_CACHE[b_date] = wk
    return wk


def resample_weekly_causal(bars: Sequence[Any]) -> list[dict[str, Any]]:
    """Group daily bars by ISO ``(year, week)`` emitting on each week-ending trading day.

    Strict causality: week ``k``'s bar carries the date of that week's final trading
    day present in ``bars``. A daily strategy at bar ``t`` MUST only read weekly bars
    whose ``date <= bars[t].date`` (or strictly completed prior weeks when ``t`` is
    intra-week).
    """
    if not bars:
        return []
    weeks: list[dict[str, Any]] = []
    cur_key: tuple[int, int] | None = None
    cur: dict[str, Any] | None = None
    for b in bars:
        b_date = str(_bar_field(b, "date"))
        wk_key = _iso_week_key(b_date)
        o = float(_bar_field(b, "open"))
        h = float(_bar_field(b, "high"))
        l = float(_bar_field(b, "low"))
        c = float(_bar_field(b, "close"))
        v = float(_bar_field(b, "volume"))
        if wk_key != cur_key:
            if cur is not None:
                weeks.append(cur)
            cur_key = wk_key
            cur = {
                "date": b_date,
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": v,
            }
        else:
            assert cur is not None
            cur["date"] = b_date
            cur["high"] = max(cur["high"], h)
            cur["low"] = min(cur["low"], l)
            cur["close"] = c
            cur["volume"] += v
    if cur is not None:
        weeks.append(cur)
    return weeks


def weekly_indicators_aligned_causal(
    bars: Sequence[Any],
    ema_period: int = 10,
    rsi_period: int = 14,
) -> tuple[list[float | None], list[float | None], list[float | None], list[float | None]]:
    """Map strictly completed prior-week ``(close, ema, prev_ema, rsi)`` onto daily bars.

    At daily bar ``t`` belonging to ISO week ``W``, ONLY weekly bars from ISO weeks
    strictly before ``W`` (completed prior week close) are visible — guaranteeing zero
    intra-week look-ahead and invariance to future bars in the current week.
    """
    n = len(bars)
    out_close: list[float | None] = [None] * n
    out_ema: list[float | None] = [None] * n
    out_prev_ema: list[float | None] = [None] * n
    out_rsi: list[float | None] = [None] * n
    if n == 0:
        return out_close, out_ema, out_prev_ema, out_rsi

    wk_bars = resample_weekly_causal(bars)
    wk_closes = [w["close"] for w in wk_bars]
    wk_ema = ema(wk_closes, ema_period)
    wk_rsi = wilder_rsi(wk_closes, rsi_period)
    wk_keys = [_iso_week_key(w["date"]) for w in wk_bars]

    last_completed = -1
    for i, b in enumerate(bars):
        cur_wk = _iso_week_key(str(_bar_field(b, "date")))
        while last_completed + 1 < len(wk_keys) and wk_keys[last_completed + 1] < cur_wk:
            last_completed += 1
        if last_completed >= 0:
            out_close[i] = wk_closes[last_completed]
            out_ema[i] = wk_ema[last_completed]
            out_prev_ema[i] = wk_ema[last_completed - 1] if last_completed >= 1 else None
            out_rsi[i] = wk_rsi[last_completed]
    return out_close, out_ema, out_prev_ema, out_rsi
