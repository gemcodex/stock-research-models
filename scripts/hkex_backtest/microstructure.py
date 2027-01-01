"""2026 HKEX Microstructure: Statutory Fees, Minimum Spread Table & Board-Lot Sizing.

Pure Python 3.12 standard library implementation using exact ``Decimal`` arithmetic
to eliminate IEEE 754 binary64 floating-point drift in:
  1. Stamp duty rounding (0.10% per side, rounded UP to nearest HKD 1, with 1e-12
     relative ULP snap on float inputs to prevent HKD 1 overcharges on exact HKD 1,000
     multiples such as ``0.14 * 100_000`` or ``1.10 * 50_000``).
  2. Post-August-2026 SEHK Second Schedule Part A minimum spread table (Phase 1
     effective 4 Aug 2025 + Phase 2 effective 3 Aug 2026) with half-open ``(low, high]``
     bands and zero floating-point drift across all 12,690 legal HKEX prices.
  3. Fee-inclusive board-lot position sizing honoring both risk budget and retail
     cash capital budget (including one-way entry transaction costs), supporting
     all HKEX Main Board equities down to HKD 0.01 (no HKD 1.00 price floor).

Note on sub-fee precision:
  In broker contract notes, HKEX Trading Fee, SFC Transaction Levy, AFRC Transaction
  Levy, and CCASS Stock Settlement Fee may be rounded per line to the nearest cent
  (<= HKD 0.015 difference on small tickets, HKD 0.00 at >= HKD 100,000). This module
  retains full ``Decimal`` ad-valorem precision on sub-fees (converted to ``float`` on
  return) so small-notional positivity, exact flat CCASS SSF proportionality, and exact
  ``STATUTORY_ONE_WAY_RATE == 0.001127`` invariants hold without truncation artifacts.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
import math
from typing import Any

# ---------------------------------------------------------------------------
# Official 2026 HKEX Statutory Fee Rates (post-30-Jun-2025 flat CCASS SSF)
# ---------------------------------------------------------------------------
_DEC_STAMP_DUTY_RATE = Decimal("0.001")          # 0.10% per side, ceil to HKD 1
_DEC_TRADING_FEE_RATE = Decimal("0.0000565")     # 0.00565% per side
_DEC_SFC_LEVY_RATE = Decimal("0.000027")         # 0.0027% per side
_DEC_AFRC_LEVY_RATE = Decimal("0.0000015")       # 0.00015% per side
_DEC_CCASS_SSF_RATE = Decimal("0.000042")        # 0.0042% flat (no HKD 2 min / no HKD 100 max)

_DEC_STATUTORY_ONE_WAY_RATE = (
    _DEC_STAMP_DUTY_RATE
    + _DEC_TRADING_FEE_RATE
    + _DEC_SFC_LEVY_RATE
    + _DEC_AFRC_LEVY_RATE
    + _DEC_CCASS_SSF_RATE
)
_DEC_STATUTORY_ROUND_TRIP_RATE = _DEC_STATUTORY_ONE_WAY_RATE * Decimal("2")

# Broker schedules (Hong Kong equities, 2026)
_DEC_FUTU_COMMISSION_RATE = Decimal("0")
_DEC_FUTU_PLATFORM_FEE_HKD = Decimal("15")
_DEC_IBKR_COMMISSION_RATE = Decimal("0.0008")    # 0.08% fixed tier
_DEC_IBKR_MIN_COMMISSION_HKD = Decimal("18")     # HKD 18 minimum (crossover at HKD 22,500)

# HKEX Part A published order price bounds
_DEC_HKEX_MIN_PRICE_HKD = Decimal("0.01")
_DEC_HKEX_MAX_PUBLISHED_PRICE_HKD = Decimal("9995.00")

# Public float constants
STAMP_DUTY_RATE: float = float(_DEC_STAMP_DUTY_RATE)
TRADING_FEE_RATE: float = float(_DEC_TRADING_FEE_RATE)
SFC_LEVY_RATE: float = float(_DEC_SFC_LEVY_RATE)
AFRC_LEVY_RATE: float = float(_DEC_AFRC_LEVY_RATE)
CCASS_SSF_RATE: float = float(_DEC_CCASS_SSF_RATE)
STATUTORY_ONE_WAY_RATE: float = float(_DEC_STATUTORY_ONE_WAY_RATE)
STATUTORY_ROUND_TRIP_RATE: float = float(_DEC_STATUTORY_ROUND_TRIP_RATE)

FUTU_COMMISSION_RATE: float = float(_DEC_FUTU_COMMISSION_RATE)
FUTU_PLATFORM_FEE_HKD: float = float(_DEC_FUTU_PLATFORM_FEE_HKD)
IBKR_COMMISSION_RATE: float = float(_DEC_IBKR_COMMISSION_RATE)
IBKR_MIN_COMMISSION_HKD: float = float(_DEC_IBKR_MIN_COMMISSION_HKD)

HKEX_MIN_PRICE_HKD: float = float(_DEC_HKEX_MIN_PRICE_HKD)
HKEX_MAX_PUBLISHED_PRICE_HKD: float = float(_DEC_HKEX_MAX_PUBLISHED_PRICE_HKD)

# Post-Aug-2026 SEHK Second Schedule Part A spread bands: (upper_inclusive, tick_size)
_SPREAD_BANDS_2026: tuple[tuple[Decimal, Decimal], ...] = (
    (Decimal("0.25"), Decimal("0.001")),
    (Decimal("10.00"), Decimal("0.005")),
    (Decimal("20.00"), Decimal("0.01")),
    (Decimal("50.00"), Decimal("0.02")),
    (Decimal("100.00"), Decimal("0.05")),
    (Decimal("200.00"), Decimal("0.10")),
    (Decimal("500.00"), Decimal("0.20")),
    (Decimal("1000.00"), Decimal("0.50")),
    (Decimal("2000.00"), Decimal("1.0")),
    (Decimal("5000.00"), Decimal("2.0")),
)
_TOP_SPREAD_TICK_2026 = Decimal("5.0")

_VALID_BROKERS = frozenset({"futu", "ibkr"})
_VALID_DIRECTIONS = frozenset({"nearest", "down", "up"})
_FLOAT_STAMP_ULP_REL_TOL = Decimal("1e-12")


def _normalize_broker(broker: Any) -> str:
    if not isinstance(broker, str):
        raise ValueError(f"Unsupported broker: {broker!r}; expected 'futu' or 'ibkr'")
    norm = broker.strip().lower()
    if norm not in _VALID_BROKERS:
        raise ValueError(f"Unsupported broker: {broker!r}; expected 'futu' or 'ibkr'")
    return norm


def _to_exact_positive_decimal(value: Any, name: str) -> tuple[Decimal, bool]:
    """Convert positive finite numeric input to ``(Decimal, is_float_input)``."""
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError(f"{name} must be a positive finite number, got {value!r}")
    if isinstance(value, Decimal):
        if not value.is_finite() or value <= 0:
            raise ValueError(f"{name} must be finite and > 0, got {value!r}")
        return value, False
    if isinstance(value, int):
        if value <= 0:
            raise ValueError(f"{name} must be > 0, got {value!r}")
        return Decimal(value), False
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and > 0, got {value!r}")
    return Decimal(str(value)), True


def _to_clean_price_decimal(price: Any, name: str = "price") -> Decimal:
    """Convert positive finite price to ``Decimal``, stripping binary64 representation noise."""
    if isinstance(price, bool) or not isinstance(price, (int, float, Decimal)):
        raise ValueError(f"{name} must be a positive finite number, got {price!r}")
    if isinstance(price, Decimal):
        if not price.is_finite() or price <= 0:
            raise ValueError(f"{name} must be finite and > 0, got {price!r}")
        return price
    if isinstance(price, int):
        if price <= 0:
            raise ValueError(f"{name} must be > 0, got {price!r}")
        return Decimal(price)
    if not math.isfinite(price) or price <= 0:
        raise ValueError(f"{name} must be finite and > 0, got {price!r}")
    # 12 significant digits cleanly strips binary64 noise (e.g. 0.1+0.2, 0.14*100, 0.29*100)
    # while preserving sub-tick precision across the entire HKEX range (0.01..9995+).
    return Decimal(f"{price:.12g}")


def _get_tick_decimal_2026(price_dec: Decimal) -> Decimal:
    for upper, tick in _SPREAD_BANDS_2026:
        if price_dec <= upper:
            return tick
    return _TOP_SPREAD_TICK_2026


def _snap_to_tick_decimal_2026(price_dec: Decimal, direction_norm: str) -> Decimal:
    if price_dec < _DEC_HKEX_MIN_PRICE_HKD:
        return _DEC_HKEX_MIN_PRICE_HKD
    tick = _get_tick_decimal_2026(price_dec)
    quotient = price_dec / tick
    if direction_norm == "down":
        ticks = quotient.to_integral_value(rounding=ROUND_FLOOR)
    elif direction_norm == "up":
        ticks = quotient.to_integral_value(rounding=ROUND_CEILING)
    else:
        ticks = quotient.to_integral_value(rounding=ROUND_HALF_UP)
    snapped = ticks * tick
    if snapped < _DEC_HKEX_MIN_PRICE_HKD:
        return _DEC_HKEX_MIN_PRICE_HKD
    return snapped


def _calc_stamp_duty_decimal(
    notional_dec: Decimal,
    *,
    is_float: bool,
    stamp_duty_exempt: bool,
) -> Decimal:
    if stamp_duty_exempt:
        return Decimal("0")
    raw_stamp = notional_dec * _DEC_STAMP_DUTY_RATE
    if is_float:
        nearest_int = raw_stamp.to_integral_value(rounding=ROUND_HALF_UP)
        # Strip pure binary64 ULP noise (<= 1e-12 relative) immediately above a positive
        # integer dollar while preserving every genuine excess (e.g. 1000.0001 -> 2,
        # 2001.0 -> 3) and never snapping positive notionals down to 0.
        if (
            nearest_int >= Decimal("1")
            and raw_stamp > nearest_int
            and (raw_stamp - nearest_int) <= _FLOAT_STAMP_ULP_REL_TOL * nearest_int
        ):
            raw_stamp = nearest_int
    return raw_stamp.to_integral_value(rounding=ROUND_CEILING)


def _calc_trade_fees_decimal(
    notional_dec: Decimal,
    broker_norm: str,
    *,
    is_float: bool,
    stamp_duty_exempt: bool,
) -> dict[str, Decimal]:
    stamp_duty = _calc_stamp_duty_decimal(
        notional_dec,
        is_float=is_float,
        stamp_duty_exempt=stamp_duty_exempt,
    )
    trading_fee = notional_dec * _DEC_TRADING_FEE_RATE
    sfc_levy = notional_dec * _DEC_SFC_LEVY_RATE
    afrc_levy = notional_dec * _DEC_AFRC_LEVY_RATE
    ccass_ssf = notional_dec * _DEC_CCASS_SSF_RATE
    statutory_total = stamp_duty + trading_fee + sfc_levy + afrc_levy + ccass_ssf

    if broker_norm == "futu":
        broker_commission = notional_dec * _DEC_FUTU_COMMISSION_RATE
        platform_fee = _DEC_FUTU_PLATFORM_FEE_HKD
    else:
        broker_commission = max(
            _DEC_IBKR_MIN_COMMISSION_HKD,
            notional_dec * _DEC_IBKR_COMMISSION_RATE,
        )
        platform_fee = Decimal("0")

    broker_total = broker_commission + platform_fee
    total_one_way = statutory_total + broker_total
    estimated_round_trip = total_one_way * Decimal("2")
    return {
        "notional_hkd": notional_dec,
        "stamp_duty": stamp_duty,
        "trading_fee": trading_fee,
        "sfc_levy": sfc_levy,
        "afrc_levy": afrc_levy,
        "ccass_ssf": ccass_ssf,
        "statutory_total": statutory_total,
        "broker_commission": broker_commission,
        "platform_fee": platform_fee,
        "broker_total": broker_total,
        "total_one_way_hkd": total_one_way,
        "effective_one_way_rate": total_one_way / notional_dec,
        "estimated_round_trip_hkd": estimated_round_trip,
        "effective_round_trip_rate": estimated_round_trip / notional_dec,
    }


def get_tick_size_2026(price: float) -> float:
    """Return the post-August-2026 HKEX Part A minimum spread tick size for ``price``.

    Uses official SEHK Second Schedule ``(low, high]`` ("Over X to Y") band semantics:
      - ``(0, 0.25]``: ``0.001``
      - ``(0.25, 10.00]``: ``0.005`` (Phase 2 reduced ``0.50-10.00`` from ``0.01``)
      - ``(10.00, 20.00]``: ``0.01`` (Phase 1 reduced from ``0.02``)
      - ``(20.00, 50.00]``: ``0.02`` (Phase 1 reduced from ``0.05``)
      - ``(50.00, 100.00]``: ``0.05``
      - ``(100.00, 200.00]``: ``0.10``
      - ``(200.00, 500.00]``: ``0.20``
      - ``(500.00, 1000.00]``: ``0.50``
      - ``(1000.00, 2000.00]``: ``1.0``
      - ``(2000.00, 5000.00]``: ``2.0``
      - ``> 5000.00``: ``5.0``
    """
    price_dec = _to_clean_price_decimal(price, "price")
    return float(_get_tick_decimal_2026(price_dec))


def snap_to_tick_2026(price: float, direction: str = "nearest") -> float:
    """Snap ``price`` onto the post-August-2026 HKEX Part A legal tick grid.

    Args:
        price: Positive finite HKD price. Values in ``(0, 0.01)`` clamp to ``0.01``
            (HKEX's minimum legal trading price).
        direction: ``"nearest"`` (half-up), ``"down"`` (floor), or ``"up"`` (ceiling).

    Returns:
        Legal HKEX tick price as a clean ``float`` without IEEE 754 drift.
    """
    price_dec = _to_clean_price_decimal(price, "price")
    if not isinstance(direction, str):
        raise ValueError(
            f"direction must be one of 'nearest', 'down', 'up'; got {direction!r}"
        )
    direction_norm = direction.strip().lower()
    if direction_norm not in _VALID_DIRECTIONS:
        raise ValueError(
            f"direction must be one of 'nearest', 'down', 'up'; got {direction!r}"
        )
    return float(_snap_to_tick_decimal_2026(price_dec, direction_norm))


def calc_hkex_trade_fees(
    notional_hkd: float,
    broker: str = "futu",
    *,
    stamp_duty_exempt: bool = False,
) -> dict[str, Any]:
    """Calculate exact 2026 HKEX statutory and broker transaction fees for one side.

    Args:
        notional_hkd: Positive finite gross trade value in HKD.
        broker: ``"futu"`` (0% commission + HKD 15 platform fee) or
            ``"ibkr"`` (0.08% commission, min HKD 18, HKD 0 platform fee).
        stamp_duty_exempt: Set ``True`` for stamp-duty-exempt instruments (e.g. ETFs).

    Returns:
        Dictionary containing full statutory breakdown, broker fees, one-way total,
        estimated symmetric round-trip total, and effective fee rates.
    """
    notional_dec, is_float = _to_exact_positive_decimal(notional_hkd, "notional_hkd")
    broker_norm = _normalize_broker(broker)
    fees = _calc_trade_fees_decimal(
        notional_dec,
        broker_norm,
        is_float=is_float,
        stamp_duty_exempt=stamp_duty_exempt,
    )
    return {
        "broker": broker_norm,
        "notional_hkd": float(fees["notional_hkd"]),
        "stamp_duty": float(fees["stamp_duty"]),
        "trading_fee": float(fees["trading_fee"]),
        "sfc_levy": float(fees["sfc_levy"]),
        "afrc_levy": float(fees["afrc_levy"]),
        "ccass_ssf": float(fees["ccass_ssf"]),
        "statutory_total": float(fees["statutory_total"]),
        "broker_commission": float(fees["broker_commission"]),
        "platform_fee": float(fees["platform_fee"]),
        "broker_total": float(fees["broker_total"]),
        "total_one_way_hkd": float(fees["total_one_way_hkd"]),
        "total_one_way": float(fees["total_one_way_hkd"]),
        "effective_one_way_rate": float(fees["effective_one_way_rate"]),
        "estimated_round_trip_hkd": float(fees["estimated_round_trip_hkd"]),
        "effective_round_trip_rate": float(fees["effective_round_trip_rate"]),
    }


def calc_board_lot_sizing(
    budget_hkd: float,
    risk_pct: float,
    entry: float,
    stop: float,
    lot_size: int,
    broker: str = "futu",
    *,
    snap_ticks: bool = True,
    stamp_duty_exempt: bool = False,
) -> dict[str, Any]:
    """Compute exact integer HKEX board-lot position sizing under risk and cash limits.

    Enforces two constraints simultaneously in exact ``Decimal`` arithmetic:
      1. Risk cap: ``shares * (entry_price - stop_price) <= budget_hkd * risk_pct``.
      2. Fee-inclusive cash cap: ``entry_notional_hkd + entry_fees_hkd <= budget_hkd``.

    Supports all HKEX Main Board equities including sub-1 HKD and sub-0.25 HKD names.
    """
    budget_dec, _ = _to_exact_positive_decimal(budget_hkd, "budget_hkd")
    risk_pct_dec, _ = _to_exact_positive_decimal(risk_pct, "risk_pct")
    if risk_pct_dec > Decimal("1"):
        raise ValueError(f"risk_pct must be in (0, 1.0], got {risk_pct!r}")

    raw_entry_dec = _to_clean_price_decimal(entry, "entry")
    raw_stop_dec = _to_clean_price_decimal(stop, "stop")
    if raw_entry_dec <= raw_stop_dec:
        raise ValueError(
            f"entry must be strictly greater than stop (long-only), got entry={entry!r}, stop={stop!r}"
        )

    if isinstance(lot_size, bool) or not isinstance(lot_size, int) or lot_size <= 0:
        raise ValueError(f"lot_size must be a positive integer, got {lot_size!r}")

    broker_norm = _normalize_broker(broker)

    if snap_ticks:
        entry_dec = _snap_to_tick_decimal_2026(raw_entry_dec, "nearest")
        stop_dec = _snap_to_tick_decimal_2026(raw_stop_dec, "down")
        if entry_dec <= stop_dec:
            entry_dec = _snap_to_tick_decimal_2026(raw_entry_dec, "up")
            if entry_dec <= stop_dec:
                raise ValueError(
                    "entry and stop collapse to the same HKEX tick after snapping"
                )
    else:
        entry_dec = raw_entry_dec
        stop_dec = raw_stop_dec

    risk_per_share = entry_dec - stop_dec
    lot_dec = Decimal(lot_size)
    one_lot_cost = entry_dec * lot_dec
    one_lot_risk = risk_per_share * lot_dec
    risk_budget = budget_dec * risk_pct_dec

    lots_by_risk = int(risk_budget // one_lot_risk)

    # Exact O(log N) binary search for maximum affordable integer lots including entry fees.
    lo = 0
    hi = int(budget_dec // one_lot_cost)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        notional_mid = Decimal(mid) * one_lot_cost
        fees_mid = _calc_trade_fees_decimal(
            notional_mid,
            broker_norm,
            is_float=False,
            stamp_duty_exempt=stamp_duty_exempt,
        )
        if notional_mid + fees_mid["total_one_way_hkd"] <= budget_dec:
            lo = mid
        else:
            hi = mid - 1
    lots_by_capital = lo

    lots = min(lots_by_risk, lots_by_capital)
    shares = lots * lot_size

    if lots_by_risk == 0 and lots_by_capital == 0:
        limiting_constraint = "zero_both"
    elif lots_by_risk == 0:
        limiting_constraint = "zero_risk"
    elif lots_by_capital == 0:
        limiting_constraint = "zero_capital"
    elif lots_by_risk <= lots_by_capital:
        limiting_constraint = "risk"
    else:
        limiting_constraint = "capital"

    if lots == 0:
        entry_notional_dec = Decimal("0")
        entry_fees_dec = Decimal("0")
        total_entry_cash_dec = Decimal("0")
        total_risk_dec = Decimal("0")
        rt_fees_dec = Decimal("0")
        total_risk_incl_fees_dec = Decimal("0")
    else:
        entry_notional_dec = Decimal(shares) * entry_dec
        fees_dec = _calc_trade_fees_decimal(
            entry_notional_dec,
            broker_norm,
            is_float=False,
            stamp_duty_exempt=stamp_duty_exempt,
        )
        entry_fees_dec = fees_dec["total_one_way_hkd"]
        rt_fees_dec = fees_dec["estimated_round_trip_hkd"]
        total_entry_cash_dec = entry_notional_dec + entry_fees_dec
        total_risk_dec = Decimal(shares) * risk_per_share
        total_risk_incl_fees_dec = total_risk_dec + rt_fees_dec

    if snap_ticks:
        target_1r = _snap_to_tick_decimal_2026(entry_dec + risk_per_share, "nearest")
        target_2r = _snap_to_tick_decimal_2026(entry_dec + Decimal("2") * risk_per_share, "nearest")
        target_3r = _snap_to_tick_decimal_2026(entry_dec + Decimal("3") * risk_per_share, "nearest")
    else:
        target_1r = entry_dec + risk_per_share
        target_2r = entry_dec + Decimal("2") * risk_per_share
        target_3r = entry_dec + Decimal("3") * risk_per_share

    return {
        "broker": broker_norm,
        "lots": lots,
        "shares": shares,
        "lot_size": lot_size,
        "entry_price": float(entry_dec),
        "stop_price": float(stop_dec),
        "risk_per_share_hkd": float(risk_per_share),
        "one_lot_cost_hkd": float(one_lot_cost),
        "one_lot_risk_hkd": float(one_lot_risk),
        "risk_budget_hkd": float(risk_budget),
        "lots_by_risk": lots_by_risk,
        "lots_by_capital": lots_by_capital,
        "limiting_constraint": limiting_constraint,
        "entry_notional_hkd": float(entry_notional_dec),
        "entry_cost_hkd": float(entry_notional_dec),
        "entry_fees_hkd": float(entry_fees_dec),
        "total_entry_cash_hkd": float(total_entry_cash_dec),
        "total_risk_hkd": float(total_risk_dec),
        "estimated_round_trip_fees_hkd": float(rt_fees_dec),
        "round_trip_fees": float(rt_fees_dec),
        "total_risk_incl_fees_hkd": float(total_risk_incl_fees_dec),
        "target_1r_price": float(target_1r),
        "target_2r_price": float(target_2r),
        "target_3r_price": float(target_3r),
    }
