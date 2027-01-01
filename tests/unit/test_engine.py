"""Unit tests for zero-look-ahead simulation engine and 2A/3A rules."""

from __future__ import annotations

import datetime
from pathlib import Path
import sys

import pytest

_SCRIPTS = str(Path(__file__).resolve().parents[2] / "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from hkex_backtest.corporate_actions import AdjustedBar
from hkex_backtest.engine import BacktestConfig, classify_price_tier, simulate_strategy
from hkex_backtest.strategies import SignalEvent, StrategySpec


def _make_bars(closes: list[float], *, vol: float = 20_000_000.0, amt: float = 20_000_000.0) -> list[AdjustedBar]:
    dt = datetime.date(2024, 4, 1)
    out: list[AdjustedBar] = []
    for c in closes:
        while dt.weekday() >= 5:
            dt += datetime.timedelta(days=1)
        out.append(
            AdjustedBar(
                date=dt.isoformat(),
                open=c,
                high=c * 1.02,
                low=c * 0.98,
                close=c,
                raw_open=c,
                raw_high=c * 1.02,
                raw_low=c * 0.98,
                raw_close=c,
                volume=vol,
                adj_volume=vol,
                amount_hkd=amt,
                cum_factor=1.0,
                has_corp_action=False,
                action_note="",
            )
        )
        dt += datetime.timedelta(days=1)
    return out


def test_default_config_cancels_1hkd_price_floor_and_sub1_trades() -> None:
    cfg = BacktestConfig()
    assert cfg.min_price_hkd is None
    assert cfg.min_avg_turnover_20d_hkd == 10_000_000.0
    assert classify_price_tier(0.18) == "lt_1_hkd"
    assert classify_price_tier(1.00) == "1_to_5_hkd"
    assert classify_price_tier(5.00) == "5_to_20_hkd"
    assert classify_price_tier(20.00) == "gte_20_hkd"

    bars = _make_bars([0.40] * 40, vol=40_000_000.0, amt=16_000_000.0)
    ds = {"stocks": {"03800": bars}, "universe": {"03800": {"mcapYi": 120.0}}, "benchmarks": {"hkHSI": []}}
    spec = StrategySpec(
        "TEST_SUB1", "F1", "測試", "short_3_15d", False, 5, None, None,
        lambda ctx, mctx: [SignalEvent(25, ctx["bars"][25].date, "03800")],
    )
    res = simulate_strategy(spec, ds, cfg)
    assert len(res.trades) == 1
    assert res.trades[0].price_tier == "lt_1_hkd"
    assert res.trades[0].raw_entry_price == pytest.approx(0.40)


def test_gap_through_stop_tie_break_suspension_and_cost_stress() -> None:
    bars = _make_bars([10.0] * 40)
    # Signal at 22, entry at 23 open=10.0, gap-down at 24 open=8.5 with stop=9.5
    bars[24] = AdjustedBar(
        bars[24].date, 8.5, 11.0, 8.4, 10.5, 8.5, 11.0, 8.4, 10.5,
        20_000_000.0, 20_000_000.0, 20_000_000.0, 1.0, False, "",
    )
    ds = {"stocks": {"00700": bars}, "universe": {"00700": {"mcapYi": 3000.0}}, "benchmarks": {"hkHSI": []}}
    spec = StrategySpec(
        "TEST_GAP", "F1", "跳空止損", "short_3_15d", False, 5, None, None,
        lambda ctx, mctx: [SignalEvent(22, ctx["bars"][22].date, "00700", stop_price=9.5, target_price=10.8)],
    )
    res = simulate_strategy(spec, ds, BacktestConfig())
    tr = res.trades[0]
    assert tr.exit_price == pytest.approx(8.5)
    assert tr.exit_reason == "stop_gap"
    assert tr.gross_return == pytest.approx(-0.15)
    assert tr.net_returns["50"] == pytest.approx(-0.155)
    assert tr.net_returns["75"] == pytest.approx(-0.1575)
    assert tr.net_returns["100"] == pytest.approx(-0.16)

    # Next-bar zero volume cancels signal
    bars_susp = _make_bars([10.0] * 40)
    bars_susp[23] = AdjustedBar(**{**bars_susp[23].__dict__, "volume": 0.0})
    ds_susp = {"stocks": {"00700": bars_susp}, "universe": {}, "benchmarks": {"hkHSI": []}}
    assert simulate_strategy(spec, ds_susp, BacktestConfig()).trades == []
