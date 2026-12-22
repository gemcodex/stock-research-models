/**
 * Browser-Side Technical Indicator Engine & Live K-Line Fetcher
 * Matches scripts/update_tech_screener.py formulas verbatim.
 * Zero-proxy CORS K-lines via proxy.finance.qq.com (HK / US / CN).
 */
(function () {
  "use strict";

  function roundPrice(val, market) {
    if (val == null || !Number.isFinite(val)) return null;
    if (market === "KR") return Math.round(val);
    return Math.round(val * 1000) / 1000;
  }

  function r2(val) {
    if (val == null || !Number.isFinite(val)) return null;
    return Math.round(val * 100) / 100;
  }

  function calcSmaSeries(values, period) {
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

  function calcEmaSeries(values, period) {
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

  function calcRsiSeries(closes, period = 14) {
    const n = closes.length;
    const out = new Array(n).fill(null);
    if (n <= period) return out;
    let gains = 0;
    let losses = 0;
    for (let i = 1; i <= period; i += 1) {
      const diff = closes[i] - closes[i - 1];
      if (diff >= 0) gains += diff;
      else losses -= diff;
    }
    let avgGain = gains / period;
    let avgLoss = losses / period;
    out[period] = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
    for (let i = period + 1; i < n; i += 1) {
      const diff = closes[i] - closes[i - 1];
      const gain = diff > 0 ? diff : 0;
      const loss = diff < 0 ? -diff : 0;
      avgGain = (avgGain * (period - 1) + gain) / period;
      avgLoss = (avgLoss * (period - 1) + loss) / period;
      out[i] = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
    }
    return out;
  }

  function calcMacdSeries(closes) {
    const n = closes.length;
    const ema12 = calcEmaSeries(closes, 12);
    const ema26 = calcEmaSeries(closes, 26);
    const dif = new Array(n).fill(null);
    const dea = new Array(n).fill(null);
    const hist = new Array(n).fill(null);
    const validDifVals = [];
    const validDifIdx = [];
    for (let i = 0; i < n; i += 1) {
      if (ema12[i] != null && ema26[i] != null) {
        const v = ema12[i] - ema26[i];
        dif[i] = v;
        validDifVals.push(v);
        validDifIdx.push(i);
      }
    }
    const deaSub = calcEmaSeries(validDifVals, 9);
    for (let j = 0; j < validDifIdx.length; j += 1) {
      if (deaSub[j] != null) {
        const idx = validDifIdx[j];
        dea[idx] = deaSub[j];
        hist[idx] = (dif[idx] - deaSub[j]) * 2;
      }
    }
    return { dif, dea, hist };
  }

  function calcKdjSeries(bars) {
    const n = bars.length;
    const kArr = new Array(n);
    const dArr = new Array(n);
    const jArr = new Array(n);
    let k = 50;
    let d = 50;
    for (let i = 0; i < n; i += 1) {
      const start = Math.max(0, i - 8);
      let lowN = Infinity;
      let highN = -Infinity;
      for (let m = start; m <= i; m += 1) {
        if (bars[m][3] < lowN) lowN = bars[m][3];
        if (bars[m][2] > highN) highN = bars[m][2];
      }
      const rsv = highN === lowN ? 50 : ((bars[i][4] - lowN) / (highN - lowN)) * 100;
      k = (2 / 3) * k + (1 / 3) * rsv;
      d = (2 / 3) * d + (1 / 3) * k;
      const j = 3 * k - 2 * d;
      kArr[i] = k;
      dArr[i] = d;
      jArr[i] = j;
    }
    return { k: kArr, d: dArr, j: jArr };
  }

  function calcBollingerSeries(closes, period = 20, mult = 2) {
    const n = closes.length;
    const mid = new Array(n).fill(null);
    const upper = new Array(n).fill(null);
    const lower = new Array(n).fill(null);
    const widthPct = new Array(n).fill(null);
    for (let i = period - 1; i < n; i += 1) {
      let sum = 0;
      for (let j = i - period + 1; j <= i; j += 1) sum += closes[j];
      const m = sum / period;
      let sq = 0;
      for (let j = i - period + 1; j <= i; j += 1) {
        const d = closes[j] - m;
        sq += d * d;
      }
      const sd = Math.sqrt(sq / period);
      const u = m + mult * sd;
      const lo = m - mult * sd;
      mid[i] = m;
      upper[i] = u;
      lower[i] = lo;
      widthPct[i] = m > 0 ? ((u - lo) / m) * 100 : null;
    }
    return { upper, mid, lower, widthPct };
  }

  function calcAtrSeries(bars, period = 14) {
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
    let sum = 0;
    for (let i = 1; i <= period; i += 1) sum += trs[i];
    let atr = sum / period;
    out[period] = atr;
    for (let i = period + 1; i < n; i += 1) {
      atr = (atr * (period - 1) + trs[i]) / period;
      out[i] = atr;
    }
    return out;
  }

  function isoWeekKey(dateStr) {
    const parts = String(dateStr).split("-");
    const y = parseInt(parts[0], 10);
    const m = parseInt(parts[1], 10) - 1;
    const d = parseInt(parts[2], 10);
    const dt = new Date(Date.UTC(y, m, d));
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

  function computeSeries(bars) {
    const closes = bars.map((b) => b[4]);
    const vols = bars.map((b) => b[5] || 0);
    const boll = calcBollingerSeries(closes, 20, 2);
    return {
      sma5: calcSmaSeries(closes, 5),
      sma10: calcSmaSeries(closes, 10),
      sma20: calcSmaSeries(closes, 20),
      sma50: calcSmaSeries(closes, 50),
      sma150: calcSmaSeries(closes, 150),
      sma200: calcSmaSeries(closes, 200),
      ema10: calcEmaSeries(closes, 10),
      ema12: calcEmaSeries(closes, 12),
      ema20: calcEmaSeries(closes, 20),
      ema26: calcEmaSeries(closes, 26),
      bbUpper: boll.upper,
      bbMid: boll.mid,
      bbLower: boll.lower,
      bbWidthPct: boll.widthPct,
      rsi14: calcRsiSeries(closes, 14),
      macd: calcMacdSeries(closes),
      kdj: calcKdjSeries(bars),
      atr14: calcAtrSeries(bars, 14),
      volSma20: calcSmaSeries(vols, 20),
    };
  }

  function pctReturn(closes, lookback) {
    if (closes.length <= lookback) return null;
    const prev = closes[closes.length - 1 - lookback];
    if (!prev || prev <= 0) return null;
    return ((closes[closes.length - 1] - prev) / prev) * 100;
  }

  function analyzeOHLCV(bars, meta) {
    if (!Array.isArray(bars) || bars.length < 35) return null;
    const mkt = meta.market || "US";
    const closes = bars.map((b) => b[4]);
    const highs = bars.map((b) => b[2]);
    const lows = bars.map((b) => b[3]);
    const vols = bars.map((b) => b[5] || 0);
    const n = bars.length;
    const close = closes[n - 1];
    const prevClose = closes[n - 2];
    const chg1d = prevClose > 0 ? ((close - prevClose) / prevClose) * 100 : 0;

    const s = computeSeries(bars);
    const sma5 = s.sma5[n - 1];
    const sma10 = s.sma10[n - 1];
    const sma20 = s.sma20[n - 1];
    const sma50 = s.sma50[n - 1];
    const sma150 = s.sma150[n - 1];
    const sma200 = s.sma200[n - 1];
    const ema12 = s.ema12[n - 1];
    const ema20 = s.ema20[n - 1];
    const ema26 = s.ema26[n - 1];
    const volSma20 = s.volSma20[n - 1];

    const distSma20 = sma20 ? ((close - sma20) / sma20) * 100 : null;
    const distSma50 = sma50 ? ((close - sma50) / sma50) * 100 : null;
    const distSma200 = sma200 ? ((close - sma200) / sma200) * 100 : null;
    const sma200Rising = Boolean(
      sma200 != null && n >= 220 && s.sma200[n - 21] != null && sma200 > s.sma200[n - 21]
    );

    const w252H = highs.slice(-252);
    const w252L = lows.slice(-252);
    const high52w = Math.max(...w252H);
    const low52w = Math.min(...w252L);
    const pctFrom52h = high52w > 0 ? ((close - high52w) / high52w) * 100 : 0;
    const pctAbove52l = low52w > 0 ? ((close - low52w) / low52w) * 100 : 0;

    let maTrend = "mixed";
    if (sma20 != null && sma50 != null && sma200 != null) {
      if (close > sma20 && sma20 > sma50 && sma50 > sma200) maTrend = "bull_stack";
      else if (close < sma20 && sma20 < sma50 && sma50 < sma200) maTrend = "bear_stack";
      else if (close > sma200) maTrend = "above_200";
    }

    let maCross = "none";
    for (let off = 1; off <= 5; off += 1) {
      const idx = n - off;
      const pIdx = idx - 1;
      if (pIdx < 0) break;
      if (s.sma50[idx] != null && s.sma200[idx] != null && s.sma50[pIdx] != null && s.sma200[pIdx] != null) {
        if (s.sma50[idx] > s.sma200[idx] && s.sma50[pIdx] <= s.sma200[pIdx]) {
          maCross = "ma50_200_golden";
          break;
        }
        if (s.sma50[idx] < s.sma200[idx] && s.sma50[pIdx] >= s.sma200[pIdx]) {
          maCross = "ma50_200_death";
          break;
        }
      }
    }
    if (maCross === "none") {
      for (let off = 1; off <= 5; off += 1) {
        const idx = n - off;
        const pIdx = idx - 1;
        if (pIdx < 0) break;
        if (s.sma20[idx] != null && s.sma50[idx] != null && s.sma20[pIdx] != null && s.sma50[pIdx] != null) {
          if (s.sma20[idx] > s.sma50[idx] && s.sma20[pIdx] <= s.sma50[pIdx]) {
            maCross = "ma20_50_golden";
            break;
          }
          if (s.sma20[idx] < s.sma50[idx] && s.sma20[pIdx] >= s.sma50[pIdx]) {
            maCross = "ma20_50_death";
            break;
          }
        }
      }
    }

    const rsi14 = s.rsi14[n - 1];
    const dif = s.macd.dif[n - 1];
    const dea = s.macd.dea[n - 1];
    const hist = s.macd.hist[n - 1];
    const prevHist = n >= 2 ? s.macd.hist[n - 2] : null;
    let macdState = "bearish";
    if (dif != null && dea != null) {
      let crossedUp = false;
      let crossedDown = false;
      for (let off = 1; off <= 3; off += 1) {
        const idx = n - off;
        const pIdx = idx - 1;
        if (pIdx < 0) break;
        if (s.macd.dif[idx] != null && s.macd.dea[idx] != null && s.macd.dif[pIdx] != null && s.macd.dea[pIdx] != null) {
          if (s.macd.dif[idx] > s.macd.dea[idx] && s.macd.dif[pIdx] <= s.macd.dea[pIdx]) {
            crossedUp = true;
            break;
          }
          if (s.macd.dif[idx] < s.macd.dea[idx] && s.macd.dif[pIdx] >= s.macd.dea[pIdx]) {
            crossedDown = true;
            break;
          }
        }
      }
      if (crossedUp && dif >= dea) macdState = "golden_cross";
      else if (crossedDown && dif <= dea) macdState = "death_cross";
      else if (dif > dea) macdState = "bullish";
    }

    const kVal = s.kdj.k[n - 1];
    const dVal = s.kdj.d[n - 1];
    const jVal = s.kdj.j[n - 1];
    let kdjCrossUp = false;
    for (let off = 1; off <= 3; off += 1) {
      const idx = n - off;
      const pIdx = idx - 1;
      if (pIdx >= 0 && s.kdj.k[idx] > s.kdj.d[idx] && s.kdj.k[pIdx] <= s.kdj.d[pIdx]) {
        kdjCrossUp = true;
        break;
      }
    }
    let kdjSignal = "neutral";
    if (kdjCrossUp && kVal >= dVal && kVal < 75) kdjSignal = "golden_cross";
    else if (jVal <= 15 || (rsi14 != null && rsi14 <= 32 && kVal < 30)) kdjSignal = "oversold";
    else if (jVal >= 95 || kVal >= 82) kdjSignal = "overbought";

    const bbUpper = s.bbUpper[n - 1];
    const bbMid = s.bbMid[n - 1];
    const bbLower = s.bbLower[n - 1];
    const bbWidth = s.bbWidthPct[n - 1];
    const bbPctB = bbUpper != null && bbLower != null && bbUpper > bbLower ? (close - bbLower) / (bbUpper - bbLower) : null;
    const recentWidths = s.bbWidthPct.slice(-60).filter((v) => v != null).sort((a, b) => a - b);
    let bbSqueeze = false;
    if (bbWidth != null && recentWidths.length >= 20) {
      const p20 = recentWidths[Math.floor(0.2 * (recentWidths.length - 1))];
      bbSqueeze = bbWidth <= p20;
    }

    const atr14 = s.atr14[n - 1];
    const atrPct = atr14 != null && close > 0 ? (atr14 / close) * 100 : null;
    const stopLoss2Atr = atr14 != null ? close - 2 * atr14 : null;

    const vol = Math.round(vols[n - 1]);
    const volRatio = volSma20 && volSma20 > 0 ? vol / volSma20 : null;
    const volBreakout = Boolean(volRatio != null && volRatio >= 1.5 && chg1d >= 2);
    const high20Slice = n >= 21 ? highs.slice(n - 21, n - 1) : highs.slice(0, n - 1);
    const high20Prev = high20Slice.length ? Math.max(...high20Slice) : close;
    const high20Breakout = close >= high20Prev;

    const weekly = resampleWeekly(bars);
    const wCloses = weekly.map((w) => w[4]);
    const wEma10Arr = calcEmaSeries(wCloses, 10);
    const wRsiArr = calcRsiSeries(wCloses, 14);
    const wEma10 = wEma10Arr.length ? wEma10Arr[wEma10Arr.length - 1] : null;
    const wRsi14 = wRsiArr.length ? wRsiArr[wRsiArr.length - 1] : null;
    let weeklyTrend = "down";
    if (wCloses.length >= 2 && wEma10 != null && wEma10Arr[wEma10Arr.length - 2] != null) {
      if (wCloses[wCloses.length - 1] > wEma10 && wCloses[wCloses.length - 2] <= wEma10Arr[wEma10Arr.length - 2]) {
        weeklyTrend = "cross_up";
      } else if (wCloses[wCloses.length - 1] > wEma10) {
        weeklyTrend = "up";
      }
    }

    const minerviniChecks = [
      Boolean(sma150 != null && sma200 != null && close > sma150 && close > sma200),
      Boolean(sma150 != null && sma200 != null && sma150 > sma200),
      sma200Rising,
      Boolean(sma50 != null && sma150 != null && sma200 != null && sma50 > sma150 && sma50 > sma200),
      Boolean(sma50 != null && close > sma50),
      pctAbove52l >= 30,
      pctFrom52h >= -25,
    ];
    const minerviniScore = minerviniChecks.filter(Boolean).length;

    const r63 = pctReturn(closes, 63) ?? pctReturn(closes, Math.min(63, n - 1)) ?? 0;
    const r126 = pctReturn(closes, 126) ?? r63;
    const r189 = pctReturn(closes, 189) ?? r126;
    const r252 = pctReturn(closes, 250) ?? r189;
    const rsRaw = 0.4 * r63 + 0.2 * r126 + 0.2 * r189 + 0.2 * r252;

    const rsRating = meta.rsRating != null ? meta.rsRating : Math.max(1, Math.min(99, Math.round(50 + rsRaw * 0.8)));

    // Composite Score (matching Python)
    let trend = 0;
    if (maTrend === "bull_stack") trend += 16;
    else if (maTrend === "above_200") trend += 10;
    else if (maTrend === "mixed") trend += 5;
    if (distSma50 != null && distSma50 > 0) trend += 4;
    if (sma200Rising) trend += 4;
    if (weeklyTrend === "cross_up") trend += 6;
    else if (weeklyTrend === "up") trend += 4;
    if (maCross === "ma50_200_golden" || maCross === "ma20_50_golden") trend += 2;
    else if (maCross === "ma50_200_death" || maCross === "ma20_50_death") trend -= 3;
    trend = Math.max(0, Math.min(30, trend));

    let mom = 0;
    if (macdState === "golden_cross") mom += 11;
    else if (macdState === "bullish") mom += 8;
    else if (macdState === "death_cross") mom += 1;
    else mom += 3;
    if (hist != null && prevHist != null && hist > prevHist) mom += 3;
    if (rsi14 != null) {
      if (rsi14 >= 50 && rsi14 <= 68) mom += 7;
      else if ((rsi14 >= 42 && rsi14 < 50) || (rsi14 > 68 && rsi14 <= 75)) mom += 5;
      else if (rsi14 < 32) mom += 3;
      else if (rsi14 > 80) mom += 2;
      else mom += 3;
    }
    if (kdjSignal === "golden_cross") mom += 4;
    else if (kdjSignal === "neutral" || kdjSignal === "oversold") mom += 2;
    mom = Math.max(0, Math.min(25, mom));

    let strength = Math.round((rsRating / 99) * 20);
    if (pctFrom52h >= -5) strength += 5;
    else if (pctFrom52h >= -15) strength += 4;
    else if (pctFrom52h >= -25) strength += 2;
    else if (pctFrom52h >= -35) strength += 1;
    strength = Math.max(0, Math.min(25, strength));

    let struct = Math.round((minerviniScore / 7) * 10);
    if (volBreakout) struct += 5;
    else if (high20Breakout) struct += 3;
    else if (volRatio != null && volRatio >= 1.2 && chg1d > 0) struct += 2;
    if (bbSqueeze && (distSma20 ?? -99) >= 0) struct += 3;
    if (bbPctB != null && bbPctB >= 0.4 && bbPctB <= 0.95) struct += 2;
    struct = Math.max(0, Math.min(20, struct));

    const techScore = Math.max(0, Math.min(100, trend + mom + strength + struct));
    let signal = "neutral";
    if (techScore >= 76 && minerviniScore >= 6 && (maTrend === "bull_stack" || maTrend === "above_200")) {
      signal = "strong_buy";
    } else if (techScore >= 60 && (macdState === "golden_cross" || macdState === "bullish" || maTrend === "bull_stack")) {
      signal = "buy";
    } else if ((rsi14 != null && rsi14 <= 33) || jVal <= 12) {
      signal = "oversold_watch";
    } else if (techScore < 38 || maTrend === "bear_stack") {
      signal = "bearish";
    }

    const roundMacd = (v) => (mkt === "KR" ? (v == null ? null : Math.round(v * 10) / 10) : r2(v));

    return {
      id: meta.id,
      name: meta.name || meta.id,
      market: mkt,
      sector: meta.sector || "自訂掃描",
      qt: meta.qt || null,
      yahoo: meta.yahoo || meta.id,
      modelLink: meta.modelLink || null,
      currency: meta.currency || (mkt === "HK" ? "HKD" : mkt === "CN" ? "CNY" : "USD"),
      source: meta.source || "tencent_live",
      isCustom: Boolean(meta.isCustom),
      asOfDate: bars[n - 1][0],
      barsCount: n,
      price: roundPrice(close, mkt),
      prevClose: roundPrice(prevClose, mkt),
      chg1d: r2(chg1d),
      chg5d: r2(pctReturn(closes, 5)),
      chg20d: r2(pctReturn(closes, 20)),
      chg60d: r2(pctReturn(closes, 60)),
      chg250d: r2(pctReturn(closes, Math.min(250, n - 1))),
      high52w: roundPrice(high52w, mkt),
      low52w: roundPrice(low52w, mkt),
      pctFrom52wHigh: r2(pctFrom52h),
      pctAbove52wLow: r2(pctAbove52l),
      sma5: roundPrice(sma5, mkt),
      sma10: roundPrice(sma10, mkt),
      sma20: roundPrice(sma20, mkt),
      sma50: roundPrice(sma50, mkt),
      sma150: roundPrice(sma150, mkt),
      sma200: roundPrice(sma200, mkt),
      ema12: roundPrice(ema12, mkt),
      ema20: roundPrice(ema20, mkt),
      ema26: roundPrice(ema26, mkt),
      distSma20Pct: r2(distSma20),
      distSma50Pct: r2(distSma50),
      distSma200Pct: r2(distSma200),
      sma200Rising,
      maTrend,
      maCross,
      rsi14: r2(rsi14),
      macd: {
        dif: roundMacd(dif),
        dea: roundMacd(dea),
        hist: roundMacd(hist),
        prevHist: roundMacd(prevHist),
        state: macdState,
      },
      kdj: { k: r2(kVal), d: r2(dVal), j: r2(jVal), signal: kdjSignal },
      bbUpper: roundPrice(bbUpper, mkt),
      bbMid: roundPrice(bbMid, mkt),
      bbLower: roundPrice(bbLower, mkt),
      bbPctB: r2(bbPctB),
      bbWidthPct: r2(bbWidth),
      bbSqueeze,
      atr14: roundPrice(atr14, mkt),
      atrPct: r2(atrPct),
      stopLoss2Atr: roundPrice(stopLoss2Atr, mkt),
      volume: vol,
      volSma20: volSma20 != null ? Math.round(volSma20) : null,
      volRatio: r2(volRatio),
      volBreakout,
      high20Breakout,
      weeklyEma10: roundPrice(wEma10, mkt),
      weeklyRsi14: r2(wRsi14),
      weeklyTrend,
      minerviniChecks,
      minerviniScore,
      rsRating,
      techScore,
      scoreBreakdown: { trend, momentum: mom, strength, structure: struct },
      signal,
      ohlcv: bars,
    };
  }

  function parseCustomTicker(rawInput) {
    const s = String(rawInput || "").trim().toUpperCase();
    if (!s) return null;

    // Explicit Tencent prefix: hk00700, sh600519, sz300750, usNVDA
    if (/^HK\d{1,5}$/.test(s)) {
      const code = s.slice(2).padStart(5, "0");
      return { id: `${code}.HK`, qt: `hk${code}`, market: "HK", currency: "HKD" };
    }
    if (/^(SH|SZ)\d{6}$/.test(s)) {
      const ex = s.slice(0, 2);
      const code = s.slice(2);
      return { id: `${code}.${ex === "SH" ? "SS" : "SZ"}`, qt: `${ex.toLowerCase()}${code}`, market: "CN", currency: "CNY" };
    }
    if (/^US[A-Z][A-Z0-9.-]*$/.test(s)) {
      const sym = s.slice(2);
      return { id: sym.replace(/\.N$|\.OQ$|\.AM$/, ""), qt: `us${sym}`, market: "US", currency: "USD" };
    }

    // Suffixed formats: 700.HK, 600519.SS, 300750.SZ
    if (/^\d{1,5}\.HK$/.test(s)) {
      const code = s.split(".")[0].padStart(5, "0");
      return { id: `${code}.HK`, qt: `hk${code}`, market: "HK", currency: "HKD" };
    }
    if (/^\d{6}\.(SS|SH)$/.test(s)) {
      const code = s.split(".")[0];
      return { id: `${code}.SS`, qt: `sh${code}`, market: "CN", currency: "CNY" };
    }
    if (/^\d{6}\.SZ$/.test(s)) {
      const code = s.split(".")[0];
      return { id: `${code}.SZ`, qt: `sz${code}`, market: "CN", currency: "CNY" };
    }

    // Bare digits: 6 digits -> CN A-share, 1-5 digits -> HK
    if (/^\d{6}$/.test(s)) {
      const isSh = s.startsWith("6") || s.startsWith("5");
      return {
        id: `${s}.${isSh ? "SS" : "SZ"}`,
        qt: `${isSh ? "sh" : "sz"}${s}`,
        market: "CN",
        currency: "CNY",
      };
    }
    if (/^\d{1,5}$/.test(s)) {
      const code = s.padStart(5, "0");
      return { id: `${code}.HK`, qt: `hk${code}`, market: "HK", currency: "HKD" };
    }

    // Otherwise US symbol (e.g. NVDA, AAPL, BRK.B / BRK-B)
    if (/^[A-Z][A-Z0-9.-]{0,9}$/.test(s)) {
      const qtSym = s.replace(/-/g, ".");
      return { id: s, qt: `us${qtSym}`, market: "US", currency: "USD" };
    }

    return null;
  }

  async function fetchJsonWithTimeout(url, timeoutMs = 8000) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const res = await fetch(url, { signal: ctrl.signal, cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return await res.json();
    } finally {
      clearTimeout(timer);
    }
  }

  async function fetchLiveKlines(rawInput, count = 260) {
    const spec = typeof rawInput === "string" ? parseCustomTicker(rawInput) : rawInput;
    if (!spec || !spec.qt) throw new Error(`無法辨識代碼：${rawInput}`);

    let target = spec.qt;
    let displayName = spec.name || spec.id;

    // Resolve US exchange suffix (.OQ / .N / .AM) via bare ticker probe
    if (spec.market === "US" && !/\.(N|OQ|AM|PK)$/i.test(target)) {
      const probeUrl = `https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param=${encodeURIComponent(target)},day,,,5,qfq`;
      const probe = await fetchJsonWithTimeout(probeUrl, 8000);
      const node = probe && probe.data ? probe.data[target] : null;
      const qtArr = node && node.qt ? node.qt[target] : null;
      if (Array.isArray(qtArr)) {
        if (qtArr[1]) displayName = qtArr[1];
        if (typeof qtArr[2] === "string" && qtArr[2].includes(".")) {
          target = `us${qtArr[2]}`;
        }
      }
    }

    const url = `https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param=${encodeURIComponent(target)},day,,,${count},qfq`;
    const json = await fetchJsonWithTimeout(url, 10000);
    const node = json && json.data ? json.data[target] : null;
    if (!node) throw new Error(`查無 K 線資料：${spec.id}`);

    const qtArr = node.qt ? node.qt[target] || node.qt[spec.qt] : null;
    if (Array.isArray(qtArr) && qtArr[1]) {
      displayName = qtArr[1];
    }

    const rawBars = node.qfqday || node.day || [];
    const bars = [];
    for (let i = 0; i < rawBars.length; i += 1) {
      const row = rawBars[i];
      if (!Array.isArray(row) || row.length < 6) continue;
      const o = parseFloat(row[1]);
      const c = parseFloat(row[2]);
      const h = parseFloat(row[3]);
      const l = parseFloat(row[4]);
      const v = Math.max(0, Math.round(parseFloat(row[5]) || 0));
      if (Number.isFinite(o) && Number.isFinite(c) && o > 0 && c > 0) {
        bars.push([String(row[0]), o, Math.max(h, l), Math.min(h, l), c, v]);
      }
    }

    if (bars.length < 35) {
      throw new Error(`${spec.id} 歷史 K 線不足（${bars.length} 根）`);
    }

    const meta = {
      id: spec.id,
      name: spec.name || displayName || spec.id,
      market: spec.market,
      sector: spec.sector || "自訂掃描",
      qt: spec.qt,
      yahoo: spec.yahoo || spec.id,
      modelLink: spec.modelLink || null,
      currency: spec.currency,
      source: "tencent_live",
      isCustom: Boolean(spec.isCustom),
    };

    const analyzed = analyzeOHLCV(bars, meta);
    return { meta, bars, analyzed };
  }

  window.TechIndicators = {
    calcSmaSeries,
    calcEmaSeries,
    calcRsiSeries,
    calcMacdSeries,
    calcKdjSeries,
    calcBollingerSeries,
    calcAtrSeries,
    resampleWeekly,
    computeSeries,
    analyzeOHLCV,
    parseCustomTicker,
    fetchLiveKlines,
  };
})();
