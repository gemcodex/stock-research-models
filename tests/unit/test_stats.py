"""Unit tests for DSR, Newey-West HAC, baselines, and promotion gate."""

from __future__ import annotations

import math
from pathlib import Path
import random
import sys

import pytest

_SCRIPTS = str(Path(__file__).resolve().parents[2] / "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from hkex_backtest.stats import deflated_sharpe_ratio, evaluate_promotion_gate, newey_west_tstat


def test_dsr_monotonic_decay_with_n_trials_and_pearson_kurtosis() -> None:
    rng = random.Random(42)
    rets = [rng.gauss(0.003, 0.015) for _ in range(250)]
    d1 = deflated_sharpe_ratio(rets, n_trials=1, var_sr_trials=0.005)
    d20 = deflated_sharpe_ratio(rets, n_trials=20, var_sr_trials=0.005)
    d100 = deflated_sharpe_ratio(rets, n_trials=100, var_sr_trials=0.005)
    assert 0.0 <= d100["dsr"] < d20["dsr"] < d1["dsr"] <= 1.0
    assert 2.0 < d1["kurtosis"] < 4.5


def test_newey_west_lag0_equals_ols_and_penalizes_ar1() -> None:
    rng = random.Random(123)
    ar1: list[float] = []
    v = 0.0
    for _ in range(400):
        v = 0.75 * v + rng.gauss(0.0, 0.01)
        ar1.append(0.004 + v)
    mean_x = sum(ar1) / len(ar1)
    var = sum((x - mean_x) ** 2 for x in ar1) / (len(ar1) - 1)
    ols = mean_x / math.sqrt(var / len(ar1))
    assert newey_west_tstat(ar1, max_lag=0) == pytest.approx(ols, rel=1e-9)
    assert newey_west_tstat(ar1, max_lag=None) < ols


def test_promotion_gate_three_tiers() -> None:
    baselines = {"random_entry_null": {"oos": {"expectancy": 0.001}}}
    good = {
        "byCostBps": {"50": {"expectancy": 0.015}, "75": {"expectancy": 0.0125}, "100": {"expectancy": 0.010}},
        "profitFactor": 1.45, "nTrades": 120, "distinctStocks": 35,
        "maxSingleStockPnlShare": 0.12, "maxSingleYearPnlShare": 0.45,
    }
    assert evaluate_promotion_gate(good, 0.96, 2.8, baselines)["status"] == "verified"

    watch = {**good, "byCostBps": {"50": {"expectancy": 0.005}, "75": {"expectancy": -0.001}, "100": {"expectancy": -0.004}}}
    assert evaluate_promotion_gate(watch, 0.50, 1.0, baselines)["status"] == "watch"

    bad = {**good, "byCostBps": {"50": {"expectancy": -0.002}, "75": {"expectancy": -0.0045}, "100": {"expectancy": -0.007}}}
    assert evaluate_promotion_gate(bad, 0.10, -1.0, baselines)["status"] == "ineffective"
