/**
 * Portfolio-Level OOS Equity Curve Simulator for HKEX Strategy Backtest Lab (v2).
 *
 * Vanilla ES2022 IIFE module (zero bundler, zero dependencies, zero literal dollar signs).
 * Mirrors scripts/hkex_backtest/portfolio.py deterministically (< 1e-6 numerical tolerance):
 *   - Zero-leverage, slot-constrained daily simulation on closed OOS trade tape.
 *   - Realized-on-exit book NAV (no synthetic intratrade interpolation).
 *   - Strict 2A default: priceFilter = "all" includes sub-1 HKD equities.
 *   - Bear overlay modes: "native", "cash_100", "half_slots".
 *   - Accessible <form>/<fieldset>/<legend>, polite live summary, HiDPI dual-panel Canvas,
 *     and semantic yearly breakdown <table> alternative.
 */
(function () {
  "use strict";

  const DEFAULT_ALPHA_TOP4 = [
    "F7b_RS_NEW_HIGH",
    "F1b_MINERVINI_S2_RG",
    "F7a_XS_RS_MOM",
    "F6b_MTF_WK_RSI50_SQZ",
  ];

  function escHtml(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function isFiniteNum(v) {
    return typeof v === "number" && Number.isFinite(v);
  }

  function fmtHkd(val, decimals = 0) {
    if (!isFiniteNum(val)) return "—";
    return `${val.toLocaleString("en-HK", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    })} 港元`;
  }

  function fmtPct(ratio, dp = 2, signed = true) {
    if (!isFiniteNum(ratio)) return "—";
    const pct = ratio * 100;
    const prefix = signed && pct > 0 ? "+" : "";
    return `${prefix}${pct.toFixed(dp)}%`;
  }

  function fmtPctDirect(pctVal, dp = 2, signed = true) {
    if (!isFiniteNum(pctVal)) return "—";
    const prefix = signed && pctVal > 0 ? "+" : "";
    return `${prefix}${pctVal.toFixed(dp)}%`;
  }

  function roundTo(val, dp) {
    const f = Math.pow(10, dp);
    return Math.round(val * f) / f;
  }

  const RANK_MODES = ["rs_liq_blend", "rs_desc", "liq_desc", "fifo_code"];
  const IMPACT_MODES = ["fixed", "sqrt_hkex", "sqrt_stress", "micro_tick"];
  const SIZING_MODES = ["equal_slot", "inv_atr_400", "inv_atr_300_def", "risk_1pct_2atr", "inv_atr_400_balanced"];

  function calcLiqScoreInt(liqM) {
    const val = isFiniteNum(Number(liqM)) ? Number(liqM) : 10;
    const v = Math.log10(Math.max(10, val));
    const raw = Math.max(0, Math.min(1000, ((v - 1) / 3) * 1000));
    return Math.floor(raw + 0.5);
  }

  function calcImpactBps(impactMode, allocHkd, adtHkd) {
    if (impactMode === "fixed" || allocHkd <= 0 || adtHkd <= 0) return 0;
    const part = allocHkd / adtHkd;
    if (impactMode === "sqrt_hkex") return Math.min(500, 42 * Math.sqrt(part / 0.01));
    if (impactMode === "sqrt_stress") return Math.min(1000, 84 * Math.sqrt(part / 0.01));
    return 0;
  }

  function calcTargetAlloc(sizingMode, bookEq, maxPos, atrBps) {
    const baseSlot = bookEq / maxPos;
    const atrVal = isFiniteNum(Number(atrBps)) ? Number(atrBps) : 350;
    if (sizingMode === "inv_atr_400") {
      return baseSlot * Math.max(0.25, Math.min(1.5, 400 / Math.max(50, atrVal)));
    }
    if (sizingMode === "inv_atr_300_def") {
      return baseSlot * Math.max(0.25, Math.min(1.0, 300 / Math.max(50, atrVal)));
    }
    if (sizingMode === "risk_1pct_2atr") {
      const atrPct = Math.max(0.005, atrVal / 10000);
      return Math.min(baseSlot * 1.5, (bookEq * 0.01) / (2 * atrPct));
    }
    if (sizingMode === "inv_atr_400_balanced") {
      return baseSlot * Math.max(0.35, Math.min(1.15, 400.0 / Math.max(50.0, Number(atrBps))));
    }
    return baseSlot;
  }

  function simulatePortfolioCurve(tape, options = {}) {
    const t = tape || {};
    const dates = Array.isArray(t.dates) ? t.dates : [];
    const nDays = dates.length;
    const codesList = Array.isArray(t.codes) ? t.codes.map((c) => String(c)) : [];
    const hsiRegime = Array.isArray(t.hsiRegime) && t.hsiRegime.length === nDays
      ? t.hsiRegime
      : new Array(nDays).fill(1);
    const strategiesMap = t.strategies || {};

    const strategyIds = Array.isArray(options.strategyIds) ? options.strategyIds : [];
    const initCap = Math.max(1, Number(options.initialCapitalHkd) > 0 ? Number(options.initialCapitalHkd) : 500000);
    const maxPos = Math.max(1, Math.round(Number(options.maxPositions) > 0 ? Number(options.maxPositions) : 10));
    const baseCostBps = isFiniteNum(Number(options.costBps)) ? Number(options.costBps) : 50;
    const overlay = options.bearOverlay === "cash_100" || options.bearOverlay === "half_slots"
      ? options.bearOverlay
      : "native";
    const priceFilter = options.priceFilter === "gte_1_hkd" || options.priceFilter === "lt_1_hkd"
      ? options.priceFilter
      : "all";
    const rankMode = RANK_MODES.includes(options.rankMode) ? options.rankMode : "fifo_code";
    const impactMode = IMPACT_MODES.includes(options.impactMode) ? options.impactMode : "fixed";
    const sizingMode = SIZING_MODES.includes(options.sizingMode) ? options.sizingMode : "equal_slot";
    let partCapPct = null;
    if (options.maxParticipationPct != null && options.maxParticipationPct !== "" && options.maxParticipationPct !== "none") {
      const fCap = Number(options.maxParticipationPct);
      if (Number.isFinite(fCap) && fCap > 0) partCapPct = fCap;
    }

    // Build day-indexed candidate entries: [sOrder, codeIdx, exitIdx, grossRet, rsVal, liqVal, atrBps, microBps]
    const entriesByDay = new Array(nDays);
    for (let d = 0; d < nDays; d += 1) entriesByDay[d] = [];

    for (let sOrder = 0; sOrder < strategyIds.length; sOrder += 1) {
      const sid = strategyIds[sOrder];
      const col = strategiesMap[sid];
      if (!col || !Array.isArray(col.e)) continue;
      const eArr = col.e;
      const xArr = col.x || [];
      const rArr = col.r || [];
      const pArr = col.p || [];
      const cArr = col.c || [];
      const rsArr = Array.isArray(col.rs) ? col.rs : null;
      const lArr = Array.isArray(col.l) ? col.l : null;
      const aArr = Array.isArray(col.a) ? col.a : null;
      const mArr = Array.isArray(col.m) ? col.m : null;
      for (let i = 0; i < eArr.length; i += 1) {
        const ei = Number(eArr[i]);
        if (!Number.isInteger(ei) || ei < 0 || ei >= nDays) continue;
        const pi = Number(pArr[i]);
        if (priceFilter === "gte_1_hkd" && pi === 0) continue;
        if (priceFilter === "lt_1_hkd" && pi !== 0) continue;
        let xi = Number(xArr[i]);
        if (!Number.isInteger(xi) || xi < ei) xi = ei;
        if (xi >= nDays) xi = nDays - 1;
        const ci = Number(cArr[i]);
        const rsVal = rsArr && i < rsArr.length ? Number(rsArr[i]) : 500;
        const liqVal = lArr && i < lArr.length ? Number(lArr[i]) : 0;
        const atrVal = aArr && i < aArr.length ? Number(aArr[i]) : 350;
        const microBps = mArr && i < mArr.length ? Number(mArr[i]) : Math.round(baseCostBps);
        const grossRet = Number(rArr[i]) / 10000;
        entriesByDay[ei].push([sOrder, ci, xi, grossRet, rsVal, liqVal, atrVal, microBps]);
      }
    }

    for (let d = 0; d < nDays; d += 1) {
      const list = entriesByDay[d];
      if (list.length > 1) {
        if (rankMode === "rs_liq_blend") {
          list.sort((a, b) => {
            const sa = a[4] + calcLiqScoreInt(a[5]);
            const sb = b[4] + calcLiqScoreInt(b[5]);
            return (
              sa !== sb ? sb - sa
                : a[4] !== b[4] ? b[4] - a[4]
                  : a[5] !== b[5] ? b[5] - a[5]
                    : a[0] !== b[0] ? a[0] - b[0]
                      : a[1] - b[1]
            );
          });
        } else if (rankMode === "rs_desc") {
          list.sort((a, b) => (
            a[4] !== b[4] ? b[4] - a[4]
              : a[5] !== b[5] ? b[5] - a[5]
                : a[0] !== b[0] ? a[0] - b[0]
                  : a[1] - b[1]
          ));
        } else if (rankMode === "liq_desc") {
          list.sort((a, b) => (
            a[5] !== b[5] ? b[5] - a[5]
              : a[4] !== b[4] ? b[4] - a[4]
                : a[0] !== b[0] ? a[0] - b[0]
                  : a[1] - b[1]
          ));
        } else {
          list.sort((a, b) => (a[0] !== b[0] ? a[0] - b[0] : a[1] - b[1]));
        }
      }
    }

    let cash = initCap;
    let openPositions = []; // [exitIdx, codeIdx, alloc, netRet, liqVal]
    const equityHkd = new Array(nDays);
    const drawdownPct = new Array(nDays);
    const openSlots = new Array(nDays);
    const tradesClosedPerDay = new Array(nDays).fill(0);

    let peak = initCap;
    let maxDd = 0;
    let curDdDays = 0;
    let maxDdDays = 0;
    let executedTrades = 0;
    let winningTrades = 0;
    let skippedFullSlot = 0;
    let skippedDupCode = 0;
    let skippedBear = 0;
    let liquidityCappedTrades = 0;
    let slotSum = 0;
    const executedAdts = [];
    const executedAtrs = [];
    const executedImpactBps = [];
    const byCode = new Map();

    function recordClosedTrade(ciVal, pnlVal, liqMVal) {
      const codeKey = ciVal >= 0 && ciVal < codesList.length ? codesList[ciVal] : String(ciVal);
      const entry = byCode.get(codeKey);
      if (!entry) {
        byCode.set(codeKey, { pnl: pnlVal, trades: 1, adtSum: Number(liqMVal) });
      } else {
        entry.pnl += pnlVal;
        entry.trades += 1;
        entry.adtSum += Number(liqMVal);
      }
    }

    for (let d = 0; d < nDays; d += 1) {
      // (a) Close maturing positions
      if (openPositions.length > 0) {
        const stillOpen = [];
        for (let j = 0; j < openPositions.length; j += 1) {
          const pos = openPositions[j];
          if (pos[0] === d) {
            const proceeds = pos[2] * Math.max(0, 1 + pos[3]);
            cash += proceeds;
            tradesClosedPerDay[d] += 1;
            recordClosedTrade(pos[1], proceeds - pos[2], pos[4]);
            if (pos[3] > 0) winningTrades += 1;
          } else {
            stillOpen.push(pos);
          }
        }
        openPositions = stillOpen;
      }

      // (b)-(e) Process day d candidates
      const cands = entriesByDay[d];
      if (cands.length > 0) {
        const isBear = hsiRegime[d] === 0;
        const effMaxPos = overlay === "half_slots" && isBear ? Math.max(1, Math.floor(maxPos / 2)) : maxPos;
        const openCodes = new Set();
        for (let j = 0; j < openPositions.length; j += 1) openCodes.add(openPositions[j][1]);

        for (let k = 0; k < cands.length; k += 1) {
          const ci = cands[k][1];
          const xi = cands[k][2];
          const grossRet = cands[k][3];
          const liqV = cands[k][5];
          const atrV = cands[k][6];
          if (openCodes.has(ci)) {
            skippedDupCode += 1;
            continue;
          }
          if (overlay === "cash_100" && isBear) {
            skippedBear += 1;
            continue;
          }
          if (openPositions.length >= effMaxPos) {
            skippedFullSlot += 1;
            continue;
          }
          let openAllocSum = 0;
          for (let j = 0; j < openPositions.length; j += 1) openAllocSum += openPositions[j][2];
          const bookEq = cash + openAllocSum;
          let targetAlloc = calcTargetAlloc(sizingMode, bookEq, maxPos, atrV);
          if (sizingMode === "inv_atr_400_balanced") {
            targetAlloc = Math.min(targetAlloc, (cash / Math.max(1, effMaxPos - openPositions.length)) * 1.15);
          }
          let alloc = Math.min(cash, targetAlloc);
          const adtHkd = Math.max(1, Number(liqV)) * 1000000;
          if (partCapPct !== null && liqV > 0) {
            const capAlloc = adtHkd * (partCapPct / 100);
            if (alloc > capAlloc) {
              alloc = capAlloc;
              liquidityCappedTrades += 1;
            }
          }
          if (alloc <= 0) {
            skippedFullSlot += 1;
            continue;
          }
          let extraBps;
          let netRet;
          if (impactMode === "micro_tick") {
            const microBps = cands[k][7];
            const effectiveTotalBps = Math.max(baseCostBps, microBps) + calcImpactBps("sqrt_hkex", alloc, adtHkd);
            extraBps = effectiveTotalBps - baseCostBps;
            netRet = grossRet - effectiveTotalBps / 10000.0;
          } else {
            extraBps = calcImpactBps(impactMode, alloc, adtHkd);
            netRet = grossRet - (baseCostBps + extraBps) / 10000;
          }
          cash -= alloc;
          openCodes.add(ci);
          executedTrades += 1;
          executedAdts.push(liqV);
          executedAtrs.push(atrV);
          executedImpactBps.push(extraBps);
          if (xi <= d) {
            const proceeds = alloc * Math.max(0, 1 + netRet);
            cash += proceeds;
            tradesClosedPerDay[d] += 1;
            recordClosedTrade(ci, proceeds - alloc, liqV);
            if (netRet > 0) winningTrades += 1;
          } else {
            openPositions.push([xi, ci, alloc, netRet, liqV]);
          }
        }
      }

      let openAllocEod = 0;
      for (let j = 0; j < openPositions.length; j += 1) openAllocEod += openPositions[j][2];
      const bookEqEod = cash + openAllocEod;
      equityHkd[d] = bookEqEod;
      openSlots[d] = openPositions.length;
      slotSum += openPositions.length;

      if (bookEqEod > peak) {
        peak = bookEqEod;
        curDdDays = 0;
      } else if (peak > 0 && bookEqEod < peak) {
        curDdDays += 1;
        if (curDdDays > maxDdDays) maxDdDays = curDdDays;
      }
      const dd = peak > 0 ? (peak - bookEqEod) / peak : 0;
      if (dd > maxDd) maxDd = dd;
      drawdownPct[d] = roundTo(dd * 100, 4);
    }

    const finalEq = nDays > 0 ? equityHkd[nDays - 1] : initCap;
    const totalReturn = finalEq / initCap - 1;

    const dailyRets = [];
    for (let i = 1; i < nDays; i += 1) {
      const prev = equityHkd[i - 1];
      dailyRets.push(prev > 0 ? equityHkd[i] / prev - 1 : 0);
    }

    let years = 1;
    if (nDays >= 2) {
      const ms = Date.parse(`${dates[nDays - 1]}T00:00:00Z`) - Date.parse(`${dates[0]}T00:00:00Z`);
      if (Number.isFinite(ms) && ms > 0) {
        years = Math.max(ms / (86400000 * 365.25), 0.25);
      } else {
        years = Math.max(nDays / 252, 0.25);
      }
    }
    const cagr = finalEq > 0 && initCap > 0 ? Math.pow(finalEq / initCap, 1 / years) - 1 : -1;

    let sharpe = 0;
    let sortino = 0;
    if (dailyRets.length >= 2) {
      let sum = 0;
      for (let i = 0; i < dailyRets.length; i += 1) sum += dailyRets[i];
      const meanR = sum / dailyRets.length;
      let varSum = 0;
      let downSq = 0;
      for (let i = 0; i < dailyRets.length; i += 1) {
        const diff = dailyRets[i] - meanR;
        varSum += diff * diff;
        if (dailyRets[i] < 0) downSq += dailyRets[i] * dailyRets[i];
      }
      const sdR = Math.sqrt(varSum / (dailyRets.length - 1));
      const downSd = Math.sqrt(downSq / dailyRets.length);
      sharpe = sdR > 0 ? (meanR / sdR) * Math.sqrt(252) : 0;
      sortino = downSd > 0 ? (meanR / downSd) * Math.sqrt(252) : 0;
    }

    const calcPeriodSharpe = (eqSeries, periodsPerYear) => {
      if (eqSeries.length < 3) return 0;
      const rets = [];
      for (let i = 1; i < eqSeries.length; i += 1) {
        const prev = eqSeries[i - 1];
        rets.push(prev > 0 ? eqSeries[i] / prev - 1 : 0);
      }
      if (rets.length < 2) return 0;
      let sum = 0;
      for (let i = 0; i < rets.length; i += 1) sum += rets[i];
      const mean = sum / rets.length;
      let varSum = 0;
      for (let i = 0; i < rets.length; i += 1) {
        const diff = rets[i] - mean;
        varSum += diff * diff;
      }
      const sd = Math.sqrt(varSum / (rets.length - 1));
      return sd > 0 ? (mean / sd) * Math.sqrt(periodsPerYear) : 0;
    };

    const wkEq = [initCap];
    for (let i = 4; i < nDays; i += 5) wkEq.push(equityHkd[i]);
    if (nDays > 0 && (nDays - 1) % 5 === 3) wkEq.push(equityHkd[nDays - 1]);
    const weeklySharpe = calcPeriodSharpe(wkEq, 52.0);

    const moIndices = [];
    for (let i = 0; i < nDays; i += 1) {
      if (i === nDays - 1 || dates[i].slice(0, 7) !== dates[i + 1].slice(0, 7)) {
        moIndices.push(i);
      }
    }
    const moEq = [initCap, ...moIndices.map((i) => equityHkd[i])];
    const monthlySharpe = calcPeriodSharpe(moEq, 12.0);

    let activeDays = 0;
    let zeroDays = 0;
    for (let i = 1; i < nDays; i += 1) {
      if (openSlots[i] > 0) {
        activeDays += 1;
        if (Math.abs(dailyRets[i - 1]) < 1e-12) zeroDays += 1;
      }
    }
    const zeroReturnDayPct = activeDays > 0 ? (zeroDays / activeDays) * 100 : 0;

    const calmar = maxDd > 0 ? cagr / maxDd : 0;
    const avgSlotUtilPct = nDays > 0 ? (slotSum / (nDays * maxPos)) * 100 : 0;
    let closedTrades = 0;
    for (let d = 0; d < nDays; d += 1) closedTrades += tradesClosedPerDay[d];
    const winRate = closedTrades > 0 ? winningTrades / closedTrades : 0;

    // Liquidity, volatility, slippage & top-5 contributor attribution
    let medianExecutedAdtM = 0;
    if (executedAdts.length > 0) {
      const sAdts = executedAdts.slice().sort((a, b) => a - b);
      const mid = Math.floor(sAdts.length / 2);
      medianExecutedAdtM = sAdts.length % 2 === 0
        ? roundTo(0.5 * (sAdts[mid - 1] + sAdts[mid]), 1)
        : roundTo(Number(sAdts[mid]), 1);
    }

    let medianExecutedAtrPct = 0;
    if (executedAtrs.length > 0) {
      const sAtrs = executedAtrs.slice().sort((a, b) => a - b);
      const midA = Math.floor(sAtrs.length / 2);
      const medBps = sAtrs.length % 2 === 0
        ? 0.5 * (sAtrs[midA - 1] + sAtrs[midA])
        : Number(sAtrs[midA]);
      medianExecutedAtrPct = roundTo(medBps / 100, 2);
    }

    let impSum = 0;
    for (let i = 0; i < executedImpactBps.length; i += 1) impSum += executedImpactBps[i];
    const avgImpactBps = executedImpactBps.length > 0 ? roundTo(impSum / executedImpactBps.length, 2) : 0;
    const avgTotalCostBps = roundTo(baseCostBps + avgImpactBps, 2);

    let netClosedPnl = 0;
    const posContributors = [];
    for (const [code, info] of byCode.entries()) {
      netClosedPnl += info.pnl;
      if (info.pnl > 0) posContributors.push([code, info]);
    }
    posContributors.sort((a, b) => (b[1].pnl !== a[1].pnl ? b[1].pnl - a[1].pnl : a[0].localeCompare(b[0])));
    const topContributors = posContributors.slice(0, 5).map(([code, info]) => ({
      code,
      netPnlHkd: roundTo(info.pnl, 2),
      trades: info.trades,
      avgAdt20M: info.trades > 0 ? roundTo(info.adtSum / info.trades, 1) : 0,
    }));

    let top5ProfitSharePct = null;
    let top1ProfitSharePct = null;
    if (netClosedPnl > 0) {
      let top5Sum = 0;
      for (let i = 0; i < topContributors.length; i += 1) top5Sum += topContributors[i].netPnlHkd;
      top5ProfitSharePct = roundTo((top5Sum / netClosedPnl) * 100, 1);
      top1ProfitSharePct = topContributors.length > 0 ? roundTo((topContributors[0].netPnlHkd / netClosedPnl) * 100, 1) : null;
    }

    // Yearly breakdown
    const yearlyReturns = [];
    if (nDays > 0) {
      const yearsOrder = [];
      const yearIndices = new Map();
      for (let i = 0; i < nDays; i += 1) {
        const yr = dates[i].slice(0, 4);
        if (!yearIndices.has(yr)) {
          yearsOrder.push(yr);
          yearIndices.set(yr, []);
        }
        yearIndices.get(yr).push(i);
      }
      let prevYrEnd = initCap;
      for (const yr of yearsOrder) {
        const idxs = yearIndices.get(yr);
        const startEq = prevYrEnd;
        const endEq = equityHkd[idxs[idxs.length - 1]];
        const yrRet = startEq > 0 ? endEq / startEq - 1 : 0;
        let yrClosed = 0;
        for (const idx of idxs) yrClosed += tradesClosedPerDay[idx];
        yearlyReturns.push({
          year: yr,
          startEquityHkd: roundTo(startEq, 2),
          endEquityHkd: roundTo(endEq, 2),
          returnPct: roundTo(yrRet * 100, 2),
          tradesClosed: yrClosed,
        });
        prevYrEnd = endEq;
      }
    }

    return {
      rankMode,
      impactMode,
      sizingMode,
      maxParticipationPct: partCapPct,
      topContributors,
      equityHkd: equityHkd.map((v) => roundTo(v, 2)),
      drawdownPct,
      openSlots,
      metrics: {
        initialCapitalHkd: roundTo(initCap, 2),
        finalEquityHkd: roundTo(finalEq, 2),
        totalReturn: roundTo(totalReturn, 6),
        cagr: roundTo(cagr, 6),
        sharpe: roundTo(sharpe, 4),
        sortino: roundTo(sortino, 4),
        weeklySharpe: roundTo(weeklySharpe, 4),
        monthlySharpe: roundTo(monthlySharpe, 4),
        zeroReturnDayPct: roundTo(zeroReturnDayPct, 2),
        calmar: roundTo(calmar, 4),
        maxDrawdown: roundTo(maxDd, 6),
        maxDrawdownDays: maxDdDays,
        avgSlotUtilPct: roundTo(avgSlotUtilPct, 2),
        winRate: roundTo(winRate, 6),
        executedTrades,
        closedTrades,
        openAtEnd: openPositions.length,
        skippedFullSlot,
        skippedDupCode,
        skippedBear,
        medianExecutedAdtM,
        medianExecutedAtrPct,
        avgImpactBps,
        avgTotalCostBps,
        liquidityCappedTrades,
        top5ProfitSharePct,
        top1ProfitSharePct,
      },
      yearlyReturns,
    };
  }

  function renderPortfolioSimulator(containerEl, tape, summary, options = {}) {
    if (!containerEl) return null;
    const strategiesList = (summary && Array.isArray(summary.strategies)) ? summary.strategies : [];
    const tapeStrats = Object.keys((tape && tape.strategies) || {});
    const availIds = tapeStrats.length ? tapeStrats : strategiesList.map((s) => s.id);
    const stratMetaMap = new Map(strategiesList.map((s) => [s.id, s]));

    const watchIds = strategiesList
      .filter((s) => s.promotionStatus === "watch" || s.promotionStatus === "verified")
      .map((s) => s.id)
      .filter((id) => availIds.includes(id));
    const defaultTop4 = DEFAULT_ALPHA_TOP4.filter((id) => availIds.includes(id));
    const initSelected = defaultTop4.length ? defaultTop4 : availIds.slice(0, 4);

    const hasRankCols = availIds.some((id) => {
      const col = tape && tape.strategies && tape.strategies[id];
      return Boolean(col && Array.isArray(col.rs) && col.rs.length > 0);
    });

    const state = {
      selected: new Set(initSelected),
      initialCapitalHkd: 500000,
      maxPositions: 10,
      costBps: Number(options.costBps) === 75 || Number(options.costBps) === 100 ? Number(options.costBps) : 50,
      bearOverlay: "native",
      priceFilter: "all", // Strict 2A default: includes < 1 HKD
      rankMode: hasRankCols ? "rs_liq_blend" : "fifo_code",
      impactMode: "fixed",
      sizingMode: "equal_slot",
      maxParticipationPct: null,
      showHsi: true,
      show02800: true,
      hoverIdx: -1,
      lastSim: null,
      layout: null,
    };

    const stratChecksHtml = availIds
      .slice()
      .sort()
      .map((id) => {
        const meta = stratMetaMap.get(id);
        const labelShort = meta ? `${id} · ${meta.nameZh}` : id;
        const promoCls = meta ? meta.promotionStatus : "";
        return `<label class="hkex-ps-strat-chk ${escHtml(promoCls)}">
          <input type="checkbox" name="ps-strat" value="${escHtml(id)}"${state.selected.has(id) ? " checked" : ""} />
          <span>${escHtml(labelShort)}</span>
        </label>`;
      })
      .join("");

    containerEl.innerHTML = `
      <div class="hkex-ps-head">
        <div>
          <h2>多倉位組合層資金曲線模擬器（OOS 樣本外實盤模擬）</h2>
          <p class="card-sub hkex-ps-sub">
            按日零槓桿槽位約束、平倉入帳淨值（無日內插值），預設包含低於 1 港元股份（2A 修訂）。期間：${escHtml((tape && tape.meta && tape.meta.oosStart) || "—")} 至 ${escHtml((tape && tape.meta && tape.meta.oosEnd) || "—")}（${(tape && tape.meta && tape.meta.tradingDays) || 0} 個交易日）。
          </p>
        </div>
        <div class="hkex-ps-presets" role="group" aria-label="組合預設方案">
          <button type="button" class="mkt-pill active" data-ps-preset="top4">前四強 Alpha 組合</button>
          <button type="button" class="mkt-pill" data-ps-preset="f7b">單一最強 F7b</button>
          <button type="button" class="mkt-pill" data-ps-preset="watch">全部觀察級 (${watchIds.length})</button>
        </div>
      </div>

      <form class="hkex-ps-form" aria-label="組合模擬參數設定">
        <fieldset class="hkex-ps-fieldset">
          <legend class="sr-only">模擬資金與風控參數</legend>
          <div class="hkex-ps-controls">
            <div class="hkex-ps-field">
              <label for="ps-capital">初始資金（港元）</label>
              <input type="number" id="ps-capital" name="capital" class="ctrl-input" inputmode="numeric" min="100000" max="20000000" step="50000" value="${state.initialCapitalHkd}" />
            </div>
            <div class="hkex-ps-field">
              <label for="ps-slots">最大同時持倉（隻）</label>
              <input type="number" id="ps-slots" name="slots" class="ctrl-input" inputmode="numeric" min="1" max="30" step="1" value="${state.maxPositions}" />
            </div>
            <div class="hkex-ps-field">
              <label for="ps-cost">雙邊基礎成本</label>
              <select id="ps-cost" name="cost" class="ctrl-select">
                <option value="50"${state.costBps === 50 ? " selected" : ""}>50 bps（基準）</option>
                <option value="75"${state.costBps === 75 ? " selected" : ""}>75 bps（壓力）</option>
                <option value="100"${state.costBps === 100 ? " selected" : ""}>100 bps（極端）</option>
              </select>
            </div>
            <div class="hkex-ps-field">
              <label for="ps-bear">恒指熊市防守覆蓋</label>
              <select id="ps-bear" name="bear" class="ctrl-select">
                <option value="native">策略原生規則</option>
                <option value="cash_100">熊市空倉 100% 現金</option>
                <option value="half_slots">熊市槽位減半</option>
              </select>
            </div>
            <div class="hkex-ps-field">
              <label for="ps-price">2A 價格分層篩選</label>
              <select id="ps-price" name="price" class="ctrl-select">
                <option value="all">全部（含低於 1 港元）</option>
                <option value="gte_1_hkd">僅 1 港元及以上</option>
                <option value="lt_1_hkd">僅低於 1 港元</option>
              </select>
            </div>
            <div class="hkex-ps-field">
              <label for="ps-rank-mode">滿槽排隊優先序（v4）</label>
              <select id="ps-rank-mode" name="rankMode" class="ctrl-select">
                <option value="rs_liq_blend"${state.rankMode === "rs_liq_blend" ? " selected" : ""}>RS × 流動性雙因子（v4 推薦）</option>
                <option value="rs_desc"${state.rankMode === "rs_desc" ? " selected" : ""}>RS 動能排名優先（v3）</option>
                <option value="liq_desc"${state.rankMode === "liq_desc" ? " selected" : ""}>20 日均成交額優先</option>
                <option value="fifo_code"${state.rankMode === "fifo_code" ? " selected" : ""}>代碼順序 FIFO（v2 基準）</option>
              </select>
            </div>
            <div class="hkex-ps-field">
              <label for="ps-impact">市場衝擊滑點模型（v4）</label>
              <select id="ps-impact" name="impactMode" class="ctrl-select">
                <option value="fixed">固定雙邊成本（無額外衝擊）</option>
                <option value="sqrt_hkex">HKEX 平方根衝擊（1% ADT ≈ 42 bps）</option>
                <option value="sqrt_stress">極端衝擊壓力（2× 平方根）</option>
                <option value="micro_tick">真實價位價差＋平方根衝擊（v6）</option>
              </select>
            </div>
            <div class="hkex-ps-field">
              <label for="ps-part-cap">單股流動性上限（v4）</label>
              <select id="ps-part-cap" name="partCap" class="ctrl-select">
                <option value="none">不限成交額參與率</option>
                <option value="2">單倉上限 2%（20日均成交）</option>
                <option value="5">單倉上限 5%（20日均成交）</option>
              </select>
            </div>
            <div class="hkex-ps-field">
              <label for="ps-sizing">倉位波動配置（v5）</label>
              <select id="ps-sizing" name="sizingMode" class="ctrl-select">
                <option value="equal_slot"${state.sizingMode === "equal_slot" ? " selected" : ""}>等槽位配置（預設基準）</option>
                <option value="inv_atr_400">反 ATR 波動平衡（目標 4%）</option>
                <option value="inv_atr_400_balanced">反 ATR 均衡防餓死（上限 1.15×，v6）</option>
                <option value="inv_atr_300_def">反 ATR 防守降回撤（上限 1×）</option>
                <option value="risk_1pct_2atr">1% 風險預算（2× ATR 止損）</option>
              </select>
            </div>
          </div>
          <div class="hkex-ps-bench-row">
            <span class="q-inline-label">基準曲線對照：</span>
            <label class="hkex-ps-chk-inline"><input type="checkbox" id="ps-show-hsi" checked /><span>恒生指數 (HSI)</span></label>
            <label class="hkex-ps-chk-inline"><input type="checkbox" id="ps-show-2800" checked /><span>盈富基金 (02800)</span></label>
            <span class="q-muted-note">淺紅底色代表恒指熊市體制區間</span>
          </div>
        </fieldset>

        <details class="hkex-ps-strat-details">
          <summary>自選勾選策略（已選 <strong data-ps="sel-cnt">${state.selected.size}</strong> / ${availIds.length} 個）</summary>
          <div class="hkex-ps-strat-grid">${stratChecksHtml}</div>
        </details>
      </form>

      <div class="hkex-ps-kpis" data-ps="kpis" role="status" aria-live="polite"></div>
      <div class="hkex-ps-rank-diff" data-ps="rank-diff" role="status" aria-live="polite"></div>
      <div class="hkex-ps-diag-bar" data-ps="diag-bar" role="status" aria-live="polite"></div>

      <div class="chart-hud hkex-ps-hud" data-ps="hud">移動滑鼠或輕觸曲線圖檢視逐日組合淨值、基準對照與回撤</div>
      <div class="canvas-wrap hkex-ps-canvas-wrap">
        <canvas class="hkex-ps-canvas" data-ps="canvas" aria-label="多倉位組合層資金曲線與回撤圖表"></canvas>
      </div>

      <div class="table-wrap hkex-ps-table-wrap" tabindex="0" role="region" aria-labelledby="ps-yearly-caption">
        <table class="screener-table hkex-ps-yearly-table">
          <caption id="ps-yearly-caption" class="sr-only">組合層模擬逐年資金回報與平倉交易筆數（圖表之無障礙數據表格替代）。</caption>
          <thead>
            <tr>
              <th scope="col">年份</th>
              <th scope="col">期初淨值</th>
              <th scope="col">期末淨值</th>
              <th scope="col">年度回報 %</th>
              <th scope="col">平倉筆數</th>
            </tr>
          </thead>
          <tbody data-ps="yearly-tbody"></tbody>
        </table>
      </div>
    `;

    const elCap = containerEl.querySelector("#ps-capital");
    const elSlots = containerEl.querySelector("#ps-slots");
    const elCost = containerEl.querySelector("#ps-cost");
    const elBear = containerEl.querySelector("#ps-bear");
    const elPrice = containerEl.querySelector("#ps-price");
    const elRankMode = containerEl.querySelector("#ps-rank-mode");
    const elImpact = containerEl.querySelector("#ps-impact");
    const elPartCap = containerEl.querySelector("#ps-part-cap");
    const elSizing = containerEl.querySelector("#ps-sizing");
    const elShowHsi = containerEl.querySelector("#ps-show-hsi");
    const elShow2800 = containerEl.querySelector("#ps-show-2800");
    const elSelCnt = containerEl.querySelector('[data-ps="sel-cnt"]');
    const elKpis = containerEl.querySelector('[data-ps="kpis"]');
    const elRankDiff = containerEl.querySelector('[data-ps="rank-diff"]');
    const elDiagBar = containerEl.querySelector('[data-ps="diag-bar"]');
    const elHud = containerEl.querySelector('[data-ps="hud"]');
    const elCanvas = containerEl.querySelector('[data-ps="canvas"]');
    const elYearly = containerEl.querySelector('[data-ps="yearly-tbody"]');
    const stratInputs = Array.from(containerEl.querySelectorAll('input[name="ps-strat"]'));
    const presetBtns = Array.from(containerEl.querySelectorAll("[data-ps-preset]"));

    function syncPresetActive(presetKey) {
      for (const b of presetBtns) {
        b.classList.toggle("active", b.dataset.psPreset === presetKey);
      }
    }

    function syncCheckboxesFromState() {
      for (const inp of stratInputs) {
        inp.checked = state.selected.has(inp.value);
      }
      elSelCnt.textContent = String(state.selected.size);
    }

    function drawChart(sim) {
      if (!elCanvas || !sim) return;
      const dates = (tape && tape.dates) || [];
      const n = dates.length;
      if (n < 2) return;

      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = elCanvas.getBoundingClientRect();
      const cssW = Math.max(280, Math.round(rect.width));
      const cssH = Math.max(290, Math.round(rect.height || 320));
      elCanvas.width = Math.round(cssW * dpr);
      elCanvas.height = Math.round(cssH * dpr);
      const ctx = elCanvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, cssW, cssH);

      const padL = 62;
      const padR = 14;
      const padT = 16;
      const eqH = Math.round(cssH * 0.62);
      const gap = 22;
      const ddTop = padT + eqH + gap;
      const ddH = cssH - ddTop - 24;
      const plotW = cssW - padL - padR;

      const hsiNav = (tape.benchmarks && tape.benchmarks.hsi) || [];
      const trkNav = (tape.benchmarks && tape.benchmarks.tracker02800) || [];
      const hsiReg = tape.hsiRegime || [];
      const initCap = sim.metrics.initialCapitalHkd;

      const portCurve = sim.equityHkd;
      const hsiCurve = state.showHsi && hsiNav.length === n ? hsiNav.map((x) => x * initCap) : null;
      const trkCurve = state.show02800 && trkNav.length === n ? trkNav.map((x) => x * initCap) : null;

      let minEq = initCap;
      let maxEq = initCap;
      for (let i = 0; i < n; i += 1) {
        if (portCurve[i] < minEq) minEq = portCurve[i];
        if (portCurve[i] > maxEq) maxEq = portCurve[i];
        if (hsiCurve) {
          if (hsiCurve[i] < minEq) minEq = hsiCurve[i];
          if (hsiCurve[i] > maxEq) maxEq = hsiCurve[i];
        }
        if (trkCurve) {
          if (trkCurve[i] < minEq) minEq = trkCurve[i];
          if (trkCurve[i] > maxEq) maxEq = trkCurve[i];
        }
      }
      const eqSpan = Math.max(maxEq - minEq, initCap * 0.05);
      minEq -= eqSpan * 0.08;
      maxEq += eqSpan * 0.08;

      let maxDdPct = 5;
      for (let i = 0; i < n; i += 1) {
        if (sim.drawdownPct[i] > maxDdPct) maxDdPct = sim.drawdownPct[i];
      }
      maxDdPct = Math.ceil(maxDdPct * 1.12);

      const toX = (i) => padL + (i / Math.max(n - 1, 1)) * plotW;
      const toEqY = (v) => padT + eqH - ((v - minEq) / (maxEq - minEq)) * eqH;
      const toDdY = (dd) => ddTop + (dd / maxDdPct) * ddH;

      state.layout = { padL, plotW, n, dates, portCurve, hsiCurve, trkCurve, sim, eqTop: padT, eqH, ddTop, ddH };

      // Bear-regime subtle background bands
      if (hsiReg.length === n) {
        ctx.fillStyle = "rgba(220, 38, 38, 0.065)";
        let runStart = -1;
        for (let i = 0; i <= n; i += 1) {
          const isBear = i < n && hsiReg[i] === 0;
          if (isBear && runStart < 0) runStart = i;
          if (!isBear && runStart >= 0) {
            const x0 = toX(runStart);
            const x1 = toX(Math.min(i, n - 1));
            ctx.fillRect(x0, padT, Math.max(1.5, x1 - x0), eqH);
            ctx.fillRect(x0, ddTop, Math.max(1.5, x1 - x0), ddH);
            runStart = -1;
          }
        }
      }

      // Grid lines (Equity)
      ctx.strokeStyle = "#e2e8f0";
      ctx.lineWidth = 1;
      ctx.font = "10.5px -apple-system, BlinkMacSystemFont, sans-serif";
      ctx.fillStyle = "#64748b";
      ctx.textAlign = "right";
      for (let g = 0; g <= 4; g += 1) {
        const y = padT + (eqH * g) / 4;
        const val = maxEq - ((maxEq - minEq) * g) / 4;
        ctx.beginPath();
        ctx.moveTo(padL, y);
        ctx.lineTo(cssW - padR, y);
        ctx.stroke();
        const label = val >= 10000 ? `${(val / 10000).toFixed(1)}萬` : Math.round(val).toString();
        ctx.fillText(label, padL - 6, y + 3.5);
      }

      // Baseline initial capital
      const yInit = toEqY(initCap);
      ctx.save();
      ctx.strokeStyle = "#94a3b8";
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(padL, yInit);
      ctx.lineTo(cssW - padR, yInit);
      ctx.stroke();
      ctx.restore();

      const strokeSeries = (arr, color, width, dash) => {
        if (!arr) return;
        ctx.save();
        ctx.strokeStyle = color;
        ctx.lineWidth = width;
        ctx.setLineDash(dash || []);
        ctx.beginPath();
        for (let i = 0; i < n; i += 1) {
          const x = toX(i);
          const y = toEqY(arr[i]);
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.stroke();
        ctx.restore();
      };

      strokeSeries(hsiCurve, "#64748b", 1.4, [4, 3]);
      strokeSeries(trkCurve, "#d97706", 1.5, [2, 2]);
      strokeSeries(portCurve, "#0f4c81", 2.3, []);

      // Drawdown panel
      ctx.strokeStyle = "#e2e8f0";
      ctx.beginPath();
      ctx.moveTo(padL, ddTop);
      ctx.lineTo(cssW - padR, ddTop);
      ctx.moveTo(padL, ddTop + ddH);
      ctx.lineTo(cssW - padR, ddTop + ddH);
      ctx.stroke();

      ctx.fillStyle = "rgba(185, 28, 28, 0.16)";
      ctx.beginPath();
      ctx.moveTo(toX(0), ddTop);
      for (let i = 0; i < n; i += 1) {
        ctx.lineTo(toX(i), toDdY(sim.drawdownPct[i]));
      }
      ctx.lineTo(toX(n - 1), ddTop);
      ctx.closePath();
      ctx.fill();

      ctx.strokeStyle = "#b91c1c";
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      for (let i = 0; i < n; i += 1) {
        const x = toX(i);
        const y = toDdY(sim.drawdownPct[i]);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();

      ctx.fillStyle = "#64748b";
      ctx.textAlign = "right";
      ctx.fillText("0%", padL - 6, ddTop + 6);
      ctx.fillText(`-${maxDdPct.toFixed(0)}%`, padL - 6, ddTop + ddH);

      // X axis dates
      ctx.textAlign = "center";
      ctx.fillText(dates[0], padL + 28, cssH - 6);
      ctx.fillText(dates[Math.floor(n / 2)], padL + plotW / 2, cssH - 6);
      ctx.fillText(dates[n - 1], cssW - padR - 28, cssH - 6);

      // Legend (top left of equity plot)
      ctx.textAlign = "left";
      ctx.font = "bold 11px -apple-system, BlinkMacSystemFont, sans-serif";
      let lx = padL + 8;
      ctx.fillStyle = "#0f4c81";
      ctx.fillText("— 模擬組合", lx, padT + 12);
      lx += 74;
      if (hsiCurve) {
        ctx.fillStyle = "#64748b";
        ctx.fillText("╌ 恒指 HSI", lx, padT + 12);
        lx += 72;
      }
      if (trkCurve) {
        ctx.fillStyle = "#d97706";
        ctx.fillText("⋯ 盈富 02800", lx, padT + 12);
      }

      // Crosshair
      if (state.hoverIdx >= 0 && state.hoverIdx < n) {
        const hx = toX(state.hoverIdx);
        ctx.save();
        ctx.strokeStyle = "rgba(15, 23, 42, 0.45)";
        ctx.setLineDash([3, 3]);
        ctx.beginPath();
        ctx.moveTo(hx, padT);
        ctx.lineTo(hx, ddTop + ddH);
        ctx.stroke();
        ctx.restore();
      }
    }

    function updateHud(idx) {
      const lay = state.layout;
      if (!lay || !lay.n) return;
      const i = idx >= 0 && idx < lay.n ? idx : lay.n - 1;
      const eq = lay.portCurve[i];
      const dd = lay.sim.drawdownPct[i];
      const slots = lay.sim.openSlots[i];
      const parts = [
        `<strong>${escHtml(lay.dates[i])}</strong>`,
        `<span style="color:#0f4c81;font-weight:700;">組合 ${fmtHkd(eq, 0)}</span>`,
        `<span style="color:#b91c1c;">回撤 -${dd.toFixed(2)}%</span>`,
        `<span>持倉 ${slots}/${state.maxPositions} 槽</span>`,
      ];
      if (lay.hsiCurve) parts.push(`<span style="color:#475569;">HSI ${fmtHkd(lay.hsiCurve[i], 0)}</span>`);
      if (lay.trkCurve) parts.push(`<span style="color:#b45309;">02800 ${fmtHkd(lay.trkCurve[i], 0)}</span>`);
      elHud.innerHTML = parts.join(" · ");
    }

    function recomputeAndRender() {
      const cap = Math.max(100000, Math.min(20000000, Number(elCap.value) || 500000));
      const slots = Math.max(1, Math.min(30, Math.round(Number(elSlots.value) || 10)));
      const bps = Number(elCost.value) || 50;
      const partRaw = elPartCap ? elPartCap.value : "none";
      const partCap = partRaw && partRaw !== "none" ? Number(partRaw) : null;
      state.initialCapitalHkd = cap;
      state.maxPositions = slots;
      state.costBps = bps;
      state.bearOverlay = elBear.value;
      state.priceFilter = elPrice.value;
      state.rankMode = elRankMode ? elRankMode.value : (hasRankCols ? "rs_liq_blend" : "fifo_code");
      state.impactMode = elImpact ? elImpact.value : "fixed";
      state.sizingMode = elSizing ? elSizing.value : "equal_slot";
      state.maxParticipationPct = Number.isFinite(partCap) && partCap > 0 ? partCap : null;
      state.showHsi = Boolean(elShowHsi.checked);
      state.show02800 = Boolean(elShow2800.checked);
      elSelCnt.textContent = String(state.selected.size);

      const simOpts = {
        strategyIds: Array.from(state.selected),
        initialCapitalHkd: cap,
        maxPositions: slots,
        costBps: bps,
        bearOverlay: state.bearOverlay,
        priceFilter: state.priceFilter,
        impactMode: state.impactMode,
        sizingMode: state.sizingMode,
        maxParticipationPct: state.maxParticipationPct,
      };
      const sim = simulatePortfolioCurve(tape, { ...simOpts, rankMode: state.rankMode });
      state.lastSim = sim;
      const m = sim.metrics;
      const retCls = m.totalReturn >= 0 ? "up" : "down";

      elKpis.innerHTML = `
        <div class="hkex-ps-kpi"><span>期末淨值</span><strong class="${retCls}">${escHtml(fmtHkd(m.finalEquityHkd, 0))}</strong></div>
        <div class="hkex-ps-kpi"><span>累積總回報</span><strong class="${retCls}">${fmtPct(m.totalReturn, 2, true)}</strong></div>
        <div class="hkex-ps-kpi"><span>年化 CAGR</span><strong class="${m.cagr >= 0 ? "up" : "down"}">${fmtPct(m.cagr, 2, true)}</strong></div>
        <div class="hkex-ps-kpi"><span>組合 Sharpe</span><strong>${m.sharpe.toFixed(2)}</strong></div>
        <div class="hkex-ps-kpi"><span>最大回撤 / 最長</span><strong class="down">-${(m.maxDrawdown * 100).toFixed(2)}% / ${m.maxDrawdownDays} 日</strong></div>
        <div class="hkex-ps-kpi"><span>平均槽位使用率</span><strong>${m.avgSlotUtilPct.toFixed(1)}%</strong></div>
        <div class="hkex-ps-kpi"><span>執行 / 滿槽跳過</span><strong>${m.executedTrades.toLocaleString("en-US")} / ${m.skippedFullSlot.toLocaleString("en-US")} 筆</strong></div>
        <div class="hkex-ps-kpi"><span>平倉勝率</span><strong>${(m.winRate * 100).toFixed(1)}%</strong></div>
      `;

      if (elRankDiff) {
        const modeLabels = {
          rs_liq_blend: "RS × 流動性雙因子",
          rs_desc: "RS 動能排名優先",
          liq_desc: "20 日均成交額優先",
          fifo_code: "代碼順序 FIFO（v2 基準）",
        };
        const sizingLabels = {
          equal_slot: "等槽位配置",
          inv_atr_400: "反 ATR 波動平衡（目標 4%）",
          inv_atr_400_balanced: "反 ATR 均衡防餓死（上限 1.15×，v6）",
          inv_atr_300_def: "反 ATR 防守降回撤（上限 1×）",
          risk_1pct_2atr: "1% 風險預算（2× ATR 止損）",
        };
        let diffHtml = "";
        if (state.rankMode === "fifo_code") {
          diffHtml = `<span><strong>排隊機制對照：</strong>目前採用 <strong>代碼順序 FIFO（v2 基準）</strong>（累積總回報 ${fmtPct(m.totalReturn, 2, true)} · 最大回撤 -${(m.maxDrawdown * 100).toFixed(2)}% · Sharpe ${m.sharpe.toFixed(2)}）。切換至 RS × 流動性、RS 或成交額優先可即時比較與 FIFO 基準差異。</span>`;
        } else {
          const fifoSim = simulatePortfolioCurve(tape, { ...simOpts, rankMode: "fifo_code" });
          const fm = fifoSim.metrics;
          const dRetPp = (m.totalReturn - fm.totalReturn) * 100;
          const dMddPp = (m.maxDrawdown - fm.maxDrawdown) * 100; // negative = narrower MDD (better)
          const dSharpe = m.sharpe - fm.sharpe;
          const retDCls = dRetPp >= 0 ? "up" : "down";
          const mddDCls = dMddPp <= 0 ? "up" : "down";
          const shDCls = dSharpe >= 0 ? "up" : "down";
          diffHtml = `<span><strong>排隊機制 A/B 對照（${escHtml(modeLabels[state.rankMode] || state.rankMode)} vs FIFO 基準）：</strong>總回報差異 <strong class="${retDCls}">${dRetPp > 0 ? "+" : ""}${dRetPp.toFixed(2)} pp</strong>（FIFO ${fmtPct(fm.totalReturn, 2, true)}）· 最大回撤差異 <strong class="${mddDCls}">${dMddPp > 0 ? "+" : ""}${dMddPp.toFixed(2)} pp</strong>（FIFO -${(fm.maxDrawdown * 100).toFixed(2)}%）· Sharpe 差異 <strong class="${shDCls}">${dSharpe > 0 ? "+" : ""}${dSharpe.toFixed(2)}</strong></span>`;
        }
        if (state.sizingMode !== "equal_slot") {
          const eqSim = simulatePortfolioCurve(tape, { ...simOpts, rankMode: state.rankMode, sizingMode: "equal_slot" });
          const em = eqSim.metrics;
          const szRetPp = (m.totalReturn - em.totalReturn) * 100;
          const szMddPp = (m.maxDrawdown - em.maxDrawdown) * 100;
          const szSharpe = m.sharpe - em.sharpe;
          const szRetCls = szRetPp >= 0 ? "up" : "down";
          const szMddCls = szMddPp <= 0 ? "up" : "down";
          const szShCls = szSharpe >= 0 ? "up" : "down";
          diffHtml += `<br /><span><strong>倉位配置對照（${escHtml(sizingLabels[state.sizingMode] || state.sizingMode)} vs 等槽位）：</strong>總回報差異 <strong class="${szRetCls}">${szRetPp > 0 ? "+" : ""}${szRetPp.toFixed(2)} pp</strong>（等槽位 ${fmtPct(em.totalReturn, 2, true)}）· 最大回撤差異 <strong class="${szMddCls}">${szMddPp > 0 ? "+" : ""}${szMddPp.toFixed(2)} pp</strong>（等槽位 -${(em.maxDrawdown * 100).toFixed(2)}%）· Sharpe 差異 <strong class="${szShCls}">${szSharpe > 0 ? "+" : ""}${szSharpe.toFixed(2)}</strong></span>`;
        }
        elRankDiff.innerHTML = diffHtml;
      }

      if (elDiagBar) {
        const medAdtText = isFiniteNum(m.medianExecutedAdtM) && m.medianExecutedAdtM > 0
          ? `${m.medianExecutedAdtM.toLocaleString("en-US", { maximumFractionDigits: 1 })}M 港元`
          : "—";
        const medAtrText = isFiniteNum(m.medianExecutedAtrPct) && m.medianExecutedAtrPct > 0
          ? `${m.medianExecutedAtrPct.toFixed(2)}%`
          : "—";
        const impNote = m.avgImpactBps > 0 ? `（含 +${m.avgImpactBps.toFixed(1)} bps 衝擊）` : "（無額外衝擊）";
        const capNote = m.liquidityCappedTrades > 0
          ? `<span><strong>流動性縮倉：</strong>${m.liquidityCappedTrades.toLocaleString("en-US")} 筆</span>`
          : "";
        const concText = isFiniteNum(m.top5ProfitSharePct)
          ? `${m.top5ProfitSharePct.toFixed(1)}%（單一最大 ${isFiniteNum(m.top1ProfitSharePct) ? `${m.top1ProfitSharePct.toFixed(1)}%` : "—"}）`
          : "淨利潤非正";
        const fmtSignedSh = (v) => {
          const val = isFiniteNum(v) ? (v === 0 ? 0 : v) : 0;
          return val >= 0 ? `+${val.toFixed(2)}` : val.toFixed(2);
        };
        const wkShText = fmtSignedSh(m.weeklySharpe);
        const moShText = fmtSignedSh(m.monthlySharpe);
        const zeroDayText = `${(isFiniteNum(m.zeroReturnDayPct) ? m.zeroReturnDayPct : 0).toFixed(1)}%`;
        const chipsHtml = Array.isArray(sim.topContributors) && sim.topContributors.length > 0
          ? sim.topContributors
            .map((c) => `<span class="hkex-ps-contrib-chip">${escHtml(c.code)} <strong>+${escHtml(fmtHkd(c.netPnlHkd, 0))}</strong></span>`)
            .join("")
          : `<span class="q-muted-note">無正淨利潤貢獻標的</span>`;
        elDiagBar.innerHTML = `
          <div class="hkex-ps-diag-metrics">
            <span><strong>週／月頻 Sharpe：</strong>${escHtml(wkShText)} / ${escHtml(moShText)}</span>
            <span><strong>零變動日：</strong>${escHtml(zeroDayText)}</span>
            <span><strong>執行成交中位數 ADT20：</strong>${escHtml(medAdtText)}</span>
            <span><strong>執行中位數 ATR14：</strong>${escHtml(medAtrText)}</span>
            <span><strong>平均總成本：</strong>${m.avgTotalCostBps.toFixed(1)} bps${escHtml(impNote)}</span>
            ${capNote}
            <span><strong>前 5 大盈利股集中度：</strong>${escHtml(concText)}</span>
          </div>
          <div class="hkex-ps-diag-contribs">
            <span class="q-inline-label"><strong>前 5 大淨利潤貢獻：</strong></span>
            ${chipsHtml}
          </div>
        `;
      }

      elYearly.innerHTML = sim.yearlyReturns
        .map((y) => {
          const yCls = y.returnPct >= 0 ? "up" : "down";
          return `<tr>
            <th scope="row">${escHtml(y.year)}</th>
            <td>${escHtml(fmtHkd(y.startEquityHkd, 0))}</td>
            <td>${escHtml(fmtHkd(y.endEquityHkd, 0))}</td>
            <td class="${yCls}"><strong>${fmtPctDirect(y.returnPct, 2, true)}</strong></td>
            <td>${y.tradesClosed.toLocaleString("en-US")} 筆</td>
          </tr>`;
        })
        .join("") || `<tr><td colspan="5" style="text-align:center;">請至少選取 1 個策略</td></tr>`;

      requestAnimationFrame(() => {
        drawChart(sim);
        updateHud(state.hoverIdx);
      });
      return sim;
    }

    // Bind preset buttons
    for (const btn of presetBtns) {
      btn.addEventListener("click", () => {
        const key = btn.dataset.psPreset;
        if (key === "top4") state.selected = new Set(defaultTop4.length ? defaultTop4 : availIds.slice(0, 4));
        else if (key === "f7b") state.selected = new Set(availIds.includes("F7b_RS_NEW_HIGH") ? ["F7b_RS_NEW_HIGH"] : availIds.slice(0, 1));
        else if (key === "watch") state.selected = new Set(watchIds.length ? watchIds : availIds);
        syncPresetActive(key);
        syncCheckboxesFromState();
        recomputeAndRender();
      });
    }

    for (const inp of stratInputs) {
      inp.addEventListener("change", () => {
        if (inp.checked) state.selected.add(inp.value);
        else state.selected.delete(inp.value);
        syncPresetActive("");
        recomputeAndRender();
      });
    }

    [elCap, elSlots].forEach((el) => el.addEventListener("change", recomputeAndRender));
    [elCost, elBear, elPrice, elRankMode, elImpact, elPartCap, elSizing, elShowHsi, elShow2800]
      .filter(Boolean)
      .forEach((el) => el.addEventListener("change", recomputeAndRender));

    elCanvas.addEventListener("pointermove", (e) => {
      const lay = state.layout;
      if (!lay || !lay.n) return;
      const rect = elCanvas.getBoundingClientRect();
      const relX = e.clientX - rect.left - lay.padL;
      const idx = Math.max(0, Math.min(lay.n - 1, Math.round((relX / Math.max(lay.plotW, 1)) * (lay.n - 1))));
      if (idx !== state.hoverIdx) {
        state.hoverIdx = idx;
        drawChart(state.lastSim);
        updateHud(idx);
      }
    });
    elCanvas.addEventListener("pointerleave", () => {
      state.hoverIdx = -1;
      drawChart(state.lastSim);
      updateHud(-1);
    });

    const onResize = () => {
      if (state.lastSim) drawChart(state.lastSim);
    };
    window.addEventListener("resize", onResize);

    recomputeAndRender();

    return {
      setCostBps(bps) {
        const val = Number(bps) === 75 || Number(bps) === 100 ? Number(bps) : 50;
        elCost.value = String(val);
        recomputeAndRender();
      },
      redraw: onResize,
      getLastResult: () => state.lastSim,
      destroy() {
        window.removeEventListener("resize", onResize);
      },
    };
  }

  const api = {
    DEFAULT_ALPHA_TOP4,
    RANK_MODES,
    IMPACT_MODES,
    SIZING_MODES,
    calcLiqScoreInt,
    calcTargetAlloc,
    simulatePortfolioCurve,
    renderPortfolioSimulator,
  };

  if (typeof window !== "undefined") {
    window.HKEXPortfolioSim = api;
  } else if (typeof globalThis !== "undefined") {
    globalThis.HKEXPortfolioSim = api;
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})();
