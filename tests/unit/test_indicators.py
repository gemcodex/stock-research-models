"""Unit tests for strictly causal indicators, pivots, and weekly resampling."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

_SCRIPTS = str(Path(__file__).resolve().parents[2] / "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from hkex_backtest.corporate_actions import RawBar
from hkex_backtest.indicators import (
    bollinger_bands,
    bollinger_bandwidth,
    causal_pivots_high,
    causal_pivots_low,
    donchian_high,
    donchian_low,
    ema,
    macd,
    obv,
    resample_weekly_causal,
    rolling_mean,
    sma,
    weekly_indicators_aligned_causal,
    wilder_atr,
    wilder_rsi,
)


def test_sma_ema_rolling_mean_and_causality() -> None:
    xs = [float(i) for i in range(1, 50)]
    s = sma(xs, 10)
    assert s == rolling_mean(xs, 10)
    assert s[8] is None
    assert s[9] == pytest.approx(5.5)
    e = ema(xs, 10)
    assert e[8] is None and e[9] == pytest.approx(5.5)

    xs_mut = list(xs)
    xs_mut[30] = 9999.0
    assert sma(xs_mut, 10)[:30] == s[:30]
    assert ema(xs_mut, 10)[:30] == e[:30]


def test_rsi_macd_bb_atr_obv_donchian_causal() -> None:
    closes = [10.0 + (i % 5) * 0.4 + i * 0.05 for i in range(60)]
    highs = [c + 0.5 for c in closes]
    lows = [c - 0.5 for c in closes]
    vols = [1000.0 + i * 10.0 for i in range(60)]

    r = wilder_rsi(closes, 14)
    assert r[13] is None and r[14] is not None
    assert 0.0 <= r[-1] <= 100.0

    dif, dea, hist = macd(closes)
    assert dif[-1] is not None and dea[-1] is not None and hist[-1] is not None
    assert hist[-1] == pytest.approx(dif[-1] - dea[-1])

    u, m, l = bollinger_bands(closes, 20, 2.0)
    bw = bollinger_bandwidth(closes, 20, 2.0)
    assert u[-1] is not None and m[-1] is not None and l[-1] is not None
    assert u[-1] > m[-1] > l[-1]
    assert bw[-1] == pytest.approx((u[-1] - l[-1]) / m[-1])

    atr = wilder_atr(highs, lows, closes, 14)
    assert atr[12] is None and atr[13] is not None and atr[-1] > 0.0

    ob = obv(closes, vols)
    assert len(ob) == 60 and ob[0] == 0.0

    dh = donchian_high(highs, 20)
    dl = donchian_low(lows, 20)
    assert dh[18] is None and dh[19] == max(highs[:20])
    assert dl[19] == min(lows[:20])

    # Perturbation past index 40 must never alter outputs at 0..40
    closes2 = list(closes)
    closes2[45] = 500.0
    assert wilder_rsi(closes2, 14)[:41] == r[:41]
    assert macd(closes2)[0][:41] == dif[:41]
    assert bollinger_bands(closes2, 20, 2.0)[0][:41] == u[:41]


def test_causal_pivots_and_weekly_resampling() -> None:
    vals = [10, 9, 8, 5, 7, 8, 9, 12, 10, 9, 8]
    piv_l = causal_pivots_low(vals, left=3, right=2)
    assert (5, 3) in piv_l
    piv_h = causal_pivots_high(vals, left=3, right=2)
    assert (9, 7) in piv_h

    # Two ISO weeks: 2025-05-05..09 and 2025-05-12..14
    bars = [
        RawBar("2025-05-05", 10, 11, 12, 9, 100, 1100, 0.1, {}),
        RawBar("2025-05-09", 11, 13, 14, 10, 200, 2600, 0.2, {}),
        RawBar("2025-05-12", 13, 12, 15, 11, 150, 1800, 0.15, {}),
    ]
    wk = resample_weekly_causal(bars)
    assert len(wk) == 2
    assert wk[0]["date"] == "2025-05-09"
    assert wk[0]["open"] == 10.0 and wk[0]["close"] == 13.0
    assert wk[0]["high"] == 14.0 and wk[0]["low"] == 9.0
    assert wk[0]["volume"] == 300.0

    wk_c, _, _, _ = weekly_indicators_aligned_causal(bars, 2, 2)
    # Within week 1 no completed prior week exists; in week 2 only week 1 close (13.0) is visible
    assert wk_c[0] is None and wk_c[1] is None and wk_c[2] == 13.0
