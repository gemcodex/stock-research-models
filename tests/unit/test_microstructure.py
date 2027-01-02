"""Comprehensive unit tests for 2026 HKEX microstructure & M1 cross-module contracts."""

from __future__ import annotations

from dataclasses import fields
from decimal import Decimal
import inspect
import math
from pathlib import Path
import sys

import pytest

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[2] / "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import hkex_backtest
from hkex_backtest import corporate_actions, data_loader, microstructure
from hkex_backtest.microstructure import (
    AFRC_LEVY_RATE,
    CCASS_SSF_RATE,
    FUTU_COMMISSION_RATE,
    FUTU_PLATFORM_FEE_HKD,
    HKEX_MAX_PUBLISHED_PRICE_HKD,
    HKEX_MIN_PRICE_HKD,
    IBKR_COMMISSION_RATE,
    IBKR_MIN_COMMISSION_HKD,
    SFC_LEVY_RATE,
    STAMP_DUTY_RATE,
    STATUTORY_ONE_WAY_RATE,
    STATUTORY_ROUND_TRIP_RATE,
    TRADING_FEE_RATE,
    calc_board_lot_sizing,
    calc_hkex_trade_fees,
    get_tick_size_2026,
    snap_to_tick_2026,
)


# ---------------------------------------------------------------------------
# 1. Statutory Fee Constants & Fee Calculator Tests
# ---------------------------------------------------------------------------
def test_statutory_rate_constants_exact_sum() -> None:
    total = STAMP_DUTY_RATE + TRADING_FEE_RATE + SFC_LEVY_RATE + AFRC_LEVY_RATE + CCASS_SSF_RATE
    assert math.isclose(total, 0.001127, rel_tol=0.0, abs_tol=1e-12)
    assert STATUTORY_ONE_WAY_RATE == 0.001127
    assert STATUTORY_ROUND_TRIP_RATE == 0.002254
    assert FUTU_COMMISSION_RATE == 0.0
    assert FUTU_PLATFORM_FEE_HKD == 15.0
    assert IBKR_COMMISSION_RATE == 0.0008
    assert IBKR_MIN_COMMISSION_HKD == 18.0
    assert HKEX_MIN_PRICE_HKD == 0.01
    assert HKEX_MAX_PUBLISHED_PRICE_HKD == 9995.0


@pytest.mark.parametrize(
    "notional",
    [1_000, 2_000, 14_000, 29_000, 50_000, 100_000, 1_000_000],
)
def test_exact_multiples_of_1000_stamp_duty_and_rate(notional: int) -> None:
    res = calc_hkex_trade_fees(notional, "futu")
    assert res["stamp_duty"] == float(notional // 1000)
    assert math.isclose(res["statutory_total"] / notional, STATUTORY_ONE_WAY_RATE, rel_tol=0.0, abs_tol=1e-12)
    sub_sum = (
        res["stamp_duty"]
        + res["trading_fee"]
        + res["sfc_levy"]
        + res["afrc_levy"]
        + res["ccass_ssf"]
    )
    assert math.isclose(res["statutory_total"], sub_sum, rel_tol=0.0, abs_tol=1e-12)


@pytest.mark.parametrize(
    ("notional_expr", "expected_stamp"),
    [
        (0.07 * 100_000, 7.0),
        (0.14 * 50_000, 7.0),
        (0.14 * 100_000, 14.0),
        (0.28 * 100_000, 28.0),
        (0.55 * 100_000, 55.0),
        (1.10 * 50_000, 55.0),
        (2.20 * 50_000, 110.0),
        (2.20 * 50_000_000, 110_000.0),
    ],
)
def test_ieee754_price_times_shares_stamp_duty_no_overcharge(
    notional_expr: float,
    expected_stamp: float,
) -> None:
    """Eliminates binary64 ULP drift overcharges on exact HKD 1,000 multiples."""
    res = calc_hkex_trade_fees(notional_expr, "futu")
    assert res["stamp_duty"] == expected_stamp


@pytest.mark.parametrize(
    ("notional", "expected_stamp"),
    [
        (1e-10, 1.0),
        (0.01, 1.0),
        (1000.0001, 2.0),
        (1000.001, 2.0),
        (1000.01, 2.0),
        (2001.0, 3.0),
        (22_500.0, 23.0),
        (100_000_001.0, 100_001.0),
    ],
)
def test_real_fractional_excess_always_rounds_up_stamp_duty(
    notional: float,
    expected_stamp: float,
) -> None:
    res = calc_hkex_trade_fees(notional, "futu")
    assert res["stamp_duty"] == expected_stamp
    assert res["statutory_total"] >= notional * STATUTORY_ONE_WAY_RATE - 1e-12


def test_stamp_duty_exempt_flag() -> None:
    res = calc_hkex_trade_fees(50_000, "futu", stamp_duty_exempt=True)
    assert res["stamp_duty"] == 0.0
    assert math.isclose(res["statutory_total"], 6.35, abs_tol=1e-12)
    assert math.isclose(res["total_one_way_hkd"], 21.35, abs_tol=1e-12)
    assert math.isclose(res["estimated_round_trip_hkd"], 42.70, abs_tol=1e-12)


def test_ccass_ssf_post_2025_no_min_no_max() -> None:
    small = calc_hkex_trade_fees(10_000, "futu")
    assert math.isclose(small["ccass_ssf"], 0.42, abs_tol=1e-12)
    assert small["ccass_ssf"] < 2.0  # legacy HKD 2 minimum removed

    large = calc_hkex_trade_fees(10_000_000, "futu")
    assert math.isclose(large["ccass_ssf"], 420.0, abs_tol=1e-12)
    assert large["ccass_ssf"] > 100.0  # legacy HKD 100 cap removed
    assert large["stamp_duty"] == 10_000.0
    assert math.isclose(large["statutory_total"], 11_270.0, abs_tol=1e-12)
    assert math.isclose(large["total_one_way_hkd"], 11_285.0, abs_tol=1e-12)


def test_small_notional_full_precision_positivity() -> None:
    res = calc_hkex_trade_fees(1_000, "futu")
    assert math.isclose(res["afrc_levy"], 0.0015, abs_tol=1e-12)
    assert res["afrc_levy"] > 0
    assert math.isclose(res["ccass_ssf"], 0.042, abs_tol=1e-12)
    assert math.isclose(res["statutory_total"], 1.127, abs_tol=1e-12)


def test_broker_schedules_futu_and_ibkr() -> None:
    futu_50k = calc_hkex_trade_fees(50_000, "FUTU")
    assert futu_50k["broker"] == "futu"
    assert futu_50k["broker_commission"] == 0.0
    assert futu_50k["platform_fee"] == 15.0
    assert futu_50k["broker_total"] == 15.0
    assert math.isclose(futu_50k["statutory_total"], 56.35, abs_tol=1e-12)
    assert math.isclose(futu_50k["total_one_way_hkd"], 71.35, abs_tol=1e-12)
    assert math.isclose(futu_50k["estimated_round_trip_hkd"], 142.70, abs_tol=1e-12)
    assert math.isclose(futu_50k["effective_one_way_rate"], 0.001427, abs_tol=1e-12)
    assert math.isclose(futu_50k["effective_round_trip_rate"], 0.002854, abs_tol=1e-12)

    ibkr_10k = calc_hkex_trade_fees(10_000, "IBKR")
    assert ibkr_10k["broker"] == "ibkr"
    assert ibkr_10k["broker_commission"] == 18.0
    assert ibkr_10k["platform_fee"] == 0.0
    assert math.isclose(ibkr_10k["total_one_way_hkd"], 29.27, abs_tol=1e-12)

    ibkr_crossover = calc_hkex_trade_fees(22_500, "ibkr")
    assert ibkr_crossover["broker_commission"] == 18.0
    assert ibkr_crossover["stamp_duty"] == 23.0

    ibkr_50k = calc_hkex_trade_fees(50_000, "ibkr")
    assert ibkr_50k["broker_commission"] == 40.0
    assert ibkr_50k["platform_fee"] == 0.0
    assert math.isclose(ibkr_50k["total_one_way_hkd"], 96.35, abs_tol=1e-12)
    assert math.isclose(ibkr_50k["estimated_round_trip_hkd"], 192.70, abs_tol=1e-12)


@pytest.mark.parametrize("bad_broker", ["hsbc", "", "unknown", 123])
def test_trade_fees_invalid_broker(bad_broker: object) -> None:
    with pytest.raises(ValueError):
        calc_hkex_trade_fees(10_000, bad_broker)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad_notional", [0, -100, float("nan"), float("inf"), float("-inf"), True, False, "1000"])
def test_trade_fees_invalid_notional(bad_notional: object) -> None:
    with pytest.raises(ValueError):
        calc_hkex_trade_fees(bad_notional, "futu")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 2. Post-Aug-2026 HKEX Minimum Spread Table & Tick Snapping Tests
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("price", "expected_tick"),
    [
        (0.005, 0.001),
        (0.01, 0.001),
        (0.25, 0.001),
        (0.251, 0.005),
        (0.50, 0.005),
        (0.505, 0.005),
        (10.00, 0.005),
        (10.001, 0.01),
        (20.00, 0.01),
        (20.01, 0.02),
        (50.00, 0.02),
        (50.01, 0.05),
        (100.00, 0.05),
        (100.01, 0.10),
        (200.00, 0.10),
        (200.01, 0.20),
        (500.00, 0.20),
        (500.01, 0.50),
        (1000.00, 0.50),
        (1000.01, 1.0),
        (2000.00, 1.0),
        (2000.01, 2.0),
        (5000.00, 2.0),
        (5000.01, 5.0),
        (9995.00, 5.0),
        (10000.0, 5.0),
    ],
)
def test_tick_size_2026_all_26_boundaries(price: float, expected_tick: float) -> None:
    assert get_tick_size_2026(price) == expected_tick


@pytest.mark.parametrize("bad_price", [0, -1.0, float("nan"), float("inf"), float("-inf"), False, True])
def test_tick_size_and_snap_invalid_price(bad_price: object) -> None:
    with pytest.raises(ValueError):
        get_tick_size_2026(bad_price)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        snap_to_tick_2026(bad_price)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("price", "down", "up", "nearest"),
    [
        (10.004, 10.0, 10.01, 10.0),
        (10.005, 10.0, 10.01, 10.01),  # NEVER illegal 10.005!
        (9.999, 9.995, 10.0, 10.0),
        (10.00, 10.0, 10.0, 10.0),
        (0.251, 0.25, 0.255, 0.25),
        (0.2525, 0.25, 0.255, 0.255),
        (0.2496, 0.249, 0.25, 0.25),
        (0.004, 0.01, 0.01, 0.01),
        (0.0004, 0.01, 0.01, 0.01),
        (9996.0, 9995.0, 10000.0, 9995.0),
        (9997.5, 9995.0, 10000.0, 10000.0),
    ],
)
def test_snap_to_tick_2026_cross_boundary_and_clamps(
    price: float,
    down: float,
    up: float,
    nearest: float,
) -> None:
    assert snap_to_tick_2026(price, "down") == down
    assert snap_to_tick_2026(price, "up") == up
    assert snap_to_tick_2026(price, "nearest") == nearest


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        (0.1 + 0.2, 0.3),
        (0.14 * 100, 14.0),
        (0.29 * 100, 29.0),
        (0.28, 0.28),
        (0.285, 0.285),
        (0.56, 0.56),
        (0.565, 0.565),
    ],
)
def test_snap_to_tick_2026_no_ieee754_drift(expr: float, expected: float) -> None:
    for direction in ("down", "up", "nearest"):
        assert snap_to_tick_2026(expr, direction) == expected


def test_snap_to_tick_2026_exhaustive_legal_grid_fixed_points() -> None:
    """All 12,690 legal post-Aug-2026 HKEX Part A prices [0.01..9995.00] must be exact fixed points."""
    bands = [
        (Decimal("0.01"), Decimal("0.25"), Decimal("0.001")),      # 241
        (Decimal("0.255"), Decimal("10.00"), Decimal("0.005")),    # 1,950
        (Decimal("10.01"), Decimal("20.00"), Decimal("0.01")),     # 1,000
        (Decimal("20.02"), Decimal("50.00"), Decimal("0.02")),     # 1,500
        (Decimal("50.05"), Decimal("100.00"), Decimal("0.05")),    # 1,000
        (Decimal("100.10"), Decimal("200.00"), Decimal("0.10")),   # 1,000
        (Decimal("200.20"), Decimal("500.00"), Decimal("0.20")),   # 1,500
        (Decimal("500.50"), Decimal("1000.00"), Decimal("0.50")),  # 1,000
        (Decimal("1001.0"), Decimal("2000.0"), Decimal("1.0")),    # 1,000
        (Decimal("2002.0"), Decimal("5000.0"), Decimal("2.0")),    # 1,500
        (Decimal("5005.0"), Decimal("9995.0"), Decimal("5.0")),    # 999
    ]
    count = 0
    for start, end, step in bands:
        cur = start
        while cur <= end:
            p = float(cur)
            for direction in ("down", "up", "nearest"):
                assert snap_to_tick_2026(p, direction) == p
            cur += step
            count += 1
        # Verify midpoint ordering & idempotence in every band
        for probe in (start + step * Decimal("0.25"), start + step * Decimal("0.5"), end - step * Decimal("0.25")):
            pf = float(probe)
            dn = snap_to_tick_2026(pf, "down")
            up = snap_to_tick_2026(pf, "up")
            nr = snap_to_tick_2026(pf, "nearest")
            assert dn <= pf <= up
            assert dn <= nr <= up
            assert snap_to_tick_2026(dn, "down") == dn
            assert snap_to_tick_2026(up, "up") == up
            assert snap_to_tick_2026(nr, "nearest") == nr
    assert count == 12_690


@pytest.mark.parametrize("bad_dir", ["ceil", "floor", "", None, 1])
def test_snap_to_tick_2026_invalid_direction(bad_dir: object) -> None:
    with pytest.raises(ValueError):
        snap_to_tick_2026(10.0, bad_dir)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 3. Board-Lot Sizing Tests (Including Sub-1 HKD & Fee-Inclusive Capital Cap)
# ---------------------------------------------------------------------------
def test_board_lot_sizing_risk_capped_tencent_like() -> None:
    res = calc_board_lot_sizing(100_000, 0.02, 350.0, 330.0, 100, "futu")
    assert res["lots"] == 1
    assert res["shares"] == 100
    assert res["entry_price"] == 350.0
    assert res["stop_price"] == 330.0
    assert res["risk_per_share_hkd"] == 20.0
    assert res["one_lot_cost_hkd"] == 35_000.0
    assert res["one_lot_risk_hkd"] == 2_000.0
    assert res["risk_budget_hkd"] == 2_000.0
    assert res["entry_notional_hkd"] == 35_000.0
    assert res["total_risk_hkd"] == 2_000.0
    assert math.isclose(res["entry_fees_hkd"], 54.445, abs_tol=1e-9)
    assert math.isclose(res["total_entry_cash_hkd"], 35_054.445, abs_tol=1e-9)
    assert res["total_entry_cash_hkd"] <= 100_000.0
    assert res["limiting_constraint"] == "risk"
    assert res["target_1r_price"] == 370.0
    assert res["target_2r_price"] == 390.0
    assert res["target_3r_price"] == 410.0


def test_board_lot_sizing_capital_capped_ibkr() -> None:
    res = calc_board_lot_sizing(100_000, 0.05, 350.0, 345.0, 100, "ibkr")
    assert res["lots_by_risk"] == 10
    assert res["lots_by_capital"] == 2
    assert res["lots"] == 2
    assert res["shares"] == 200
    assert res["limiting_constraint"] == "capital"
    assert math.isclose(res["total_entry_cash_hkd"], 70_134.89, abs_tol=1e-9)
    assert res["total_entry_cash_hkd"] <= 100_000.0


def test_board_lot_sizing_fee_aware_capital_boundary_zero_lots() -> None:
    res = calc_board_lot_sizing(10_000, 0.50, 10.0, 8.0, 1000, "futu")
    assert res["one_lot_cost_hkd"] == 10_000.0
    assert res["lots_by_capital"] == 0  # entry fees push 10,026.27 > 10,000
    assert res["lots"] == 0
    assert res["shares"] == 0
    assert res["entry_notional_hkd"] == 0.0
    assert res["entry_fees_hkd"] == 0.0
    assert res["total_entry_cash_hkd"] == 0.0
    assert res["estimated_round_trip_fees_hkd"] == 0.0
    assert res["limiting_constraint"] == "zero_capital"


def test_board_lot_sizing_zero_risk_cap() -> None:
    res = calc_board_lot_sizing(100_000, 0.01, 350.0, 330.0, 100, "futu")
    assert res["lots"] == 0
    assert res["shares"] == 0
    assert res["entry_notional_hkd"] == 0.0
    assert res["estimated_round_trip_fees_hkd"] == 0.0
    assert res["one_lot_cost_hkd"] == 35_000.0
    assert res["limiting_constraint"] == "zero_risk"


def test_board_lot_sizing_sub1_and_sub025_hkd_2a_amended() -> None:
    sensetime = calc_board_lot_sizing(50_000, 0.02, 0.995, 0.895, 1000, "futu")
    assert sensetime["lots"] == 10
    assert sensetime["shares"] == 10_000
    assert math.isclose(sensetime["entry_notional_hkd"], 9_950.0, abs_tol=1e-9)
    assert sensetime["total_risk_hkd"] == 1_000.0

    # 0.14 * 50,000 = 7,000 exact in Decimal -> stamp duty == 7 (no IEEE 754 overcharge)
    penny = calc_board_lot_sizing(50_000, 0.02, 0.14, 0.12, 10_000, "ibkr")
    assert penny["lots"] == 5
    assert penny["shares"] == 50_000
    assert penny["entry_notional_hkd"] == 7_000.0
    assert math.isclose(penny["entry_fees_hkd"], 25.889, abs_tol=1e-9)
    assert penny["total_entry_cash_hkd"] <= 50_000.0


def test_board_lot_sizing_tick_snapping_and_collision_guard() -> None:
    snapped = calc_board_lot_sizing(50_000, 0.02, 10.004, 9.503, 1000)
    assert snapped["entry_price"] == 10.0
    assert snapped["stop_price"] == 9.5

    # Collision guard bumps entry up to 10.01 when nearest collides with stop=10.0
    collision = calc_board_lot_sizing(50_000, 0.02, 10.004, 10.001, 1000)
    assert collision["entry_price"] == 10.01
    assert collision["stop_price"] == 10.0

    # Both < 0.01 clamp to 0.01 -> must raise ValueError
    with pytest.raises(ValueError, match="collapse"):
        calc_board_lot_sizing(50_000, 0.02, 0.008, 0.005, 1000)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"budget_hkd": 50_000, "risk_pct": 0.02, "entry": 10.0, "stop": 10.0, "lot_size": 1000},
        {"budget_hkd": 50_000, "risk_pct": 0.02, "entry": 9.0, "stop": 10.0, "lot_size": 1000},
        {"budget_hkd": 50_000, "risk_pct": 0.02, "entry": 10.0, "stop": 9.0, "lot_size": 0},
        {"budget_hkd": 50_000, "risk_pct": 0.02, "entry": 10.0, "stop": 9.0, "lot_size": 100.5},
        {"budget_hkd": 50_000, "risk_pct": 0.02, "entry": 10.0, "stop": 9.0, "lot_size": True},
        {"budget_hkd": 0, "risk_pct": 0.02, "entry": 10.0, "stop": 9.0, "lot_size": 1000},
        {"budget_hkd": 50_000, "risk_pct": 0.0, "entry": 10.0, "stop": 9.0, "lot_size": 1000},
        {"budget_hkd": 50_000, "risk_pct": 1.5, "entry": 10.0, "stop": 9.0, "lot_size": 1000},
        {"budget_hkd": 50_000, "risk_pct": 0.02, "entry": 10.0, "stop": 9.0, "lot_size": 1000, "broker": "other"},
    ],
)
def test_board_lot_sizing_invalid_inputs(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        calc_board_lot_sizing(**kwargs)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 4. Cross-Module Contract Compatibility Assertions (M1 -> M2 / E2E)
# ---------------------------------------------------------------------------
def test_m1_class_identity_and_exports() -> None:
    assert data_loader.RawBar is corporate_actions.RawBar is hkex_backtest.RawBar
    assert data_loader.AdjustedBar is corporate_actions.AdjustedBar is hkex_backtest.AdjustedBar
    assert microstructure.STATUTORY_ONE_WAY_RATE == hkex_backtest.STATUTORY_ONE_WAY_RATE

    expected_exports = {
        "RawBar",
        "AdjustedBar",
        "CorpActionEvent",
        "STATUTORY_ONE_WAY_RATE",
        "get_tick_size_2026",
        "snap_to_tick_2026",
        "calc_hkex_trade_fees",
        "calc_board_lot_sizing",
        "parse_corp_action",
        "build_multiplicative_adjusted_bars",
        "TENCENT_KLINE_URL",
        "HKEX_BENCHMARKS",
        "load_hkex_universe",
        "fetch_kline_2000d",
        "load_full_dataset",
    }
    assert expected_exports.issubset(set(hkex_backtest.__all__))


def test_dataclass_exact_field_names_and_order() -> None:
    assert tuple(f.name for f in fields(corporate_actions.RawBar)) == (
        "date",
        "open",
        "close",
        "high",
        "low",
        "volume",
        "amount_hkd",
        "turnover_pct",
        "corp_action",
    )
    assert tuple(f.name for f in fields(corporate_actions.AdjustedBar)) == (
        "date",
        "open",
        "high",
        "low",
        "close",
        "raw_open",
        "raw_high",
        "raw_low",
        "raw_close",
        "volume",
        "adj_volume",
        "amount_hkd",
        "cum_factor",
        "has_corp_action",
        "action_note",
        "turnover_pct",
        "share_step",
    )


def test_public_function_signatures_match_project_contract() -> None:
    assert list(inspect.signature(get_tick_size_2026).parameters) == ["price"]
    assert list(inspect.signature(snap_to_tick_2026).parameters) == ["price", "direction"]
    assert inspect.signature(snap_to_tick_2026).parameters["direction"].default == "nearest"

    fee_params = inspect.signature(calc_hkex_trade_fees).parameters
    assert list(fee_params)[:2] == ["notional_hkd", "broker"]
    assert fee_params["broker"].default == "futu"

    lot_params = inspect.signature(calc_board_lot_sizing).parameters
    assert list(lot_params)[:6] == ["budget_hkd", "risk_pct", "entry", "stop", "lot_size", "broker"]
    assert lot_params["broker"].default == "futu"

    ca_params = inspect.signature(corporate_actions.parse_corp_action).parameters
    assert list(ca_params) == ["corp_action", "prev_raw_close", "fx_rates"]
    assert ca_params["fx_rates"].default is None

    adj_params = inspect.signature(corporate_actions.build_multiplicative_adjusted_bars).parameters
    assert list(adj_params) == ["raw_bars", "fx_rates"]
    assert adj_params["fx_rates"].default is None

    uni_params = inspect.signature(data_loader.load_hkex_universe).parameters
    assert list(uni_params) == ["cache_dir", "refresh"]

    kl_params = inspect.signature(data_loader.fetch_kline_2000d).parameters
    assert list(kl_params) == ["symbol", "cache_dir", "count", "refresh"]
    assert kl_params["count"].default == 2000

    ds_params = inspect.signature(data_loader.load_full_dataset).parameters
    assert list(ds_params) == ["cache_dir", "max_workers", "refresh", "limit_codes"]
    assert ds_params["max_workers"].default == 16
