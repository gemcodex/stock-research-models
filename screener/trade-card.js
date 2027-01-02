/**
 * 2026 HKEX Trade Execution Card, Minimum Spread Table & Fee/Lot Calculator.
 *
 * Vanilla ES2022 module (zero bundler, zero dependencies).
 * Exact BigInt scaled-decimal arithmetic matching scripts/hkex_backtest/microstructure.py
 * with zero IEEE 754 binary64 drift on:
 *   1. Post-Aug-2025 (Phase 1) & post-Aug-2026 (Phase 2) SEHK Second Schedule Part A
 *      minimum spread bands (half-open (low, high] semantics).
 *   2. 2026 HKEX statutory fees (0.10% stamp duty rounded UP to nearest 1 HKD with 1e-12
 *      relative ULP snap on float inputs, 0.00565% trading fee, 0.0027% SFC levy,
 *      0.00015% AFRC levy, flat 0.0042% CCASS SSF => 0.1127% one-way / 0.2254% round-trip).
 *   3. Broker fee schedules (Futu HK vs IBKR HK) and integer board-lot sizing under both
 *      risk budget and fee-inclusive cash capital budget.
 *
 * Strictly complies with 2A amendment: NO >= 1 HKD price floor anywhere.
 * Prices < 1 HKD formatted with 4 decimal places; [1, 10] HKD with 3 decimal places; > 10 HKD with 2 decimal places.
 * Never emits literal dollar-sign characters in displayed text (uses 港元 / HKD).
 */
(function () {
  "use strict";

  // ---------------------------------------------------------------------------
  // Exact BigInt Scaled-Decimal Arithmetic (mirrors Python Decimal invariants)
  // ---------------------------------------------------------------------------
  const ZERO_BI = 0n;
  const ONE_BI = 1n;
  const TEN_BI = 10n;

  function pow10(n) {
    let r = ONE_BI;
    for (let i = 0; i < n; i += 1) r *= TEN_BI;
    return r;
  }

  function parseDecimalString(str) {
    const s = String(str).trim();
    const m = /^([+-]?)(\d+)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/.exec(s);
    if (!m) {
      throw new Error(`Invalid decimal string: ${s}`);
    }
    const sign = m[1] === "-" ? -1n : 1n;
    const intPart = m[2];
    const fracPart = m[3] || "";
    const expPart = m[4] ? parseInt(m[4], 10) : 0;
    const digits = (intPart + fracPart).replace(/^0+(?=\d)/, "");
    const val = BigInt(digits) * sign;
    const scale = fracPart.length - expPart;
    if (scale < 0) {
      return { v: val * pow10(-scale), s: 0 };
    }
    return { v: val, s: scale };
  }

  function decFromInt(n) {
    return { v: BigInt(n), s: 0 };
  }

  function decFromCleanPrice(price, name = "price") {
    if (typeof price === "boolean" || typeof price !== "number" || !Number.isFinite(price) || price <= 0) {
      throw new RangeError(`${name} must be a positive finite number, got ${String(price)}`);
    }
    // Mirrors Python Decimal(f"{price:.12g}") to strip binary64 representation noise.
    return parseDecimalString(price.toPrecision(12));
  }

  function decFromExactPositive(value, name) {
    if (typeof value === "boolean" || typeof value !== "number" || !Number.isFinite(value) || value <= 0) {
      throw new RangeError(`${name} must be a positive finite number, got ${String(value)}`);
    }
    if (Number.isInteger(value) && Number.isSafeInteger(value)) {
      return { d: decFromInt(value), isFloat: false };
    }
    return { d: parseDecimalString(String(value)), isFloat: true };
  }

  function decAlign(a, b) {
    if (a.s === b.s) return [a.v, b.v, a.s];
    if (a.s < b.s) return [a.v * pow10(b.s - a.s), b.v, b.s];
    return [a.v, b.v * pow10(a.s - b.s), a.s];
  }

  function decCmp(a, b) {
    const [av, bv] = decAlign(a, b);
    if (av < bv) return -1;
    if (av > bv) return 1;
    return 0;
  }

  function decAdd(a, b) {
    const [av, bv, s] = decAlign(a, b);
    return { v: av + bv, s };
  }

  function decSub(a, b) {
    const [av, bv, s] = decAlign(a, b);
    return { v: av - bv, s };
  }

  function decMul(a, b) {
    return { v: a.v * b.v, s: a.s + b.s };
  }

  function decMax(a, b) {
    return decCmp(a, b) >= 0 ? a : b;
  }

  function decToString(d) {
    const neg = d.v < ZERO_BI;
    const absStr = (neg ? -d.v : d.v).toString();
    if (d.s === 0) return (neg ? "-" : "") + absStr;
    if (absStr.length <= d.s) {
      return (neg ? "-" : "") + "0." + "0".repeat(d.s - absStr.length) + absStr;
    }
    const splitIdx = absStr.length - d.s;
    return (neg ? "-" : "") + absStr.slice(0, splitIdx) + "." + absStr.slice(splitIdx);
  }

  function decToNumber(d) {
    return Number(decToString(d));
  }

  function decFloorInt(d) {
    if (d.s === 0) return d.v;
    const denom = pow10(d.s);
    let q = d.v / denom;
    const r = d.v % denom;
    if (r < ZERO_BI) q -= ONE_BI;
    return q;
  }

  function decCeilInt(d) {
    if (d.s === 0) return d.v;
    const denom = pow10(d.s);
    let q = d.v / denom;
    const r = d.v % denom;
    if (r > ZERO_BI) q += ONE_BI;
    return q;
  }

  function decRoundHalfUpInt(d) {
    if (d.s === 0) return d.v;
    const denom = pow10(d.s);
    const half = denom / 2n;
    const neg = d.v < ZERO_BI;
    const absV = neg ? -d.v : d.v;
    let q = absV / denom;
    const r = absV % denom;
    if (r >= half) q += ONE_BI;
    return neg ? -q : q;
  }

  function decDivIntMode(numDec, denDec, mode) {
    // Exact integer rounding of numDec / denDec (denDec > 0).
    const [nv, dv] = decAlign(numDec, denDec);
    if (dv <= ZERO_BI) throw new RangeError("Division by non-positive decimal");
    const neg = nv < ZERO_BI;
    const absN = neg ? -nv : nv;
    const q = absN / dv;
    const r = absN % dv;

    if (mode === "down") {
      if (!neg) return q;
      return r === ZERO_BI ? -q : -(q + ONE_BI);
    }
    if (mode === "up") {
      if (neg) return -q;
      return r === ZERO_BI ? q : q + ONE_BI;
    }
    // ROUND_HALF_UP (matches Python Decimal.ROUND_HALF_UP: ties away from zero)
    const rounded = r * 2n >= dv ? q + ONE_BI : q;
    return neg ? -rounded : rounded;
  }

  // ---------------------------------------------------------------------------
  // Official 2026 HKEX Statutory Fee Constants & Spread Tables
  // ---------------------------------------------------------------------------
  const DEC_STAMP_DUTY_RATE = parseDecimalString("0.001");       // 0.10% per side, ceil to 1 HKD
  const DEC_TRADING_FEE_RATE = parseDecimalString("0.0000565");  // 0.00565% per side
  const DEC_SFC_LEVY_RATE = parseDecimalString("0.000027");      // 0.0027% per side
  const DEC_AFRC_LEVY_RATE = parseDecimalString("0.0000015");    // 0.00015% per side
  const DEC_CCASS_SSF_RATE = parseDecimalString("0.000042");     // 0.0042% flat (no min/max)

  const DEC_STATUTORY_ONE_WAY_RATE = [
    DEC_STAMP_DUTY_RATE,
    DEC_TRADING_FEE_RATE,
    DEC_SFC_LEVY_RATE,
    DEC_AFRC_LEVY_RATE,
    DEC_CCASS_SSF_RATE,
  ].reduce(decAdd, decFromInt(0));
  const DEC_STATUTORY_ROUND_TRIP_RATE = decMul(DEC_STATUTORY_ONE_WAY_RATE, decFromInt(2));

  const DEC_FUTU_COMMISSION_RATE = decFromInt(0);
  const DEC_FUTU_PLATFORM_FEE_HKD = decFromInt(15);
  const DEC_IBKR_COMMISSION_RATE = parseDecimalString("0.0008");
  const DEC_IBKR_MIN_COMMISSION_HKD = decFromInt(18);
  const DEC_ZERO = decFromInt(0);
  const DEC_ONE = decFromInt(1);
  const DEC_FLOAT_STAMP_ULP_REL_TOL = parseDecimalString("1e-12");

  const DEC_HKEX_MIN_PRICE_HKD = parseDecimalString("0.01");
  const DEC_HKEX_MAX_PUBLISHED_PRICE_HKD = parseDecimalString("9995.00");

  // Phase 2 (effective 3 Aug 2026) — exact match to scripts/hkex_backtest/microstructure.py
  const SPREAD_BANDS_PHASE_2 = [
    [parseDecimalString("0.25"), parseDecimalString("0.001")],
    [parseDecimalString("10.00"), parseDecimalString("0.005")],
    [parseDecimalString("20.00"), parseDecimalString("0.01")],
    [parseDecimalString("50.00"), parseDecimalString("0.02")],
    [parseDecimalString("100.00"), parseDecimalString("0.05")],
    [parseDecimalString("200.00"), parseDecimalString("0.10")],
    [parseDecimalString("500.00"), parseDecimalString("0.20")],
    [parseDecimalString("1000.00"), parseDecimalString("0.50")],
    [parseDecimalString("2000.00"), parseDecimalString("1.0")],
    [parseDecimalString("5000.00"), parseDecimalString("2.0")],
  ];

  // Phase 1 (effective 4 Aug 2025 – 2 Aug 2026): 0.50-10.00 was 0.01; 10-20 reduced to 0.01; 20-50 reduced to 0.02
  const SPREAD_BANDS_PHASE_1 = [
    [parseDecimalString("0.25"), parseDecimalString("0.001")],
    [parseDecimalString("0.50"), parseDecimalString("0.005")],
    [parseDecimalString("10.00"), parseDecimalString("0.01")],
    [parseDecimalString("20.00"), parseDecimalString("0.01")],
    [parseDecimalString("50.00"), parseDecimalString("0.02")],
    [parseDecimalString("100.00"), parseDecimalString("0.05")],
    [parseDecimalString("200.00"), parseDecimalString("0.10")],
    [parseDecimalString("500.00"), parseDecimalString("0.20")],
    [parseDecimalString("1000.00"), parseDecimalString("0.50")],
    [parseDecimalString("2000.00"), parseDecimalString("1.0")],
    [parseDecimalString("5000.00"), parseDecimalString("2.0")],
  ];

  const TOP_SPREAD_TICK = parseDecimalString("5.0");

  // Public numeric constants
  const STAMP_DUTY_RATE = decToNumber(DEC_STAMP_DUTY_RATE);
  const TRADING_FEE_RATE = decToNumber(DEC_TRADING_FEE_RATE);
  const SFC_LEVY_RATE = decToNumber(DEC_SFC_LEVY_RATE);
  const AFRC_LEVY_RATE = decToNumber(DEC_AFRC_LEVY_RATE);
  const CCASS_SSF_RATE = decToNumber(DEC_CCASS_SSF_RATE);
  const STATUTORY_ONE_WAY_RATE = decToNumber(DEC_STATUTORY_ONE_WAY_RATE);
  const STATUTORY_ROUND_TRIP_RATE = decToNumber(DEC_STATUTORY_ROUND_TRIP_RATE);
  const FUTU_COMMISSION_RATE = decToNumber(DEC_FUTU_COMMISSION_RATE);
  const FUTU_PLATFORM_FEE_HKD = decToNumber(DEC_FUTU_PLATFORM_FEE_HKD);
  const IBKR_COMMISSION_RATE = decToNumber(DEC_IBKR_COMMISSION_RATE);
  const IBKR_MIN_COMMISSION_HKD = decToNumber(DEC_IBKR_MIN_COMMISSION_HKD);
  const HKEX_MIN_PRICE_HKD = decToNumber(DEC_HKEX_MIN_PRICE_HKD);
  const HKEX_MAX_PUBLISHED_PRICE_HKD = decToNumber(DEC_HKEX_MAX_PUBLISHED_PRICE_HKD);

  function normalizeBroker(broker) {
    if (typeof broker !== "string") {
      throw new RangeError(`Unsupported broker: ${String(broker)}; expected 'futu' or 'ibkr'`);
    }
    const norm = broker.trim().toLowerCase();
    if (norm !== "futu" && norm !== "ibkr") {
      throw new RangeError(`Unsupported broker: ${String(broker)}; expected 'futu' or 'ibkr'`);
    }
    return norm;
  }

  function normalizePhase(phase) {
    const p = phase == null ? 2 : Number(phase);
    if (p !== 1 && p !== 2) {
      throw new RangeError(`Unsupported phase: ${String(phase)}; expected 1 or 2`);
    }
    return p;
  }

  function normalizeMode(mode) {
    if (typeof mode !== "string") {
      throw new RangeError(`mode must be 'nearest', 'down', or 'up'; got ${String(mode)}`);
    }
    const norm = mode.trim().toLowerCase();
    if (norm !== "nearest" && norm !== "down" && norm !== "up") {
      throw new RangeError(`mode must be 'nearest', 'down', or 'up'; got ${String(mode)}`);
    }
    return norm;
  }

  function getTickDecimal(priceDec, phase) {
    const bands = phase === 1 ? SPREAD_BANDS_PHASE_1 : SPREAD_BANDS_PHASE_2;
    for (let i = 0; i < bands.length; i += 1) {
      if (decCmp(priceDec, bands[i][0]) <= 0) {
        return bands[i][1];
      }
    }
    return TOP_SPREAD_TICK;
  }

  function snapToTickDecimal(priceDec, modeNorm, phase) {
    if (decCmp(priceDec, DEC_HKEX_MIN_PRICE_HKD) < 0) {
      return DEC_HKEX_MIN_PRICE_HKD;
    }
    const tick = getTickDecimal(priceDec, phase);
    const ticks = decDivIntMode(priceDec, tick, modeNorm);
    const snapped = decMul({ v: ticks, s: 0 }, tick);
    if (decCmp(snapped, DEC_HKEX_MIN_PRICE_HKD) < 0) {
      return DEC_HKEX_MIN_PRICE_HKD;
    }
    return snapped;
  }

  function calcStampDutyDecimal(notionalDec, isFloat, stampDutyExempt) {
    if (stampDutyExempt) return DEC_ZERO;
    let rawStamp = decMul(notionalDec, DEC_STAMP_DUTY_RATE);
    if (isFloat) {
      const nearestIntBI = decRoundHalfUpInt(rawStamp);
      const nearestInt = { v: nearestIntBI, s: 0 };
      if (decCmp(nearestInt, DEC_ONE) >= 0 && decCmp(rawStamp, nearestInt) > 0) {
        const diff = decSub(rawStamp, nearestInt);
        const tol = decMul(DEC_FLOAT_STAMP_ULP_REL_TOL, nearestInt);
        if (decCmp(diff, tol) <= 0) {
          rawStamp = nearestInt;
        }
      }
    }
    return { v: decCeilInt(rawStamp), s: 0 };
  }

  function calcTradeFeesDecimal(notionalDec, brokerNorm, isFloat, stampDutyExempt) {
    const stampDuty = calcStampDutyDecimal(notionalDec, isFloat, stampDutyExempt);
    const tradingFee = decMul(notionalDec, DEC_TRADING_FEE_RATE);
    const sfcLevy = decMul(notionalDec, DEC_SFC_LEVY_RATE);
    const afrcLevy = decMul(notionalDec, DEC_AFRC_LEVY_RATE);
    const ccassSsf = decMul(notionalDec, DEC_CCASS_SSF_RATE);
    const statutoryTotal = [stampDuty, tradingFee, sfcLevy, afrcLevy, ccassSsf].reduce(decAdd, DEC_ZERO);

    let brokerCommission;
    let platformFee;
    if (brokerNorm === "futu") {
      brokerCommission = decMul(notionalDec, DEC_FUTU_COMMISSION_RATE);
      platformFee = DEC_FUTU_PLATFORM_FEE_HKD;
    } else {
      brokerCommission = decMax(DEC_IBKR_MIN_COMMISSION_HKD, decMul(notionalDec, DEC_IBKR_COMMISSION_RATE));
      platformFee = DEC_ZERO;
    }

    const brokerTotal = decAdd(brokerCommission, platformFee);
    const totalOneWay = decAdd(statutoryTotal, brokerTotal);
    const estimatedRoundTrip = decMul(totalOneWay, decFromInt(2));
    const notionalNum = decToNumber(notionalDec);
    const totalOneWayNum = decToNumber(totalOneWay);
    const roundTripNum = decToNumber(estimatedRoundTrip);

    return {
      notionalDec,
      stampDuty,
      tradingFee,
      sfcLevy,
      afrcLevy,
      ccassSsf,
      statutoryTotal,
      brokerCommission,
      platformFee,
      brokerTotal,
      totalOneWay,
      estimatedRoundTrip,
      effectiveOneWayRate: notionalNum > 0 ? totalOneWayNum / notionalNum : 0,
      effectiveRoundTripRate: notionalNum > 0 ? roundTripNum / notionalNum : 0,
    };
  }

  // ---------------------------------------------------------------------------
  // Public API Functions
  // ---------------------------------------------------------------------------

  function getTickSize2026(price, phase = 2) {
    const p = normalizePhase(phase);
    const priceDec = decFromCleanPrice(price, "price");
    return decToNumber(getTickDecimal(priceDec, p));
  }

  function snapToTick2026(price, mode = "nearest", phase = 2) {
    const p = normalizePhase(phase);
    const modeNorm = normalizeMode(mode);
    const priceDec = decFromCleanPrice(price, "price");
    return decToNumber(snapToTickDecimal(priceDec, modeNorm, p));
  }

  function calcHkexTradeFees(grossHkd, broker = "futu", options = {}) {
    const { d: notionalDec, isFloat } = decFromExactPositive(grossHkd, "grossHkd");
    const brokerNorm = normalizeBroker(broker);
    const stampDutyExempt = Boolean(options && options.stampDutyExempt);
    const f = calcTradeFeesDecimal(notionalDec, brokerNorm, isFloat, stampDutyExempt);
    const notionalNum = decToNumber(f.notionalDec);
    const totalOneWayNum = decToNumber(f.totalOneWay);
    const roundTripNum = decToNumber(f.estimatedRoundTrip);
    return {
      broker: brokerNorm,
      grossHkd: notionalNum,
      notionalHkd: notionalNum,
      stampDuty: decToNumber(f.stampDuty),
      tradingFee: decToNumber(f.tradingFee),
      sfcLevy: decToNumber(f.sfcLevy),
      afrcLevy: decToNumber(f.afrcLevy),
      ccassSsf: decToNumber(f.ccassSsf),
      statutoryTotal: decToNumber(f.statutoryTotal),
      brokerCommission: decToNumber(f.brokerCommission),
      platformFee: decToNumber(f.platformFee),
      brokerTotal: decToNumber(f.brokerTotal),
      totalOneWayHkd: totalOneWayNum,
      effectiveOneWayRate: f.effectiveOneWayRate,
      estimatedRoundTripHkd: roundTripNum,
      effectiveRoundTripRate: f.effectiveRoundTripRate,
      stampDutyExempt,
    };
  }

  function calcBoardLotSizing(
    entryPrice,
    stopPrice,
    lotSize,
    capitalHkd,
    riskPct,
    broker = "futu",
    options = {}
  ) {
    const opts = options || {};
    const phase = normalizePhase(opts.phase);
    const snapTicks = opts.snapTicks !== false;
    const stampDutyExempt = Boolean(opts.stampDutyExempt);
    const brokerNorm = normalizeBroker(broker);

    const { d: budgetDec } = decFromExactPositive(capitalHkd, "capitalHkd");
    const { d: riskPctDec } = decFromExactPositive(riskPct, "riskPct");
    if (decCmp(riskPctDec, DEC_ONE) > 0) {
      throw new RangeError(`riskPct must be in (0, 1.0], got ${String(riskPct)}`);
    }

    const rawEntryDec = decFromCleanPrice(entryPrice, "entryPrice");
    const rawStopDec = decFromCleanPrice(stopPrice, "stopPrice");
    if (decCmp(rawEntryDec, rawStopDec) <= 0) {
      throw new RangeError(
        `entryPrice must be strictly greater than stopPrice, got entry=${String(entryPrice)}, stop=${String(stopPrice)}`
      );
    }

    if (typeof lotSize !== "number" || !Number.isInteger(lotSize) || lotSize <= 0) {
      throw new RangeError(`lotSize must be a positive integer, got ${String(lotSize)}`);
    }

    let entryDec;
    let stopDec;
    if (snapTicks) {
      entryDec = snapToTickDecimal(rawEntryDec, "nearest", phase);
      stopDec = snapToTickDecimal(rawStopDec, "down", phase);
      if (decCmp(entryDec, stopDec) <= 0) {
        entryDec = snapToTickDecimal(rawEntryDec, "up", phase);
        if (decCmp(entryDec, stopDec) <= 0) {
          throw new RangeError("entryPrice and stopPrice collapse to the same HKEX tick after snapping");
        }
      }
    } else {
      entryDec = rawEntryDec;
      stopDec = rawStopDec;
    }

    const riskPerShareDec = decSub(entryDec, stopDec);
    const lotDec = decFromInt(lotSize);
    const oneLotCostDec = decMul(entryDec, lotDec);
    const oneLotRiskDec = decMul(riskPerShareDec, lotDec);
    const riskBudgetDec = decMul(budgetDec, riskPctDec);

    const lotsByRiskBI = decDivIntMode(riskBudgetDec, oneLotRiskDec, "down");
    const lotsByRisk = Number(lotsByRiskBI < ZERO_BI ? ZERO_BI : lotsByRiskBI);

    // Exact binary search for max integer lots affordable including one-way entry fees.
    let lo = ZERO_BI;
    let hi = decDivIntMode(budgetDec, oneLotCostDec, "down");
    if (hi < ZERO_BI) hi = ZERO_BI;
    while (lo < hi) {
      const mid = (lo + hi + ONE_BI) / 2n;
      const notionalMid = decMul({ v: mid, s: 0 }, oneLotCostDec);
      const feesMid = calcTradeFeesDecimal(notionalMid, brokerNorm, false, stampDutyExempt);
      if (decCmp(decAdd(notionalMid, feesMid.totalOneWay), budgetDec) <= 0) {
        lo = mid;
      } else {
        hi = mid - ONE_BI;
      }
    }
    const lotsByCapital = Number(lo);
    const lots = Math.min(lotsByRisk, lotsByCapital);
    const shares = lots * lotSize;

    let limitingConstraint;
    if (lotsByRisk === 0 && lotsByCapital === 0) limitingConstraint = "zero_both";
    else if (lotsByRisk === 0) limitingConstraint = "zero_risk";
    else if (lotsByCapital === 0) limitingConstraint = "zero_capital";
    else if (lotsByRisk <= lotsByCapital) limitingConstraint = "risk";
    else limitingConstraint = "capital";

    let entryNotionalDec = DEC_ZERO;
    let entryFeesDec = DEC_ZERO;
    let totalEntryCashDec = DEC_ZERO;
    let totalRiskDec = DEC_ZERO;
    let rtFeesDec = DEC_ZERO;
    let totalRiskInclFeesDec = DEC_ZERO;
    let feeBreakdown;

    if (lots === 0) {
      feeBreakdown = {
        broker: brokerNorm,
        grossHkd: 0,
        notionalHkd: 0,
        stampDuty: 0,
        tradingFee: 0,
        sfcLevy: 0,
        afrcLevy: 0,
        ccassSsf: 0,
        statutoryTotal: 0,
        brokerCommission: 0,
        platformFee: 0,
        brokerTotal: 0,
        totalOneWayHkd: 0,
        effectiveOneWayRate: 0,
        estimatedRoundTripHkd: 0,
        effectiveRoundTripRate: 0,
        stampDutyExempt,
      };
    } else {
      entryNotionalDec = decMul(decFromInt(shares), entryDec);
      const f = calcTradeFeesDecimal(entryNotionalDec, brokerNorm, false, stampDutyExempt);
      entryFeesDec = f.totalOneWay;
      rtFeesDec = f.estimatedRoundTrip;
      totalEntryCashDec = decAdd(entryNotionalDec, entryFeesDec);
      totalRiskDec = decMul(decFromInt(shares), riskPerShareDec);
      totalRiskInclFeesDec = decAdd(totalRiskDec, rtFeesDec);
      feeBreakdown = {
        broker: brokerNorm,
        grossHkd: decToNumber(entryNotionalDec),
        notionalHkd: decToNumber(entryNotionalDec),
        stampDuty: decToNumber(f.stampDuty),
        tradingFee: decToNumber(f.tradingFee),
        sfcLevy: decToNumber(f.sfcLevy),
        afrcLevy: decToNumber(f.afrcLevy),
        ccassSsf: decToNumber(f.ccassSsf),
        statutoryTotal: decToNumber(f.statutoryTotal),
        brokerCommission: decToNumber(f.brokerCommission),
        platformFee: decToNumber(f.platformFee),
        brokerTotal: decToNumber(f.brokerTotal),
        totalOneWayHkd: decToNumber(f.totalOneWay),
        effectiveOneWayRate: f.effectiveOneWayRate,
        estimatedRoundTripHkd: decToNumber(f.estimatedRoundTrip),
        effectiveRoundTripRate: f.effectiveRoundTripRate,
        stampDutyExempt,
      };
    }

    const t1Raw = decAdd(entryDec, riskPerShareDec);
    const t2Raw = decAdd(entryDec, decMul(decFromInt(2), riskPerShareDec));
    const t3Raw = decAdd(entryDec, decMul(decFromInt(3), riskPerShareDec));
    const target1rDec = snapTicks ? snapToTickDecimal(t1Raw, "nearest", phase) : t1Raw;
    const target2rDec = snapTicks ? snapToTickDecimal(t2Raw, "nearest", phase) : t2Raw;
    const target3rDec = snapTicks ? snapToTickDecimal(t3Raw, "nearest", phase) : t3Raw;

    return {
      broker: brokerNorm,
      phase,
      lots,
      shares,
      lotSize,
      entryPrice: decToNumber(entryDec),
      stopPrice: decToNumber(stopDec),
      riskPerShareHkd: decToNumber(riskPerShareDec),
      oneLotCostHkd: decToNumber(oneLotCostDec),
      oneLotRiskHkd: decToNumber(oneLotRiskDec),
      riskBudgetHkd: decToNumber(riskBudgetDec),
      lotsByRisk,
      lotsByCapital,
      limitingConstraint,
      entryNotionalHkd: decToNumber(entryNotionalDec),
      entryFeesHkd: decToNumber(entryFeesDec),
      totalEntryCashHkd: decToNumber(totalEntryCashDec),
      totalRiskHkd: decToNumber(totalRiskDec),
      estimatedRoundTripFeesHkd: decToNumber(rtFeesDec),
      totalRiskInclFeesHkd: decToNumber(totalRiskInclFeesDec),
      target1rPrice: decToNumber(target1rDec),
      target2rPrice: decToNumber(target2rDec),
      target3rPrice: decToNumber(target3rDec),
      feeBreakdown,
    };
  }

  function formatHkdPrice(price, opts = {}) {
    if (price == null || typeof price !== "number" || !Number.isFinite(price)) {
      return "—";
    }
    const absP = Math.abs(price);
    const decimals = absP < 1 ? 4 : (absP <= 10 ? 3 : 2);
    const numStr = price.toFixed(decimals);
    if (opts.showUnit === false) return numStr;
    if (opts.style === "code" || opts.unit === "HKD") return `HKD ${numStr}`;
    return `${numStr} 港元`;
  }

  function formatHkdAmount(amount, decimals = 2) {
    if (amount == null || typeof amount !== "number" || !Number.isFinite(amount)) {
      return "—";
    }
    return (
      amount.toLocaleString("en-HK", {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
      }) + " 港元"
    );
  }

  function normalizeCode5(raw) {
    const cleaned = String(raw || "")
      .trim()
      .toUpperCase()
      .replace(/\.HK$/, "")
      .replace(/^HK/, "");
    const digits = cleaned.replace(/\D/g, "");
    if (!digits) return "00000";
    return digits.padStart(5, "0").slice(-5);
  }

  function isSafeHref(url) {
    if (typeof url !== "string" || !url.trim()) return false;
    const u = url.trim();
    return /^https?:\/\//i.test(u) || /^\.\.\//.test(u) || /^\.\//.test(u) || /^\/(?!\/)/.test(u);
  }

  function safeModelHref(raw) {
    if (typeof raw !== "string") return null;
    const u = raw.trim();
    if (!u) return null;
    if (/^(\.\.\/models\/|\.\/models\/)[A-Za-z0-9_./-]+$/.test(u)) {
      const rest = u.replace(/^(\.\.\/models\/|\.\/models\/)/, "");
      if (rest.includes("..")) return null;
      return u;
    }
    if (/^https:\/\/[A-Za-z0-9.-]+\//.test(u)) {
      return u;
    }
    return null;
  }

  function buildDeepLinks(stock) {
    const s = stock || {};
    const code5 = normalizeCode5(s.code || s.id || "");
    const numCode = parseInt(code5, 10) || 0;
    const links = {
      code5,
      futu: `https://www.futunn.com/stock/${code5}-HK`,
      moomoo: `https://www.moomoo.com/stock/${code5}-HK`,
      aastocks: `https://www.aastocks.com/tc/stocks/quote/quick-quote.aspx?symbol=${code5}`,
      tradingview: `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(`HKEX:${numCode}`)}`,
      rsiDivergence: `../rsi-divergence/index.html?code=${code5}`,
      modelLink: null,
    };
    const safeLink = safeModelHref(s.modelLink);
    if (safeLink) {
      links.modelLink = safeLink;
    }
    return links;
  }

  // ---------------------------------------------------------------------------
  // Interactive Trade Execution Card Renderer
  // ---------------------------------------------------------------------------
  function escHtml(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtPct(ratio, dp = 4) {
    if (ratio == null || !Number.isFinite(ratio)) return "—";
    return `${(ratio * 100).toFixed(dp)}%`;
  }

  function constraintLabel(key) {
    switch (key) {
      case "risk":
        return "受風險上限約束";
      case "capital":
        return "受含費用本金約束";
      case "zero_risk":
        return "不足一手（單手風險超過上限）";
      case "zero_capital":
        return "不足一手（本金連費用不足）";
      case "zero_both":
        return "不足一手（風險及本金均不足）";
      default:
        return "—";
    }
  }

  function renderTradeCard(containerEl, stock, options = {}) {
    if (!containerEl) return null;
    const s = stock || {};
    const code5 = normalizeCode5(s.code || s.id || "");
    const rawClose = Number(s.rawClose ?? s.close ?? 0);
    const hasPrice = Number.isFinite(rawClose) && rawClose > 0;
    const lotSize = Number.isInteger(Number(s.lot)) && Number(s.lot) > 0 ? Number(s.lot) : 100;
    const atrVal = Number(s.atr14);
    const hasAtr = Number.isFinite(atrVal) && atrVal > 0;

    const state = {
      capitalHkd: Number(options.capitalHkd) > 0 ? Number(options.capitalHkd) : 100000,
      riskPctPercent: Number(options.riskPctPercent) > 0 ? Number(options.riskPctPercent) : 1,
      broker: options.broker === "ibkr" ? "ibkr" : "futu",
      phase: options.phase === 1 ? 1 : 2,
      stampDutyExempt: Boolean(options.stampDutyExempt),
      customEntry: null,
      customStop: null,
    };

    const links = buildDeepLinks(s);

    function computeDefaultLevels(phase) {
      if (!hasPrice) return { entry: 0, stop: 0 };
      const baseEntry =
        Number(s.suggestedEntry) > 0
          ? snapToTick2026(Number(s.suggestedEntry), "nearest", phase)
          : snapToTick2026(rawClose, "nearest", phase);
      let baseStop;
      if (Number(s.atrStop) > 0 && Number(s.atrStop) < baseEntry) {
        baseStop = snapToTick2026(Number(s.atrStop), "down", phase);
      } else {
        const rawStop = hasAtr ? Math.max(0.01, baseEntry - 2.0 * atrVal) : Math.max(0.01, baseEntry * 0.92);
        baseStop = snapToTick2026(rawStop, "down", phase);
      }
      if (baseStop >= baseEntry) {
        const tick = getTickSize2026(baseEntry, phase);
        baseStop = Math.max(0.01, snapToTick2026(Math.max(0.01, baseEntry - tick), "down", phase));
      }
      return { entry: baseEntry, stop: baseStop };
    }

    const antiChase =
      Boolean(s.antiChaseFlag) ||
      (s.distFromTriggerAtr != null && Number.isFinite(Number(s.distFromTriggerAtr)) && Number(s.distFromTriggerAtr) > 1.5);
    const distAtrText =
      s.distFromTriggerAtr != null && Number.isFinite(Number(s.distFromTriggerAtr))
        ? `${Number(s.distFromTriggerAtr).toFixed(2)}×ATR`
        : null;

    containerEl.innerHTML = `
      <section class="hkex-tc-card" aria-label="個股交易執行卡 ${escHtml(code5)}">
        <div class="hkex-tc-head">
          <div class="hkex-tc-title-wrap">
            <h3 class="hkex-tc-title">${escHtml(code5)}.HK ${escHtml(s.name || "")}</h3>
            <div class="hkex-tc-subtitle" data-tc="price-meta"></div>
          </div>
          <div class="hkex-tc-badges">
            ${
              antiChase
                ? `<span class="hkex-tc-badge hkex-tc-badge-warn">防追高警戒${distAtrText ? `（+${escHtml(distAtrText)}）` : ""}</span>`
                : `<span class="hkex-tc-badge hkex-tc-badge-ok">可執行區間${distAtrText ? `（${escHtml(distAtrText)}）` : ""}</span>`
            }
            <span class="hkex-tc-badge hkex-tc-badge-neutral" data-tc="tick-badge"></span>
          </div>
        </div>

        <div class="hkex-tc-controls" role="group" aria-label="倉位與券商參數">
          <label class="hkex-tc-field">
            <span>總本金（港元）</span>
            <input type="number" inputmode="decimal" min="1000" step="1000" data-tc-in="capital" value="${escHtml(state.capitalHkd)}" />
          </label>
          <label class="hkex-tc-field">
            <span>單筆最大風險（%）</span>
            <input type="number" inputmode="decimal" min="0.1" max="20" step="0.25" data-tc-in="risk" value="${escHtml(state.riskPctPercent)}" />
          </label>
          <label class="hkex-tc-field">
            <span>券商費率</span>
            <select data-tc-in="broker">
              <option value="futu"${state.broker === "futu" ? " selected" : ""}>富途香港（0% 佣＋15 港元平台費）</option>
              <option value="ibkr"${state.broker === "ibkr" ? " selected" : ""}>IBKR（0.08% 佣，最低 18 港元）</option>
            </select>
          </label>
          <label class="hkex-tc-field">
            <span>港交所最小價位表</span>
            <select data-tc-in="phase">
              <option value="2"${state.phase === 2 ? " selected" : ""}>Phase 2（2026-08 起現行）</option>
              <option value="1"${state.phase === 1 ? " selected" : ""}>Phase 1（2025-08 至 2026-08）</option>
            </select>
          </label>
          <label class="hkex-tc-field">
            <span>建議入場價（港元）</span>
            <input type="number" inputmode="decimal" min="0.01" step="0.001" data-tc-in="entry" />
          </label>
          <label class="hkex-tc-field">
            <span>ATR 止損價（港元）</span>
            <input type="number" inputmode="decimal" min="0.01" step="0.001" data-tc-in="stop" />
          </label>
        </div>

        <div class="hkex-tc-subcontrols">
          <label class="hkex-tc-check">
            <input type="checkbox" data-tc-in="exempt"${state.stampDutyExempt ? " checked" : ""} />
            <span>豁免印花稅（適用於指定 ETF）</span>
          </label>
          <button type="button" class="hkex-tc-btn-reset" data-tc-action="reset">重設預設價位</button>
        </div>

        <div class="hkex-tc-error" data-tc="error" role="alert" hidden></div>

        <div class="hkex-tc-levels" data-tc="levels"></div>
        <div class="hkex-tc-sizing" data-tc="sizing"></div>
        <div class="hkex-tc-fees" data-tc="fees"></div>

        <div class="hkex-tc-links" role="group" aria-label="外部行情與模型連結">
          <a class="hkex-tc-link" href="${escHtml(links.futu)}" target="_blank" rel="noopener noreferrer">富途牛牛 ↗</a>
          <a class="hkex-tc-link" href="${escHtml(links.moomoo)}" target="_blank" rel="noopener noreferrer">moomoo ↗</a>
          <a class="hkex-tc-link" href="${escHtml(links.aastocks)}" target="_blank" rel="noopener noreferrer">AAStocks ↗</a>
          <a class="hkex-tc-link" href="${escHtml(links.tradingview)}" target="_blank" rel="noopener noreferrer">TradingView ↗</a>
          <a class="hkex-tc-link hkex-tc-link-internal" href="${escHtml(links.rsiDivergence)}">RSI 背馳詳圖 →</a>
          ${
            links.modelLink
              ? `<a class="hkex-tc-link hkex-tc-link-model" href="${escHtml(links.modelLink)}">站內估值模型 →</a>`
              : ""
          }
        </div>
      </section>
    `;

    const elCapital = containerEl.querySelector('[data-tc-in="capital"]');
    const elRisk = containerEl.querySelector('[data-tc-in="risk"]');
    const elBroker = containerEl.querySelector('[data-tc-in="broker"]');
    const elPhase = containerEl.querySelector('[data-tc-in="phase"]');
    const elEntry = containerEl.querySelector('[data-tc-in="entry"]');
    const elStop = containerEl.querySelector('[data-tc-in="stop"]');
    const elExempt = containerEl.querySelector('[data-tc-in="exempt"]');
    const elReset = containerEl.querySelector('[data-tc-action="reset"]');
    const elPriceMeta = containerEl.querySelector('[data-tc="price-meta"]');
    const elTickBadge = containerEl.querySelector('[data-tc="tick-badge"]');
    const elError = containerEl.querySelector('[data-tc="error"]');
    const elLevels = containerEl.querySelector('[data-tc="levels"]');
    const elSizing = containerEl.querySelector('[data-tc="sizing"]');
    const elFees = containerEl.querySelector('[data-tc="fees"]');

    function syncDefaultInputs() {
      const defaults = computeDefaultLevels(state.phase);
      if (defaults.entry > 0) {
        elEntry.value = defaults.entry < 1 ? defaults.entry.toFixed(4) : (defaults.entry <= 10 ? defaults.entry.toFixed(3) : defaults.entry.toFixed(2));
        elEntry.step = String(getTickSize2026(defaults.entry, state.phase));
      }
      if (defaults.stop > 0) {
        elStop.value = defaults.stop < 1 ? defaults.stop.toFixed(4) : (defaults.stop <= 10 ? defaults.stop.toFixed(3) : defaults.stop.toFixed(2));
        elStop.step = String(getTickSize2026(defaults.stop, state.phase));
      }
    }

    function update() {
      const errorMsg = (msg) => {
        elError.textContent = msg;
        elError.hidden = !msg;
      };

      if (!hasPrice) {
        elPriceMeta.textContent = "未取得有效最新股價";
        elTickBadge.textContent = "價差 —";
        errorMsg("缺少有效股價，暫無法執行手數與費用試算。");
        elLevels.innerHTML = "";
        elSizing.innerHTML = "";
        elFees.innerHTML = "";
        return null;
      }

      const tickAtClose = getTickSize2026(rawClose, state.phase);
      const tickPct = (tickAtClose / rawClose) * 100;
      const dpTick = tickAtClose < 0.01 ? 3 : 2;
      elPriceMeta.textContent = `現價 ${formatHkdPrice(rawClose)} · 每手 ${lotSize.toLocaleString("en-HK")} 股 · 最低入場 ${formatHkdAmount(rawClose * lotSize, rawClose * lotSize < 100 ? 2 : 0)}${hasAtr ? ` · ATR(14) ${formatHkdPrice(atrVal)}` : ""}`;
      elTickBadge.textContent = `1 格 ${tickAtClose.toFixed(dpTick)} 港元（${tickPct.toFixed(2)}%）`;
      elTickBadge.classList.toggle("hkex-tc-badge-warn", tickPct >= 0.5);

      const cap = Number(elCapital.value);
      const riskPctNum = Number(elRisk.value);
      const entryVal = Number(elEntry.value);
      const stopVal = Number(elStop.value);
      state.capitalHkd = cap;
      state.riskPctPercent = riskPctNum;
      state.broker = elBroker.value === "ibkr" ? "ibkr" : "futu";
      state.phase = Number(elPhase.value) === 1 ? 1 : 2;
      state.stampDutyExempt = Boolean(elExempt.checked);

      if (!Number.isFinite(cap) || cap <= 0) {
        errorMsg("請輸入大於 0 的總本金（港元）。");
        return null;
      }
      if (!Number.isFinite(riskPctNum) || riskPctNum <= 0 || riskPctNum > 100) {
        errorMsg("單筆最大風險比例須介乎 0.1% 至 100%。");
        return null;
      }
      if (!Number.isFinite(entryVal) || entryVal <= 0 || !Number.isFinite(stopVal) || stopVal <= 0) {
        errorMsg("入場價與止損價均須大於 0 港元。");
        return null;
      }
      if (entryVal <= stopVal) {
        errorMsg("做多設定中，建議入場價必須高於止損價。");
        return null;
      }

      let sizing;
      try {
        sizing = calcBoardLotSizing(
          entryVal,
          stopVal,
          lotSize,
          cap,
          riskPctNum / 100,
          state.broker,
          { phase: state.phase, snapTicks: true, stampDutyExempt: state.stampDutyExempt }
        );
      } catch (err) {
        errorMsg(err && err.message ? `計算錯誤：${err.message}` : "參數無效，請檢查入場價與止損價。");
        return null;
      }

      errorMsg("");
      const reward1R = sizing.target1rPrice;
      const reward2R = sizing.target2rPrice;
      const reward3R = sizing.target3rPrice;
      const riskPctOfEntry = sizing.entryPrice > 0 ? (sizing.riskPerShareHkd / sizing.entryPrice) * 100 : 0;

      elLevels.innerHTML = `
        <div class="hkex-tc-grid">
          <div class="hkex-tc-kpi">
            <span class="hkex-tc-label">對齊入場價（Phase ${state.phase}）</span>
            <strong class="hkex-tc-val">${escHtml(formatHkdPrice(sizing.entryPrice))}</strong>
          </div>
          <div class="hkex-tc-kpi">
            <span class="hkex-tc-label">止損價（-${riskPctOfEntry.toFixed(2)}%）</span>
            <strong class="hkex-tc-val hkex-tc-down">${escHtml(formatHkdPrice(sizing.stopPrice))}</strong>
          </div>
          <div class="hkex-tc-kpi">
            <span class="hkex-tc-label">1R 目標價</span>
            <strong class="hkex-tc-val hkex-tc-up">${escHtml(formatHkdPrice(reward1R))}</strong>
          </div>
          <div class="hkex-tc-kpi">
            <span class="hkex-tc-label">2R 目標價</span>
            <strong class="hkex-tc-val hkex-tc-up">${escHtml(formatHkdPrice(reward2R))}</strong>
          </div>
          <div class="hkex-tc-kpi">
            <span class="hkex-tc-label">3R 目標價</span>
            <strong class="hkex-tc-val hkex-tc-up">${escHtml(formatHkdPrice(reward3R))}</strong>
          </div>
        </div>
      `;

      elSizing.innerHTML = `
        <div class="hkex-tc-sizing-box">
          <div class="hkex-tc-sizing-head">
            <span>建議倉位（整數手數）</span>
            <span class="hkex-tc-pill">${escHtml(constraintLabel(sizing.limitingConstraint))}</span>
          </div>
          <div class="hkex-tc-grid">
            <div class="hkex-tc-kpi">
              <span class="hkex-tc-label">可買入手數／股數</span>
              <strong class="hkex-tc-val">${sizing.lots.toLocaleString("en-HK")} 手（${sizing.shares.toLocaleString("en-HK")} 股）</strong>
            </div>
            <div class="hkex-tc-kpi">
              <span class="hkex-tc-label">買入金額（不含費）</span>
              <strong class="hkex-tc-val">${escHtml(formatHkdAmount(sizing.entryNotionalHkd, 2))}</strong>
            </div>
            <div class="hkex-tc-kpi">
              <span class="hkex-tc-label">含買入費總現金</span>
              <strong class="hkex-tc-val">${escHtml(formatHkdAmount(sizing.totalEntryCashHkd, 2))}</strong>
            </div>
            <div class="hkex-tc-kpi">
              <span class="hkex-tc-label">風險預算（上限）</span>
              <strong class="hkex-tc-val">${escHtml(formatHkdAmount(sizing.riskBudgetHkd, 2))}</strong>
            </div>
            <div class="hkex-tc-kpi">
              <span class="hkex-tc-label">實際價格風險</span>
              <strong class="hkex-tc-val">${escHtml(formatHkdAmount(sizing.totalRiskHkd, 2))}</strong>
            </div>
            <div class="hkex-tc-kpi">
              <span class="hkex-tc-label">含雙邊費用總風險</span>
              <strong class="hkex-tc-val hkex-tc-down">${escHtml(formatHkdAmount(sizing.totalRiskInclFeesHkd, 2))}</strong>
            </div>
          </div>
          <div class="hkex-tc-hint">
            單手本金 ${escHtml(formatHkdAmount(sizing.oneLotCostHkd, 2))} · 單手風險 ${escHtml(formatHkdAmount(sizing.oneLotRiskHkd, 2))} · 風險上限 ${sizing.lotsByRisk} 手 vs 本金上限 ${sizing.lotsByCapital} 手
          </div>
        </div>
      `;

      const f = sizing.feeBreakdown;
      const previewFees =
        sizing.lots > 0
          ? f
          : calcHkexTradeFees(sizing.oneLotCostHkd, state.broker, { stampDutyExempt: state.stampDutyExempt });
      const feeCaption =
        sizing.lots > 0
          ? `實際交易費用明細（按 ${sizing.shares.toLocaleString("en-HK")} 股 / ${formatHkdAmount(f.notionalHkd, 2)} 計算）`
          : `單手參考費用明細（按 1 手 / ${formatHkdAmount(previewFees.notionalHkd, 2)} 試算）`;

      elFees.innerHTML = `
        <table class="hkex-tc-fee-table" aria-label="2026 年港股交易費用明細">
          <caption>${escHtml(feeCaption)}</caption>
          <thead>
            <tr>
              <th>收費項目</th>
              <th>費率基準</th>
              <th class="num">單邊金額</th>
              <th class="num">雙邊預估</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>印花稅</td>
              <td>${state.stampDutyExempt ? "豁免（0.00%）" : "0.10%（向上取整至 1 港元）"}</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.stampDuty, 2))}</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.stampDuty * 2, 2))}</td>
            </tr>
            <tr>
              <td>港交所交易費</td>
              <td>0.00565%</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.tradingFee, 2))}</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.tradingFee * 2, 2))}</td>
            </tr>
            <tr>
              <td>證監會交易徵費</td>
              <td>0.0027%</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.sfcLevy, 2))}</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.sfcLevy * 2, 2))}</td>
            </tr>
            <tr>
              <td>會財局交易徵費</td>
              <td>0.00015%</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.afrcLevy, 2))}</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.afrcLevy * 2, 2))}</td>
            </tr>
            <tr>
              <td>股份交收費（CCASS）</td>
              <td>劃一 0.0042%（無上下限）</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.ccassSsf, 2))}</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.ccassSsf * 2, 2))}</td>
            </tr>
            <tr class="hkex-tc-subtotal">
              <td>法定費用小計</td>
              <td>${state.stampDutyExempt ? "理論 0.0127% 單邊" : "理論 0.1127% 單邊／0.2254% 雙邊"}</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.statutoryTotal, 2))}</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.statutoryTotal * 2, 2))}</td>
            </tr>
            <tr>
              <td>${state.broker === "futu" ? "富途平台費（佣金 0%）" : "IBKR 佣金（最低 18 港元）"}</td>
              <td>${state.broker === "futu" ? "每筆固定 15 港元" : "0.08%（最低 18 港元）"}</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.brokerTotal, 2))}</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.brokerTotal * 2, 2))}</td>
            </tr>
            <tr class="hkex-tc-total">
              <td>總交易費用</td>
              <td>實際費率 ${fmtPct(previewFees.effectiveOneWayRate, 4)}／${fmtPct(previewFees.effectiveRoundTripRate, 4)}</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.totalOneWayHkd, 2))}</td>
              <td class="num">${escHtml(formatHkdAmount(previewFees.estimatedRoundTripHkd, 2))}</td>
            </tr>
          </tbody>
        </table>
      `;

      if (typeof options.onChange === "function") {
        options.onChange(sizing);
      }
      return sizing;
    }

    syncDefaultInputs();
    const initialSizing = update();

    [elCapital, elRisk, elEntry, elStop].forEach((el) => el.addEventListener("input", update));
    [elBroker, elExempt].forEach((el) => el.addEventListener("change", update));
    elPhase.addEventListener("change", () => {
      state.phase = Number(elPhase.value) === 1 ? 1 : 2;
      syncDefaultInputs();
      update();
    });
    elReset.addEventListener("click", () => {
      syncDefaultInputs();
      update();
    });

    return {
      getState: () => ({ ...state }),
      recalculate: update,
      sizing: initialSizing,
      links,
    };
  }

  const api = {
    STAMP_DUTY_RATE,
    TRADING_FEE_RATE,
    SFC_LEVY_RATE,
    AFRC_LEVY_RATE,
    CCASS_SSF_RATE,
    STATUTORY_ONE_WAY_RATE,
    STATUTORY_ROUND_TRIP_RATE,
    FUTU_COMMISSION_RATE,
    FUTU_PLATFORM_FEE_HKD,
    IBKR_COMMISSION_RATE,
    IBKR_MIN_COMMISSION_HKD,
    HKEX_MIN_PRICE_HKD,
    HKEX_MAX_PUBLISHED_PRICE_HKD,
    getTickSize2026,
    snapToTick2026,
    calcHkexTradeFees,
    calcBoardLotSizing,
    formatHkdPrice,
    formatHkdAmount,
    safeModelHref,
    buildDeepLinks,
    renderTradeCard,
  };

  if (typeof window !== "undefined") {
    window.HKEXTradeCard = api;
  } else if (typeof globalThis !== "undefined") {
    globalThis.HKEXTradeCard = api;
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})();
