/**
 * Browser-Side Institutional RSI Triple-Top / Triple-Bottom Divergence Engine
 * Mirrors scripts/update_hkex_rsi_divergence.py math verbatim.
 * Live zero-proxy CORS HK K-lines via proxy.finance.qq.com.
 */
(function () {
  "use strict";

  function r2(val) {
    if (val == null || !Number.isFinite(val)) return null;
    return Math.round(val * 100) / 100;
  }

  function round3(val) {
    if (val == null || !Number.isFinite(val)) return null;
    return Math.round(val * 1000) / 1000;
  }

  function rp(val) {
    if (val == null || !Number.isFinite(val)) return null;
    if (val < 1) return Math.round(val * 10000) / 10000;
    if (val < 10) return Math.round(val * 1000) / 1000;
    return Math.round(val * 100) / 100;
  }

  function calcSma(values, period) {
    const out = new Array(values.length).fill(null);
    if (values.length < period) return out;
    let sum = 0;
    for (let i = 0; i < period; i += 1) sum += values[i];
    out[period - 1] = sum / period;
    for (let i = period; i < values.length; i += 1) {
      sum += values[i] - values[i - period];
      out[i] = sum / period;
    }
    return out;
  }

  function calcEma(values, period) {
    const out = new Array(values.length).fill(null);
    if (values.length < period) return out;
    const k = 2 / (period + 1);
    let sum = 0;
    for (let i = 0; i < period; i += 1) sum += values[i];
    let ema = sum / period;
    out[period - 1] = ema;
    for (let i = period; i < values.length; i += 1) {
      ema = values[i] * k + ema * (1 - k);
      out[i] = ema;
    }
    return out;
  }

  function calcRsi(closes, period = 14) {
    const n = closes.length;
    const out = new Array(n).fill(null);
    if (n <= period) return out;
    let gains = 0;
    let losses = 0;
    for (let i = 1; i <= period; i += 1) {
      const d = closes[i] - closes[i - 1];
      if (d >= 0) gains += d;
      else losses -= d;
    }
    let avgG = gains / period;
    let avgL = losses / period;
    out[period] = avgL === 0 ? 100 : 100 - 100 / (1 + avgG / avgL);
    for (let i = period + 1; i < n; i += 1) {
      const d = closes[i] - closes[i - 1];
      avgG = (avgG * (period - 1) + (d > 0 ? d : 0)) / period;
      avgL = (avgL * (period - 1) + (d < 0 ? -d : 0)) / period;
      out[i] = avgL === 0 ? 100 : 100 - 100 / (1 + avgG / avgL);
    }
    return out;
  }

  function calcMacd(closes) {
    const n = closes.length;
    const ema12 = calcEma(closes, 12);
    const ema26 = calcEma(closes, 26);
    const dif = new Array(n).fill(null);
    const dea = new Array(n).fill(null);
    const hist = new Array(n).fill(null);
    const validVals = [];
    const validIdx = [];
    for (let i = 0; i < n; i += 1) {
      if (ema12[i] != null && ema26[i] != null) {
        const v = ema12[i] - ema26[i];
        dif[i] = v;
        validVals.push(v);
        validIdx.push(i);
      }
    }
    const deaSub = calcEma(validVals, 9);
    for (let j = 0; j < validIdx.length; j += 1) {
      if (deaSub[j] != null) {
        const idx = validIdx[j];
        dea[idx] = deaSub[j];
        hist[idx] = (dif[idx] - deaSub[j]) * 2;
      }
    }
    return { dif, dea, hist };
  }

  function isoWeekKey(dateStr) {
    const p = String(dateStr).split("-");
    const dt = new Date(Date.UTC(parseInt(p[0], 10), parseInt(p[1], 10) - 1, parseInt(p[2], 10)));
    const dayNum = dt.getUTCDay() || 7;
    dt.setUTCDate(dt.getUTCDate() + 4 - dayNum);
    const yearStart = new Date(Date.UTC(dt.getUTCFullYear(), 0, 1));
    const weekNo = Math.ceil(((dt - yearStart) / 86400000 + 1) / 7);
    return `${dt.getUTCFullYear()}-W${String(weekNo).padStart(2, "0")}`;
  }

  function resampleWeekly(bars) {
    const map = new Map();
    const order = [];
    for (let i = 0; i < bars.length; i += 1) {
      const b = bars[i];
      const key = isoWeekKey(b[0]);
      if (!map.has(key)) {
        map.set(key, [b[0], b[1], b[2], b[3], b[4], b[5] || 0]);
        order.push(key);
      } else {
        const w = map.get(key);
        w[0] = b[0];
        if (b[2] > w[2]) w[2] = b[2];
        if (b[3] < w[3]) w[3] = b[3];
        w[4] = b[4];
        w[5] += b[5] || 0;
      }
    }
    return order.map((k) => map.get(k));
  }

  function findPivots(bars, rsi, kind = "high", left = 5, right = 5, minIdx = 35) {
    const n = bars.length;
    const pivots = [];
    const startI = Math.max(left, minIdx);
    for (let i = startI; i < n - right; i += 1) {
      if (rsi[i] == null) continue;
      if (kind === "high") {
        const val = bars[i][2];
        let winAll = -Infinity;
        let winLeft = -Infinity;
        for (let j = i - left; j <= i + right; j += 1) if (bars[j][2] > winAll) winAll = bars[j][2];
        for (let j = i - left; j < i; j += 1) if (bars[j][2] > winLeft) winLeft = bars[j][2];
        if (val >= winAll && val > winLeft) {
          let rMax = -Infinity;
          for (let k = Math.max(0, i - 2); k < Math.min(n, i + 3); k += 1) {
            if (rsi[k] != null && rsi[k] > rMax) rMax = rsi[k];
          }
          if (Number.isFinite(rMax)) pivots.push({ i, price: val, rsi: rMax, confirmed: true });
        }
      } else {
        const val = bars[i][3];
        let winAll = Infinity;
        let winLeft = Infinity;
        for (let j = i - left; j <= i + right; j += 1) if (bars[j][3] < winAll) winAll = bars[j][3];
        for (let j = i - left; j < i; j += 1) if (bars[j][3] < winLeft) winLeft = bars[j][3];
        if (val <= winAll && val < winLeft) {
          let rMin = Infinity;
          for (let k = Math.max(0, i - 2); k < Math.min(n, i + 3); k += 1) {
            if (rsi[k] != null && rsi[k] < rMin) rMin = rsi[k];
          }
          if (Number.isFinite(rMin)) pivots.push({ i, price: val, rsi: rMin, confirmed: true });
        }
      }
    }

    if (n > startI + 2) {
      let best = null;
      for (let i = Math.max(startI, n - right); i < n; i += 1) {
        if (rsi[i] == null) continue;
        if (kind === "high") {
          const val = bars[i][2];
          let winMax = -Infinity;
          for (let j = i - left; j < n; j += 1) if (bars[j][2] > winMax) winMax = bars[j][2];
          if (val >= winMax) {
            let rMax = -Infinity;
            for (let k = Math.max(0, i - 2); k < Math.min(n, i + 3); k += 1) {
              if (rsi[k] != null && rsi[k] > rMax) rMax = rsi[k];
            }
            if (Number.isFinite(rMax) && (best == null || val >= best.price)) {
              best = { i, price: val, rsi: rMax, confirmed: false };
            }
          }
        } else {
          const val = bars[i][3];
          let winMin = Infinity;
          for (let j = i - left; j < n; j += 1) if (bars[j][3] < winMin) winMin = bars[j][3];
          if (val <= winMin) {
            let rMin = Infinity;
            for (let k = Math.max(0, i - 2); k < Math.min(n, i + 3); k += 1) {
              if (rsi[k] != null && rsi[k] < rMin) rMin = rsi[k];
            }
            if (Number.isFinite(rMin) && (best == null || val <= best.price)) {
              best = { i, price: val, rsi: rMin, confirmed: false };
            }
          }
        }
      }
      if (best && (!pivots.length || best.i - pivots[pivots.length - 1].i >= Math.max(3, left))) {
        pivots.push(best);
      }
    }
    return pivots;
  }

  function lineClear(bars, rsi, i1, p1, r1, i2, p2, r2, kind) {
    const span = i2 - i1;
    if (span <= 1) return true;
    for (let m = i1 + 1; m < i2; m += 1) {
      const frac = (m - i1) / span;
      const pLine = p1 + (p2 - p1) * frac;
      const rLine = r1 + (r2 - r1) * frac;
      if (kind === "top") {
        if (bars[m][2] > pLine * 1.018) return false;
        if (rsi[m] != null && rsi[m] > rLine + 3.5) return false;
      } else {
        if (bars[m][3] < pLine * 0.982) return false;
        if (rsi[m] != null && rsi[m] < rLine - 3.5) return false;
      }
    }
    return true;
  }

  function avgVolAround(bars, idx) {
    const lo = Math.max(0, idx - 1);
    const hi = Math.min(bars.length, idx + 2);
    let s = 0;
    let c = 0;
    for (let m = lo; m < hi; m += 1) {
      s += bars[m][5] || 0;
      c += 1;
    }
    return c ? s / c : 0;
  }

  function macdExtremum(dif, hist, idx, kind) {
    const lo = Math.max(0, idx - 2);
    const hi = Math.min(dif.length, idx + 3);
    let dBest = null;
    let hBest = null;
    for (let m = lo; m < hi; m += 1) {
      if (dif[m] != null) dBest = dBest == null ? dif[m] : (kind === "top" ? Math.max(dBest, dif[m]) : Math.min(dBest, dif[m]));
      if (hist[m] != null) hBest = hBest == null ? hist[m] : (kind === "top" ? Math.max(hBest, hist[m]) : Math.min(hBest, hist[m]));
    }
    return { d: dBest, h: hBest };
  }

  function computeGrade(score) {
    if (score >= 82) return "S";
    if (score >= 68) return "A";
    if (score >= 54) return "B";
    return "C";
  }

  function detectTriple(bars, rsi, dif, hist, kind, tf, opts = {}) {
    const n = bars.length;
    const isDay = tf === "day";
    const left = opts.pivotWindow != null ? opts.pivotWindow : (isDay ? 5 : 3);
    const right = left;
    const minIdx = opts.minIdx != null ? opts.minIdx : Math.min(n - 20, isDay ? 35 : 20);
    const minSep = isDay ? Math.max(5, left + 2) : Math.max(3, left + 1);
    const maxSep = isDay ? 85 : 32;
    const maxSpan = isDay ? 190 : 65;
    const maxAge = opts.maxAge != null ? opts.maxAge : (isDay ? 15 : 5);
    const minSwing = isDay ? 0.03 : 0.045;
    const minRsiSpread = opts.minRsiSpread != null ? opts.minRsiSpread : 7.5;
    const minRsiSwing = opts.minRsiSpread != null ? Math.min(6.0, opts.minRsiSpread * 0.75) : 6.0;
    const avgTo20M = opts.avgTo20M != null ? opts.avgTo20M : 0;

    const pivs = findPivots(bars, rsi, kind === "top" ? "high" : "low", left, right, minIdx);
    if (pivs.length < 3) return null;

    const closeNow = bars[n - 1][4];
    const rsiNow = rsi[n - 1] != null ? rsi[n - 1] : 50;
    let best = null;
    let bestRank = -9999;

    for (let k = pivs.length - 1; k >= 2; k -= 1) {
      const p3Obj = pivs[k];
      const i3 = p3Obj.i;
      const p3 = p3Obj.price;
      const r3 = p3Obj.rsi;
      const conf3 = p3Obj.confirmed;
      const age = n - 1 - i3;
      if (age > maxAge) break;
      if (kind === "top" && closeNow > p3 * 1.015) continue;
      if (kind === "bottom" && closeNow < p3 * 0.985) continue;

      for (let j = k - 1; j >= 1; j -= 1) {
        const p2Obj = pivs[j];
        const i2 = p2Obj.i;
        const p2 = p2Obj.price;
        const r2v = p2Obj.rsi;
        if (i3 - i2 < minSep) continue;
        if (i3 - i2 > maxSep) break;

        for (let a = j - 1; a >= 0; a -= 1) {
          const p1Obj = pivs[a];
          const i1 = p1Obj.i;
          const p1 = p1Obj.price;
          const r1 = p1Obj.rsi;
          if (i2 - i1 < minSep) continue;
          if (i2 - i1 > maxSep || i3 - i1 > maxSpan) break;

          let activeCnt = 0;
          for (let m = i1; m <= i3; m += 1) if ((bars[m][5] || 0) > 0) activeCnt += 1;
          if (activeCnt / (i3 - i1 + 1) < 0.7) continue;

          let geometry;
          let neckline;
          let broken;
          let turned;
          let inv;
          let tgt;
          let valleys;
          let spread;
          let extremeOrigin;
          let nearOrigin;

          if (kind === "top") {
            if (!(p2 >= p1 * 0.992 && p3 >= p2 * 0.992 && p3 > p1 * 1.01)) continue;
            if (!(r1 >= 63 && r2v >= 46 && r1 > r2v + 2 && r2v > r3 + 2 && r1 - r3 >= minRsiSpread)) continue;
            if (!lineClear(bars, rsi, i1, p1, r1, i2, p2, r2v, "top") || !lineClear(bars, rsi, i2, p2, r2v, i3, p3, r3, "top")) continue;

            let t1Idx = i1 + 1;
            let t2Idx = i2 + 1;
            for (let m = i1 + 2; m < i2; m += 1) if (bars[m][3] < bars[t1Idx][3]) t1Idx = m;
            for (let m = i2 + 2; m < i3; m += 1) if (bars[m][3] < bars[t2Idx][3]) t2Idx = m;
            const t1P = bars[t1Idx][3];
            const t2P = bars[t2Idx][3];
            if ((p1 - t1P) / p1 < minSwing || (p2 - t2P) / p2 < minSwing) continue;

            let rt1 = Infinity;
            let rt2 = Infinity;
            for (let m = i1 + 1; m < i2; m += 1) if (rsi[m] != null && rsi[m] < rt1) rt1 = rsi[m];
            for (let m = i2 + 1; m < i3; m += 1) if (rsi[m] != null && rsi[m] < rt2) rt2 = rsi[m];
            if (r1 - rt1 < minRsiSwing || r2v - rt2 < minRsiSwing) continue;

            geometry = p3 > p2 && p2 > p1 ? "strict" : "plateau";
            neckline = Math.min(t1P, t2P);
            broken = closeNow < neckline;
            turned = rsiNow < r3 - 2;
            inv = p3 * 1.015;
            tgt = Math.max(0.001, neckline - (Math.max(p1, p2, p3) - neckline));
            valleys = [
              { date: bars[t1Idx][0], price: rp(t1P), rsi: r2(rsi[t1Idx]) },
              { date: bars[t2Idx][0], price: rp(t2P), rsi: r2(rsi[t2Idx]) },
            ];
            spread = r1 - r3;
            extremeOrigin = r1 >= 72;
            nearOrigin = r1 >= 68;
          } else {
            if (!(p2 <= p1 * 1.008 && p3 <= p2 * 1.008 && p3 < p1 * 0.99)) continue;
            if (!(r1 <= 37 && r2v <= 54 && r3 <= 58 && r2v > r1 + 2 && r3 > r2v + 2 && r3 - r1 >= minRsiSpread)) continue;
            if (!lineClear(bars, rsi, i1, p1, r1, i2, p2, r2v, "bottom") || !lineClear(bars, rsi, i2, p2, r2v, i3, p3, r3, "bottom")) continue;

            let h1Idx = i1 + 1;
            let h2Idx = i2 + 1;
            for (let m = i1 + 2; m < i2; m += 1) if (bars[m][2] > bars[h1Idx][2]) h1Idx = m;
            for (let m = i2 + 2; m < i3; m += 1) if (bars[m][2] > bars[h2Idx][2]) h2Idx = m;
            const h1P = bars[h1Idx][2];
            const h2P = bars[h2Idx][2];
            if ((h1P - p1) / p1 < minSwing || (h2P - p2) / p2 < minSwing) continue;

            let rh1 = -Infinity;
            let rh2 = -Infinity;
            for (let m = i1 + 1; m < i2; m += 1) if (rsi[m] != null && rsi[m] > rh1) rh1 = rsi[m];
            for (let m = i2 + 1; m < i3; m += 1) if (rsi[m] != null && rsi[m] > rh2) rh2 = rsi[m];
            if (rh1 - r1 < minRsiSwing || rh2 - r2v < minRsiSwing) continue;

            geometry = p3 < p2 && p2 < p1 ? "strict" : "plateau";
            neckline = Math.max(h1P, h2P);
            broken = closeNow > neckline;
            turned = rsiNow > r3 + 2;
            inv = p3 * 0.985;
            tgt = neckline + (neckline - Math.min(p1, p2, p3));
            valleys = [
              { date: bars[h1Idx][0], price: rp(h1P), rsi: r2(rsi[h1Idx]) },
              { date: bars[h2Idx][0], price: rp(h2P), rsi: r2(rsi[h2Idx]) },
            ];
            spread = r3 - r1;
            extremeOrigin = r1 <= 28;
            nearOrigin = r1 <= 32;
          }

          const status = broken ? "neckline_broken" : (conf3 && turned ? "confirmed" : "forming");
          const risk = Math.max(Math.abs(inv - closeNow), closeNow * 0.005);
          const rr = risk > 0 ? Math.round((Math.abs(tgt - closeNow) / risk) * 100) / 100 : 0;

          const v1 = avgVolAround(bars, i1);
          const v2 = avgVolAround(bars, i2);
          const v3 = avgVolAround(bars, i3);
          const volExhaustion = v1 > 0 && v3 < v1;

          const m1 = macdExtremum(dif, hist, i1, kind);
          const m2 = macdExtremum(dif, hist, i2, kind);
          const m3 = macdExtremum(dif, hist, i3, kind);
          let macdCoDiv = false;
          if (kind === "top") {
            macdCoDiv =
              (m1.d != null && m3.d != null && m1.d > m3.d && (m2.d == null || m1.d >= m2.d * 0.95 || m2.d >= m3.d)) ||
              (m1.h != null && m3.h != null && m1.h > m3.h && m1.h > 0);
          } else {
            macdCoDiv =
              (m1.d != null && m3.d != null && m3.d > m1.d && (m2.d == null || m2.d >= m1.d * 0.95 || m3.d >= m2.d)) ||
              (m1.h != null && m3.h != null && m3.h > m1.h && m1.h < 0);
          }

          const leg1 = i2 - i1;
          const leg2 = i3 - i2;
          const balanced = Math.min(leg1, leg2) / Math.max(leg1, leg2) >= 0.35;

          const ptsRsi = Math.min(25, (spread / 25) * 25);
          const ptsOrig = extremeOrigin ? 15 : (nearOrigin ? 11 : 7);
          const ptsStruct = (geometry === "strict" ? 6 : 3) + (status === "neckline_broken" ? 10 : (status === "confirmed" ? 6 : 3)) + (balanced ? 4 : 0);
          const ptsConf = (macdCoDiv ? 9 : 0) + (volExhaustion ? 7 : 0);
          const ptsLiq = avgTo20M >= 10 ? 10 : (avgTo20M >= 2 ? 7 : (avgTo20M >= 1 ? 5 : (avgTo20M < 0.3 ? -6 : 1)));
          const ptsFresh = age <= 3 ? 5 : (age <= 7 ? 3 : 1);
          const score = Math.round(Math.max(0, Math.min(100, ptsRsi + ptsOrig + ptsStruct + ptsConf + ptsLiq + ptsFresh)));

          const rank = ptsRsi + ptsOrig + (status === "neckline_broken" ? 10 : (conf3 ? 5 : 0)) - age * 0.45;
          if (rank > bestRank) {
            bestRank = rank;
            best = {
              pattern: `triple_${kind}`,
              direction: kind === "top" ? "bearish" : "bullish",
              tf,
              geometry,
              status,
              confirmed3: conf3,
              age,
              spanBars: i3 - i1,
              pivots: [
                { date: bars[i1][0], price: rp(p1), rsi: r2(r1), vol: Math.round(v1), macdDif: round3(m1.d), confirmed: true },
                { date: bars[i2][0], price: rp(p2), rsi: r2(r2v), vol: Math.round(v2), macdDif: round3(m2.d), confirmed: true },
                { date: bars[i3][0], price: rp(p3), rsi: r2(r3), vol: Math.round(v3), macdDif: round3(m3.d), confirmed: conf3 },
              ],
              valleys,
              priceDeltaPct: p1 > 0 ? r2(((p3 - p1) / p1) * 100) : 0,
              rsiSpread: r2(r3 - r1),
              absRsiSpread: r2(spread),
              neckline: rp(neckline),
              distNecklinePct: neckline > 0 ? r2(((closeNow - neckline) / neckline) * 100) : 0,
              necklineBroken: broken,
              rsiTurned: turned,
              invalidation: rp(inv),
              target: rp(tgt),
              riskReward: rr,
              macdCoDiv,
              volExhaustion,
              mtfResonance: false,
              divScore: score,
              grade: computeGrade(score),
              scoreBreakdown: {
                rsiSpread: Math.round(ptsRsi * 10) / 10,
                origin: ptsOrig,
                structure: ptsStruct,
                confirm: ptsConf,
                liqFresh: ptsLiq + ptsFresh,
              },
            };
          }
        }
      }
    }
    return best;
  }

  function analyzeBars(bars, opts = {}) {
    const tf = opts.tf || "day";
    const rsiPeriod = opts.rsiPeriod || 14;
    const pivotWindow = opts.pivotWindow || (tf === "day" ? 5 : 3);
    const minRsiSpread = opts.minRsiSpread != null ? opts.minRsiSpread : 7.5;
    const seriesBars = tf === "week" ? resampleWeekly(bars) : bars;
    const closes = seriesBars.map((b) => b[4]);
    const rsi = calcRsi(closes, rsiPeriod);
    const macd = calcMacd(closes);
    const sma20 = calcSma(closes, 20);
    const sma50 = calcSma(closes, 50);
    const sma200 = calcSma(closes, 200);

    const last20 = bars.slice(-20);
    const avgTo20M = opts.avgTo20M != null
      ? opts.avgTo20M
      : (last20.reduce((acc, b) => acc + b[4] * (b[5] || 0), 0) / Math.max(1, last20.length)) / 1e6;

    const top = detectTriple(seriesBars, rsi, macd.dif, macd.hist, "top", tf, {
      pivotWindow,
      minRsiSpread,
      avgTo20M,
      minIdx: Math.min(Math.max(10, rsiPeriod + 3), tf === "day" ? 35 : 20),
    });
    const bottom = detectTriple(seriesBars, rsi, macd.dif, macd.hist, "bottom", tf, {
      pivotWindow,
      minRsiSpread,
      avgTo20M,
      minIdx: Math.min(Math.max(10, rsiPeriod + 3), tf === "day" ? 35 : 20),
    });

    return {
      bars: seriesBars,
      rsi,
      macd,
      sma20,
      sma50,
      sma200,
      top,
      bottom,
      avgTo20M: r2(avgTo20M),
    };
  }

  async function fetchHkLiveKlines(code5, count = 400) {
    const code = String(code5).replace(/\.HK$/i, "").replace(/^hk/i, "").padStart(5, "0");
    const url = `https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param=hk${code},day,,,${count},qfq`;
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 12000);
    try {
      const res = await fetch(url, { signal: ctrl.signal, cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const d = await res.json();
      const node = d && d.data ? d.data[`hk${code}`] : null;
      const raw = node ? node.qfqday || node.day || [] : [];
      const bars = [];
      for (let i = 0; i < raw.length; i += 1) {
        const row = raw[i];
        if (!Array.isArray(row) || row.length < 6) continue;
        const o = parseFloat(row[1]);
        const c = parseFloat(row[2]);
        const h = parseFloat(row[3]);
        const l = parseFloat(row[4]);
        const v = Math.max(0, Math.round(parseFloat(row[5]) || 0));
        if (Number.isFinite(o) && Number.isFinite(c) && o > 0 && c > 0 && h > 0 && l > 0) {
          bars.push([String(row[0]), o, Math.max(h, l), Math.min(h, l), c, v]);
        }
      }
      if (bars.length < 40) throw new Error(`${code}.HK 歷史 K 線不足（${bars.length} 根）`);
      return bars;
    } finally {
      clearTimeout(timer);
    }
  }

  window.RsiDivergenceEngine = {
    calcSma,
    calcEma,
    calcRsi,
    calcMacd,
    resampleWeekly,
    findPivots,
    lineClear,
    detectTriple,
    analyzeBars,
    fetchHkLiveKlines,
  };
})();
