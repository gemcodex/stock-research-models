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

  function calcAtr(bars, period = 14) {
    const n = bars.length;
    const out = new Array(n).fill(null);
    if (n <= period) return out;
    const trs = [bars[0][2] - bars[0][3]];
    for (let i = 1; i < n; i += 1) {
      const h = bars[i][2];
      const l = bars[i][3];
      const prevC = bars[i - 1][4];
      trs.push(Math.max(h - l, Math.abs(h - prevC), Math.abs(l - prevC)));
    }
    let atr = 0;
    for (let i = 1; i <= period; i += 1) atr += trs[i];
    atr /= period;
    out[period] = atr;
    for (let i = period + 1; i < n; i += 1) {
      atr = (atr * (period - 1) + trs[i]) / period;
      out[i] = atr;
    }
    return out;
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

  function findPivots(bars, rsi, kind = "high", left = 3, right = 2, minIdx = 25, rWin = 1) {
    const n = bars.length;
    const pivots = [];
    const startI = Math.max(left, minIdx);

    const pickRsi = (idx) => {
      if (rWin <= 0) return rsi[idx] != null ? rsi[idx] : null;
      let best = kind === "high" ? -Infinity : Infinity;
      let found = false;
      for (let k = Math.max(0, idx - rWin); k < Math.min(n, idx + rWin + 1); k += 1) {
        if (rsi[k] != null) {
          found = true;
          if (kind === "high") {
            if (rsi[k] > best) best = rsi[k];
          } else if (rsi[k] < best) {
            best = rsi[k];
          }
        }
      }
      return found ? best : null;
    };

    for (let i = startI; i < n - right; i += 1) {
      if (rsi[i] == null) continue;
      if (kind === "high") {
        const val = bars[i][2];
        let winAll = -Infinity;
        let winLeft = -Infinity;
        for (let j = i - left; j <= i + right; j += 1) if (bars[j][2] > winAll) winAll = bars[j][2];
        for (let j = i - left; j < i; j += 1) if (bars[j][2] > winLeft) winLeft = bars[j][2];
        if (val >= winAll && val > winLeft) {
          const rv = pickRsi(i);
          if (rv != null) pivots.push({ i, price: val, close: bars[i][4], rsi: rv, confirmed: true });
        }
      } else {
        const val = bars[i][3];
        let winAll = Infinity;
        let winLeft = Infinity;
        for (let j = i - left; j <= i + right; j += 1) if (bars[j][3] < winAll) winAll = bars[j][3];
        for (let j = i - left; j < i; j += 1) if (bars[j][3] < winLeft) winLeft = bars[j][3];
        if (val <= winAll && val < winLeft) {
          const rv = pickRsi(i);
          if (rv != null) pivots.push({ i, price: val, close: bars[i][4], rsi: rv, confirmed: true });
        }
      }
    }

    if (n > startI + 2) {
      let best = null;
      for (let i = Math.max(startI, n - right); i < n; i += 1) {
        if (rsi[i] == null) continue;
        const loWin = Math.max(0, i - left);
        if (kind === "high") {
          const val = bars[i][2];
          let winMax = -Infinity;
          for (let j = loWin; j < n; j += 1) if (bars[j][2] > winMax) winMax = bars[j][2];
          if (val >= winMax) {
            const rv = pickRsi(i);
            if (rv != null && (best == null || val >= best.price)) {
              best = { i, price: val, close: bars[i][4], rsi: rv, confirmed: false };
            }
          }
        } else {
          const val = bars[i][3];
          let winMin = Infinity;
          for (let j = loWin; j < n; j += 1) if (bars[j][3] < winMin) winMin = bars[j][3];
          if (val <= winMin) {
            const rv = pickRsi(i);
            if (rv != null && (best == null || val <= best.price)) {
              best = { i, price: val, close: bars[i][4], rsi: rv, confirmed: false };
            }
          }
        }
      }
      if (best && (!pivots.length || best.i - pivots[pivots.length - 1].i >= Math.max(2, left))) {
        pivots.push(best);
      }
    }
    return pivots;
  }

  function lineClear(bars, rsi, i1, p1, r1, i2, p2, r2, kind, useClose = false, pTol = 0.022, rTol = 4.0) {
    const span = i2 - i1;
    if (span <= 1) return true;
    const pxCol = useClose ? 4 : (kind === "top" ? 2 : 3);
    for (let m = i1 + 1; m < i2; m += 1) {
      const frac = (m - i1) / span;
      const pLine = p1 + (p2 - p1) * frac;
      const rLine = r1 + (r2 - r1) * frac;
      if (kind === "top") {
        if (bars[m][pxCol] > pLine * (1 + pTol)) return false;
        if (rsi[m] != null && rsi[m] > rLine + rTol) return false;
      } else {
        if (bars[m][pxCol] < pLine * (1 - pTol)) return false;
        if (rsi[m] != null && rsi[m] < rLine - rTol) return false;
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

  function computeEntryZone(tf, age, movePct) {
    if (tf === "day") {
      if (age <= 2 && movePct <= 4.0) return "sweet_spot";
      if (age <= 4 && movePct <= 6.5) return "early";
      return "chasing";
    }
    if (age <= 1 && movePct <= 5.0) return "sweet_spot";
    if (age <= 1 && movePct <= 8.5) return "early";
    return "chasing";
  }

  function detectTriple(bars, rsi, dif, hist, kind, tf, opts = {}) {
    const n = bars.length;
    if (n < 3 || rsi[n - 1] == null) return null;
    const isDay = tf === "day";
    const rsiPeriod = opts.rsiPeriod != null ? opts.rsiPeriod : 14;
    const isFast = rsiPeriod <= 9;
    const antiChase = opts.antiChase !== false;
    const atrPct = opts.atrPct != null ? opts.atrPct : 2.5;
    const left = opts.pivotWindow != null ? opts.pivotWindow : (isDay ? 3 : 2);
    const right = opts.rightWindow != null ? opts.rightWindow : (isDay ? (left <= 2 ? 1 : (left <= 3 ? 2 : 3)) : 1);
    const minIdx = opts.minIdx != null ? opts.minIdx : (isDay ? Math.max(20, rsiPeriod + 6) : Math.max(16, rsiPeriod + 4));
    const minSep = isDay ? Math.max(3, left + 1) : Math.max(2, left + 1);
    const maxSep = isDay ? 85 : 30;
    const maxSpan = isDay ? 180 : 60;
    const rWin = isDay ? 1 : 0;
    const minSwing = isDay ? 0.02 : 0.035;
    const closeWickTol = isDay ? 0.022 : 0.035;

    const maxAge = antiChase
      ? (opts.maxAge != null ? opts.maxAge : (isDay ? (isFast ? 5 : 6) : 2))
      : (opts.maxAge != null ? opts.maxAge : (isDay ? 20 : 6));
    const r1BotMax = isFast ? 36.0 : 40.0;
    const r1TopMin = isFast ? 64.0 : 60.0;
    const rStep = isFast ? 1.5 : 1.2;
    const defaultSpread = isFast ? 6.5 : 5.5;
    const minRsiSpread = opts.minRsiSpread != null ? opts.minRsiSpread : defaultSpread;
    const baseRsiSwing = isDay ? (isFast ? 5.0 : 4.0) : (isFast ? 5.0 : 4.5);
    const minRsiSwing = (opts.minRsiSpread != null && opts.minRsiSpread < defaultSpread)
      ? Math.min(baseRsiSwing, opts.minRsiSpread * 0.75)
      : baseRsiSwing;
    const maxMove = antiChase
      ? (isDay ? Math.min(10.5, Math.max(7.0, (atrPct || 2.5) * 2.4)) : Math.min(13.0, Math.max(9.0, (atrPct || 2.5) * 3.2)))
      : Infinity;
    const rsiCapBot = antiChase ? (isDay ? 55.0 : 54.0) : 100;
    const rsiCapTop = antiChase ? (isDay ? 45.0 : 46.0) : 0;
    const avgTo20M = opts.avgTo20M != null ? opts.avgTo20M : 0;

    const closeNow = bars[n - 1][4];
    const rsiNow = rsi[n - 1];
    if (antiChase && kind === "bottom" && rsiNow > rsiCapBot) return null;
    if (antiChase && kind === "top" && rsiNow < rsiCapTop) return null;

    const pivs = findPivots(bars, rsi, kind === "top" ? "high" : "low", left, right, minIdx, rWin);
    if (pivs.length < 3) return null;

    let best = null;
    let bestRank = -9999;

    for (let k = pivs.length - 1; k >= 2; k -= 1) {
      const p3Obj = pivs[k];
      const i3 = p3Obj.i;
      const p3 = p3Obj.price;
      const c3 = p3Obj.close;
      const r3 = p3Obj.rsi;
      const conf3 = p3Obj.confirmed;
      const age = n - 1 - i3;
      if (age > maxAge) break;

      for (let j = k - 1; j >= 1; j -= 1) {
        const p2Obj = pivs[j];
        const i2 = p2Obj.i;
        const p2 = p2Obj.price;
        const c2 = p2Obj.close;
        const r2v = p2Obj.rsi;
        if (i3 - i2 < minSep) continue;
        if (i3 - i2 > maxSep) break;

        for (let a = j - 1; a >= 0; a -= 1) {
          const p1Obj = pivs[a];
          const i1 = p1Obj.i;
          const p1 = p1Obj.price;
          const c1 = p1Obj.close;
          const r1 = p1Obj.rsi;
          if (i2 - i1 < minSep) continue;
          if (i2 - i1 > maxSep || i3 - i1 > maxSpan) break;

          let activeCnt = 0;
          for (let m = i1; m <= i3; m += 1) if ((bars[m][5] || 0) > 0) activeCnt += 1;
          if (activeCnt / (i3 - i1 + 1) < 0.7) continue;

          let wickOk;
          let a1;
          let a2;
          let a3;
          let moveFromP3Pct;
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
            wickOk = p2 >= p1 * 0.992 && p3 >= p2 * 0.992 && p3 > p1 * 1.008;
            const closeOk = !wickOk && c3 > c2 && c2 > c1 && c3 > c1 * 1.008 && p3 >= p1 * 0.995 && p3 >= p2 * (1 - closeWickTol);
            if (!(wickOk || closeOk)) continue;
            a1 = wickOk ? p1 : c1;
            a2 = wickOk ? p2 : c2;
            a3 = wickOk ? p3 : c3;
            if (closeNow > a3 * 1.015) continue;
            moveFromP3Pct = a3 > 0 ? ((a3 - closeNow) / a3) * 100 : 0;
            if (antiChase && moveFromP3Pct > maxMove) continue;
            if (!(r1 >= r1TopMin && r2v >= 45 && r3 >= 42 && r1 > r2v + rStep && r2v > r3 + rStep && r1 - r3 >= minRsiSpread)) continue;
            if (rsi[i1] == null || rsi[i3] == null || rsi[i1] - rsi[i3] < minRsiSpread * 0.45) continue;
            if (!lineClear(bars, rsi, i1, a1, r1, i2, a2, r2v, "top", !wickOk) || !lineClear(bars, rsi, i2, a2, r2v, i3, a3, r3, "top", !wickOk)) continue;

            let t1Idx = i1 + 1;
            let t2Idx = i2 + 1;
            for (let m = i1 + 2; m < i2; m += 1) if (bars[m][3] < bars[t1Idx][3]) t1Idx = m;
            for (let m = i2 + 2; m < i3; m += 1) if (bars[m][3] < bars[t2Idx][3]) t2Idx = m;
            const t1P = bars[t1Idx][3];
            const t2P = bars[t2Idx][3];
            if ((a1 - t1P) / a1 < minSwing || (a2 - t2P) / a2 < minSwing) continue;

            let rt1 = Infinity;
            let rt2 = Infinity;
            for (let m = i1 + 1; m < i2; m += 1) if (rsi[m] != null && rsi[m] < rt1) rt1 = rsi[m];
            for (let m = i2 + 1; m < i3; m += 1) if (rsi[m] != null && rsi[m] < rt2) rt2 = rsi[m];
            if (!Number.isFinite(rt1) || !Number.isFinite(rt2)) continue;
            if (r1 - rt1 < minRsiSwing || r2v - rt2 < minRsiSwing) continue;

            geometry = a3 > a2 && a2 > a1 ? "strict" : "plateau";
            neckline = Math.min(t1P, t2P);
            broken = closeNow < neckline;
            turned = rsiNow < r3 - 2;
            inv = a3 * 1.015;
            tgt = Math.max(0.001, neckline - (Math.max(a1, a2, a3) - neckline));
            valleys = [
              { date: bars[t1Idx][0], price: rp(t1P), rsi: r2(rsi[t1Idx]) },
              { date: bars[t2Idx][0], price: rp(t2P), rsi: r2(rsi[t2Idx]) },
            ];
            spread = r1 - r3;
            extremeOrigin = r1 >= 72;
            nearOrigin = r1 >= 67;
          } else {
            wickOk = p2 <= p1 * 1.008 && p3 <= p2 * 1.008 && p3 < p1 * 0.992;
            const closeOk = !wickOk && c3 < c2 && c2 < c1 && c3 < c1 * 0.992 && p3 <= p1 * 1.005 && p3 <= p2 * (1 + closeWickTol);
            if (!(wickOk || closeOk)) continue;
            a1 = wickOk ? p1 : c1;
            a2 = wickOk ? p2 : c2;
            a3 = wickOk ? p3 : c3;
            if (closeNow < a3 * 0.985) continue;
            moveFromP3Pct = a3 > 0 ? ((closeNow - a3) / a3) * 100 : 0;
            if (antiChase && moveFromP3Pct > maxMove) continue;
            if (!(r1 <= r1BotMax && r2v <= 55 && r3 <= 58 && r2v > r1 + rStep && r3 > r2v + rStep && r3 - r1 >= minRsiSpread)) continue;
            if (rsi[i1] == null || rsi[i3] == null || rsi[i3] - rsi[i1] < minRsiSpread * 0.45) continue;
            if (!lineClear(bars, rsi, i1, a1, r1, i2, a2, r2v, "bottom", !wickOk) || !lineClear(bars, rsi, i2, a2, r2v, i3, a3, r3, "bottom", !wickOk)) continue;

            let h1Idx = i1 + 1;
            let h2Idx = i2 + 1;
            for (let m = i1 + 2; m < i2; m += 1) if (bars[m][2] > bars[h1Idx][2]) h1Idx = m;
            for (let m = i2 + 2; m < i3; m += 1) if (bars[m][2] > bars[h2Idx][2]) h2Idx = m;
            const h1P = bars[h1Idx][2];
            const h2P = bars[h2Idx][2];
            if ((h1P - a1) / a1 < minSwing || (h2P - a2) / a2 < minSwing) continue;

            let rh1 = -Infinity;
            let rh2 = -Infinity;
            for (let m = i1 + 1; m < i2; m += 1) if (rsi[m] != null && rsi[m] > rh1) rh1 = rsi[m];
            for (let m = i2 + 1; m < i3; m += 1) if (rsi[m] != null && rsi[m] > rh2) rh2 = rsi[m];
            if (!Number.isFinite(rh1) || !Number.isFinite(rh2)) continue;
            if (rh1 - r1 < minRsiSwing || rh2 - r2v < minRsiSwing) continue;

            geometry = a3 < a2 && a2 < a1 ? "strict" : "plateau";
            neckline = Math.max(h1P, h2P);
            broken = closeNow > neckline;
            turned = rsiNow > r3 + 2;
            inv = a3 * 0.985;
            tgt = neckline + (neckline - Math.min(a1, a2, a3));
            valleys = [
              { date: bars[h1Idx][0], price: rp(h1P), rsi: r2(rsi[h1Idx]) },
              { date: bars[h2Idx][0], price: rp(h2P), rsi: r2(rsi[h2Idx]) },
            ];
            spread = r3 - r1;
            extremeOrigin = r1 <= 28;
            nearOrigin = r1 <= 33;
          }

          const status = broken ? "neckline_broken" : (conf3 && turned ? "confirmed" : "forming");
          const entryZone = computeEntryZone(tf, age, moveFromP3Pct);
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

          const ptsRsi = Math.min(24, (spread / 22) * 24);
          const ptsOrig = extremeOrigin ? 14 : (nearOrigin ? 10 : 6);
          const ptsFresh = isDay
            ? (age <= 1 ? 12 : (age <= 3 ? 9 : (age <= 5 ? 5 : 2)))
            : (age === 0 ? 12 : (age === 1 ? 8 : 3));
          const ptsEntry = isDay
            ? (moveFromP3Pct <= 2.5 ? 10 : (moveFromP3Pct <= 4.5 ? 7 : (moveFromP3Pct <= 6.5 ? 3 : -4)))
            : (moveFromP3Pct <= 3.5 ? 10 : (moveFromP3Pct <= 6.5 ? 7 : (moveFromP3Pct <= 9.0 ? 3 : -4)));
          const ptsFreshEntry = ptsFresh + ptsEntry;
          const ptsStruct =
            (geometry === "strict" ? 5 : 3) +
            ((status === "confirmed" || status === "neckline_broken" || turned) ? 5 : (age <= 1 ? 4 : 2)) +
            (balanced ? 4 : 0);
          const ptsConf = (macdCoDiv ? 7 : 0) + (volExhaustion ? 5 : 0);
          const ptsLiq = avgTo20M >= 10 ? 8 : (avgTo20M >= 2 ? 6 : (avgTo20M >= 1 ? 4 : (avgTo20M < 0.3 ? -6 : 1)));
          const score = Math.round(Math.max(0, Math.min(100, ptsRsi + ptsOrig + ptsFreshEntry + ptsStruct + ptsConf + ptsLiq)));

          const rank =
            spread * 1.1 +
            (extremeOrigin ? 4.0 : 0.0) -
            age * 3.0 -
            Math.max(0.0, moveFromP3Pct) * 1.2 +
            (conf3 && age <= 3 ? 2.0 : 0.0);
          if (rank > bestRank) {
            bestRank = rank;
            best = {
              pattern: `triple_${kind}`,
              direction: kind === "top" ? "bearish" : "bullish",
              tf,
              rsiPeriod,
              fastRsiConfirm: false,
              priceBasis: wickOk ? "wick" : "close",
              pivotWindow: [left, right],
              geometry,
              status,
              entryZone,
              moveFromP3Pct: r2(moveFromP3Pct),
              confirmed3: conf3,
              age,
              spanBars: i3 - i1,
              pivots: [
                { date: bars[i1][0], price: rp(a1), rsi: r2(r1), vol: Math.round(v1), macdDif: round3(m1.d), confirmed: true },
                { date: bars[i2][0], price: rp(a2), rsi: r2(r2v), vol: Math.round(v2), macdDif: round3(m2.d), confirmed: true },
                { date: bars[i3][0], price: rp(a3), rsi: r2(r3), vol: Math.round(v3), macdDif: round3(m3.d), confirmed: conf3 },
              ],
              valleys,
              priceDeltaPct: a1 > 0 ? r2(((a3 - a1) / a1) * 100) : 0,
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
                freshEntry: ptsFreshEntry,
                structure: ptsStruct,
                confirm: ptsConf,
                liq: ptsLiq,
              },
            };
          }
        }
      }
    }
    return best;
  }

  function mergeDual(s14, s9) {
    if (s14 && s9) {
      const chosen = s14.age <= s9.age + 1 ? s14 : s9;
      chosen.fastRsiConfirm = true;
      chosen.scoreBreakdown.confirm += 6;
      chosen.divScore = Math.min(100, chosen.divScore + 6);
      chosen.grade = computeGrade(chosen.divScore);
      return chosen;
    }
    return s14 || s9;
  }

  function analyzeBars(bars, opts = {}) {
    const tf = opts.tf || "day";
    const rsiPeriod = opts.rsiPeriod || 14;
    const pivotWindow = opts.pivotWindow != null ? opts.pivotWindow : (tf === "day" ? 3 : 2);
    const defaultSpread = rsiPeriod <= 9 ? 6.5 : 5.5;
    const minRsiSpread = opts.minRsiSpread != null ? opts.minRsiSpread : defaultSpread;
    const antiChase = opts.antiChase !== false;
    const seriesBars = tf === "week" ? resampleWeekly(bars) : bars;
    const closes = seriesBars.map((b) => b[4]);
    const rsi = calcRsi(closes, rsiPeriod);
    const macd = calcMacd(closes);
    const sma20 = calcSma(closes, 20);
    const sma50 = calcSma(closes, 50);
    const sma200 = calcSma(closes, 200);

    const atrSeries = calcAtr(bars, 14);
    const lastClose = bars.length ? bars[bars.length - 1][4] : 0;
    const lastAtr = atrSeries.length ? atrSeries[atrSeries.length - 1] : null;
    const atrPct = lastAtr && lastClose > 0 ? (lastAtr / lastClose) * 100 : 2.5;

    const last20 = bars.slice(-20);
    const avgTo20M = opts.avgTo20M != null
      ? opts.avgTo20M
      : (last20.reduce((acc, b) => acc + b[4] * (b[5] || 0), 0) / Math.max(1, last20.length)) / 1e6;

    const minIdx = Math.min(
      Math.max(10, rsiPeriod + (tf === "day" ? 6 : 4)),
      Math.max(10, seriesBars.length - 12)
    );

    const detOpts = {
      rsiPeriod,
      pivotWindow,
      minRsiSpread,
      avgTo20M,
      atrPct,
      antiChase,
      minIdx,
    };

    const top = detectTriple(seriesBars, rsi, macd.dif, macd.hist, "top", tf, detOpts);
    const bottom = detectTriple(seriesBars, rsi, macd.dif, macd.hist, "bottom", tf, detOpts);

    return {
      bars: seriesBars,
      rsi,
      macd,
      sma20,
      sma50,
      sma200,
      top,
      bottom,
      atrPct: r2(atrPct),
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
    calcAtr,
    resampleWeekly,
    findPivots,
    lineClear,
    computeEntryZone,
    detectTriple,
    mergeDual,
    analyzeBars,
    fetchHkLiveKlines,
  };
})();
