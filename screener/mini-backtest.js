/**
 * Browser-Side 2,000-Bar HKEX Multiplicative Corporate-Action Adjuster,
 * Client-Side Strategy Replay Engine (F1-F7), and HiDPI Canvas Visualizer.
 *
 * Vanilla ES2022 module (zero bundler, zero dependencies).
 * Exact ports of:
 *   - scripts/hkex_backtest/corporate_actions.py
 *   - scripts/hkex_backtest/data_loader.py (parse_kline_payload)
 *   - scripts/hkex_backtest/indicators.py
 *   - scripts/hkex_backtest/strategies.py (all 24 F1-F7 strategy specs)
 *   - scripts/hkex_backtest/engine.py (causal next-open execution model)
 *
 * Authorized endpoint ONLY:
 *   https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get
 * Zero literal dollar-sign characters in displayed HKEX text (uses 港元 / HKD).
 * Strict 2A compliance: NO >= 1 HKD exclusion; 4dp formatting for prices < 1 HKD.
 */
(function () {
  "use strict";

  const TENCENT_KLINE_URL = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get";

  // ---------------------------------------------------------------------------
  // 1. Corporate Action Parser & Multiplicative Total-Return Adjuster
  // ---------------------------------------------------------------------------
  const DEFAULT_FX_RATES = {
    HKD: 1.0, "港元": 1.0, "港币": 1.0, "港幣": 1.0, "元": 1.0, "港仙": 0.01,
    RMB: 1.08, CNY: 1.08, "人民币": 1.08, "人民幣": 1.08,
    USD: 7.80, "美元": 7.80,
    GBP: 9.90, "英镑": 9.90, "英鎊": 9.90,
    EUR: 8.45, "欧元": 8.45, "歐元": 8.45,
    JPY: 0.052, "日元": 0.052, "日圆": 0.052, "日圓": 0.052,
    SGD: 5.80, "新加坡元": 5.80, "坡元": 5.80,
    AUD: 5.15, "澳元": 5.15,
    CAD: 5.70, "加元": 5.70,
    TWD: 0.245, "新台币": 0.245, "新台幣": 0.245, "台币": 0.245, "台幣": 0.245,
  };

  const CURRENCY_TO_ISO = {
    HKD: "HKD", "港元": "HKD", "港币": "HKD", "港幣": "HKD", "元": "HKD", "港仙": "HKC",
    RMB: "RMB", CNY: "RMB", "人民币": "RMB", "人民幣": "RMB",
    USD: "USD", "美元": "USD",
    GBP: "GBP", "英镑": "GBP", "英鎊": "GBP",
    EUR: "EUR", "欧元": "EUR", "歐元": "EUR",
    JPY: "JPY", "日元": "JPY", "日圆": "JPY", "日圓": "JPY",
    SGD: "SGD", "新加坡元": "SGD", "坡元": "SGD",
    AUD: "AUD", "澳元": "AUD",
    CAD: "CAD", "加元": "CAD",
    TWD: "TWD", "新台币": "TWD", "新台幣": "TWD", "台币": "TWD", "台幣": "TWD",
  };

  const HKD_UNITS = new Set(["HKD", "港元", "港币", "港幣", "元", "港仙"]);

  const CCY_PAT =
    "港元|港币|港幣|港仙|人民币|人民幣|美元|英镑|英鎊|欧元|歐元|" +
    "日元|日圆|日圓|新加坡元|坡元|澳元|加元|新台币|新台幣|台币|台幣|" +
    "HKD|RMB|CNY|USD|GBP|EUR|JPY|SGD|AUD|CAD|TWD";

  const RE_HGCG_SPLIT = /每\s*([\d.]+)\s*股\s*拆分(?:成|为|為)\s*([\d.]+)\s*股/g;
  const RE_HGCG_CONSOL = /每\s*([\d.]+)\s*股\s*(?:合并|合併)(?:为|為|成)\s*([\d.]+)\s*股/g;
  const RE_SHORT_SPLIT = /(?<!\d)(\d+(?:\.\d+)?)\s*拆\s*(\d+(?:\.\d+)?)/g;
  const RE_SHORT_CONSOL = /(?<!\d)(\d+(?:\.\d+)?)\s*合\s*(\d+(?:\.\d+)?)/g;
  const RE_GG_RIGHTS = new RegExp(
    `供股\\s*[:：]?\\s*每?\\s*([\\d.]+)\\s*股\\s*供\\s*([\\d.]+)\\s*股[,，]?\\s*(?:每股(?:供股[价價])?|供股[价價])\\s*([\\d.]+)\\s*(${CCY_PAT}|元)?`
  );
  const RE_BONUS = /每\s*([\d.]+)\s*股\s*(?:送|派送)\s*([\d.]+)\s*股/g;
  const RE_CAP = /每\s*([\d.]+)\s*股\s*(?:转增|轉增)\s*([\d.]+)\s*股/g;
  const RE_CASH_AMT = new RegExp(`([\\d.]+)\\s*(${CCY_PAT})`);
  const RE_CASH_ALT = new RegExp(`可(?:选择|選擇)每股\\s*([\\d.]+)\\s*(${CCY_PAT})\\s*(?:现金|現金)替代`);
  const RE_ADS_CLAUSE = /(?:美国存托股|美國存託股|存托股|存託股|预托证券|預託證券|预托股份|預託股份|(?<![A-Za-z])(?:ADR|ADS)(?![A-Za-z]))/i;
  const RE_ADS_INLINE_SPLIT = /或\s*每(?:股|份)?(?:本公司)?(?:美国|美國)?(?:存托股|存託股|预托证券|預託證券|预托股份|預託股份|ADR|ADS)/i;
  const RE_EQUIV_PREFIX = /^(?:相当于|相當於|相等于|相等於)/;
  const RE_PREF_OFFERING = /^(?:优先发售|優先發售)/;
  const RE_IN_SPECIE = /^(?:实物分派|實物分派)/;
  const RE_DESCRIPTIVE_DIV = /(?:股息|派息|息|现金|現金|分派|红利|紅利)/;

  const EXTREME_DIV_RATIO = 0.50;
  const EXTREME_DIV_CLAMP_RATIO = 0.95;
  const JUMP_ANOMALY_THRESHOLD = 0.35;
  const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

  function addUnique(arr, val) {
    if (!arr.includes(val)) arr.push(val);
  }

  function splitOnce(str, re) {
    const m = re.exec(str);
    if (!m) return [str];
    return [str.slice(0, m.index), str.slice(m.index + m[0].length)];
  }

  function lookupFxRate(ccy, fxRates) {
    const clean = String(ccy || "").trim();
    if (clean === "港仙") return 0.01;
    const iso = CURRENCY_TO_ISO[clean] || clean.toUpperCase();
    if (iso === "HKD") return 1.0;
    if (fxRates) {
      if (Object.prototype.hasOwnProperty.call(fxRates, clean)) return Number(fxRates[clean]);
      if (Object.prototype.hasOwnProperty.call(fxRates, iso)) return Number(fxRates[iso]);
      if (iso === "RMB" && Object.prototype.hasOwnProperty.call(fxRates, "CNY")) return Number(fxRates.CNY);
      if (iso === "CNY" && Object.prototype.hasOwnProperty.call(fxRates, "RMB")) return Number(fxRates.RMB);
    }
    if (Object.prototype.hasOwnProperty.call(DEFAULT_FX_RATES, clean)) return DEFAULT_FX_RATES[clean];
    if (Object.prototype.hasOwnProperty.call(DEFAULT_FX_RATES, iso)) return DEFAULT_FX_RATES[iso];
    return 1.0;
  }

  function convertToHkd(amount, ccy, fxRates) {
    const clean = String(ccy || "港元").trim();
    if (clean === "港仙") return [amount / 100.0, false];
    if (HKD_UNITS.has(clean) || CURRENCY_TO_ISO[clean] === "HKD") return [amount, false];
    return [amount * lookupFxRate(clean, fxRates), true];
  }

  function computeStepMetrics(divHkd, splitMult, rights, refPrevClose) {
    if (!(refPrevClose > 0) || !Number.isFinite(refPrevClose)) {
      const eff = splitMult > 0 ? splitMult : 1.0;
      return { rFactor: 1.0, stepFactor: 1.0 / eff, shareStep: eff, isExtreme: false };
    }
    let rFactor = 1.0;
    if (rights != null) {
      const [oldM, newN, subHkd] = rights;
      if (oldM > 0 && newN > 0 && subHkd < refPrevClose) {
        const terp = (oldM * refPrevClose + newN * subHkd) / (oldM + newN);
        if (terp > 0) rFactor = terp / refPrevClose;
      }
    }
    const isExtreme = divHkd >= EXTREME_DIV_RATIO * refPrevClose;
    const dEff = divHkd > 0 ? Math.min(divHkd, EXTREME_DIV_CLAMP_RATIO * refPrevClose) : 0.0;
    const effSplit = splitMult > 0 ? splitMult : 1.0;
    const stepFactor = (rFactor * (refPrevClose - dEff)) / (refPrevClose * effSplit);
    const shareStep = effSplit / rFactor;
    return { rFactor, stepFactor, shareStep, isExtreme };
  }

  function parseSplitConsolText(text, eventTypes) {
    let mult = 1.0;
    let matched = false;

    for (const m of text.matchAll(RE_HGCG_SPLIT)) {
      const oldM = Number(m[1]);
      const newN = Number(m[2]);
      if (oldM > 0 && newN > 0) {
        mult *= newN / oldM;
        addUnique(eventTypes, "split");
        matched = true;
      }
    }
    for (const m of text.matchAll(RE_HGCG_CONSOL)) {
      const oldM = Number(m[1]);
      const newN = Number(m[2]);
      if (oldM > 0 && newN > 0) {
        mult *= newN / oldM;
        addUnique(eventTypes, "consolidation");
        matched = true;
      }
    }
    if (!matched) {
      for (const m of text.matchAll(RE_SHORT_SPLIT)) {
        const oldM = Number(m[1]);
        const newN = Number(m[2]);
        if (oldM > 0 && newN > 0) {
          mult *= newN / oldM;
          addUnique(eventTypes, "split");
          matched = true;
        }
      }
      for (const m of text.matchAll(RE_SHORT_CONSOL)) {
        const oldM = Number(m[1]);
        const newN = Number(m[2]);
        if (oldM > 0 && newN > 0) {
          mult *= newN / oldM;
          addUnique(eventTypes, "consolidation");
          matched = true;
        }
      }
    }
    return { mult, matched };
  }

  function parseRightsText(text, fxRates, eventTypes) {
    const m = RE_GG_RIGHTS.exec(text);
    if (!m) return { rights: null, usedFx: false, matched: false };
    const oldM = Number(m[1]);
    const newN = Number(m[2]);
    const subVal = Number(m[3]);
    const ccy = m[4] || "元";
    if (!(oldM > 0) || !(newN > 0) || subVal < 0 || !Number.isFinite(subVal)) {
      return { rights: null, usedFx: false, matched: false };
    }
    const [subHkd, usedFx] = convertToHkd(subVal, ccy, fxRates);
    addUnique(eventTypes, "rights");
    return { rights: [oldM, newN, subHkd], usedFx, matched: true };
  }

  function parseCorpAction(corpAction, prevRawClose, fxRates = null) {
    if (!corpAction || typeof corpAction !== "object" || Array.isArray(corpAction)) {
      return null;
    }
    const fh = String(corpAction.FHcontent || "").trim();
    const hgcg = String(corpAction.hgcgContent || "").trim();
    const gg = String(corpAction.ggContent || "").trim();
    if (!fh && !hgcg && !gg) return null;

    const exDate = String(corpAction.cqr || "").trim();
    let splitMult = 1.0;
    let rights = null;
    const eventTypes = [];
    const unparsed = [];
    let usedFxFallback = false;

    // 1. hgcgContent
    if (hgcg) {
      const sc = parseSplitConsolText(hgcg, eventTypes);
      if (sc.matched) splitMult *= sc.mult;
      else unparsed.push(hgcg);
    }

    // 2. ggContent
    if (gg) {
      const rg = parseRightsText(gg, fxRates, eventTypes);
      if (rg.matched && rg.rights) {
        rights = rg.rights;
        usedFxFallback = usedFxFallback || rg.usedFx;
      } else {
        unparsed.push(gg);
      }
    }

    // 3. FHcontent
    const divGroups = [];
    let curGroup = null;
    let bonusAdd = 0.0;

    if (fh) {
      const clauses = fh.split(/[;；]+/).map((c) => c.trim()).filter(Boolean);
      for (const clause of clauses) {
        if (RE_PREF_OFFERING.test(clause)) {
          addUnique(eventTypes, "preferential_offering");
          curGroup = null;
          continue;
        }
        if (RE_IN_SPECIE.test(clause)) {
          addUnique(eventTypes, "in_specie");
          const mAlt = RE_CASH_ALT.exec(clause);
          if (mAlt) {
            const altVal = Number(mAlt[1]);
            const altCcy = mAlt[2];
            if (altVal > 0) {
              divGroups.push([[altVal, altCcy]]);
              addUnique(eventTypes, "in_specie_cash_alt");
            }
          }
          curGroup = null;
          continue;
        }

        let matchedBonusCap = false;
        for (const mb of clause.matchAll(RE_BONUS)) {
          const oldM = Number(mb[1]);
          const addN = Number(mb[2]);
          if (oldM > 0 && addN > 0) {
            bonusAdd += addN / oldM;
            addUnique(eventTypes, "bonus");
            matchedBonusCap = true;
          }
        }
        for (const mc of clause.matchAll(RE_CAP)) {
          const oldM = Number(mc[1]);
          const addN = Number(mc[2]);
          if (oldM > 0 && addN > 0) {
            bonusAdd += addN / oldM;
            addUnique(eventTypes, "capitalization");
            matchedBonusCap = true;
          }
        }
        if (matchedBonusCap) {
          const mInline = RE_CASH_AMT.exec(clause);
          if (mInline && !RE_ADS_CLAUSE.test(clause)) {
            const val = Number(mInline[1]);
            const ccy = mInline[2];
            if (val > 0) {
              curGroup = [[val, ccy]];
              divGroups.push(curGroup);
            } else {
              curGroup = null;
            }
          } else {
            curGroup = null;
          }
          continue;
        }

        // Defensive fallback for splits/rights inside FHcontent
        const scFh = parseSplitConsolText(clause, eventTypes);
        if (scFh.matched) {
          splitMult *= scFh.mult;
          curGroup = null;
          continue;
        }
        const rgFh = parseRightsText(clause, fxRates, eventTypes);
        if (rgFh.matched && rgFh.rights) {
          rights = rgFh.rights;
          usedFxFallback = usedFxFallback || rgFh.usedFx;
          curGroup = null;
          continue;
        }

        // ADS / ADR dual-listing clause filter
        if (RE_ADS_CLAUSE.test(clause)) {
          const parts = splitOnce(clause, RE_ADS_INLINE_SPLIT);
          if (parts.length > 1 && parts[0].trim() && !RE_ADS_CLAUSE.test(parts[0])) {
            const mCash = RE_CASH_AMT.exec(parts[0].trim());
            if (mCash) {
              const val = Number(mCash[1]);
              const ccy = mCash[2];
              if (val > 0) {
                curGroup = [[val, ccy]];
                divGroups.push(curGroup);
              } else {
                curGroup = null;
              }
            } else {
              curGroup = null;
            }
          } else {
            curGroup = null;
          }
          continue;
        }

        // Equivalent currency clause
        if (RE_EQUIV_PREFIX.test(clause)) {
          const mCash = RE_CASH_AMT.exec(clause);
          if (mCash && curGroup !== null) {
            const val = Number(mCash[1]);
            const ccy = mCash[2];
            if (val > 0) curGroup.push([val, ccy]);
          }
          continue;
        }

        // Standard cash dividend clause
        const mCash = RE_CASH_AMT.exec(clause);
        if (mCash) {
          const val = Number(mCash[1]);
          const ccy = mCash[2];
          if (val > 0) {
            curGroup = [[val, ccy]];
            divGroups.push(curGroup);
          }
          continue;
        }

        if (RE_DESCRIPTIVE_DIV.test(clause)) continue;
        unparsed.push(clause);
      }
    }

    let divHkd = 0.0;
    for (const grp of divGroups) {
      let hkdEntry = null;
      for (const pair of grp) {
        if (HKD_UNITS.has(pair[1]) || CURRENCY_TO_ISO[pair[1]] === "HKD") {
          hkdEntry = pair;
          break;
        }
      }
      if (hkdEntry) {
        divHkd += convertToHkd(hkdEntry[0], hkdEntry[1], fxRates)[0];
      } else {
        const [amtHkd, usedFx] = convertToHkd(grp[0][0], grp[0][1], fxRates);
        divHkd += amtHkd;
        usedFxFallback = usedFxFallback || usedFx;
      }
    }

    if (divHkd > 0) addUnique(eventTypes, "dividend");
    if (bonusAdd > 0) splitMult *= 1.0 + bonusAdd;

    const rawNote = [fh, hgcg, gg].filter(Boolean).join(" | ");
    const metrics = computeStepMetrics(divHkd, splitMult, rights, prevRawClose);

    return {
      exDate,
      divHkd,
      splitMult,
      rights,
      eventTypes,
      usedFxFallback,
      unparsedClauses: unparsed,
      rawNote,
      rightsFactor: metrics.rFactor,
      stepFactor: metrics.stepFactor,
      shareStep: metrics.shareStep,
      extremeDividend: metrics.isExtreme,
    };
  }

  function adjustBarsMultiplicative(rawBars, events = null) {
    const srcBars = Array.isArray(rawBars) ? rawBars : [];
    const n = srcBars.length;
    if (n === 0) return { adjustedBars: [], anomalies: [] };

    let fxRates = null;
    const eventsByDate = new Map();
    const eventsByIdx = new Map();

    if (Array.isArray(events)) {
      for (const ev of events) {
        if (!ev || typeof ev !== "object") continue;
        const payload = ev.corpAction || ev.corp_action || ev;
        if (ev.index != null && Number.isInteger(ev.index)) {
          eventsByIdx.set(ev.index, payload);
        } else if (ev.date) {
          eventsByDate.set(String(ev.date), payload);
        }
      }
    } else if (events && typeof events === "object") {
      if (events.fxRates) fxRates = events.fxRates;
      if (Array.isArray(events.events)) {
        for (const ev of events.events) {
          if (!ev || typeof ev !== "object") continue;
          const payload = ev.corpAction || ev.corp_action || ev;
          if (ev.index != null && Number.isInteger(ev.index)) eventsByIdx.set(ev.index, payload);
          else if (ev.date) eventsByDate.set(String(ev.date), payload);
        }
      } else {
        for (const [k, v] of Object.entries(events)) {
          if (DATE_RE.test(k) && v && typeof v === "object") {
            eventsByDate.set(k, v);
          }
        }
      }
    }

    const bars = srcBars.map((b, idx) => {
      const caRaw = b.corpAction || b.corp_action || eventsByIdx.get(idx) || eventsByDate.get(String(b.date)) || {};
      const closeVal = Number(b.rawClose ?? b.close);
      const openVal = Number(b.rawOpen ?? b.open);
      const highVal = Number(b.rawHigh ?? b.high);
      const lowVal = Number(b.rawLow ?? b.low);
      const volVal = Number(b.volume ?? 0);
      const amtVal = Number(b.amountHkd ?? b.amount_hkd ?? (volVal > 0 ? closeVal * volVal : 0));
      return {
        date: String(b.date),
        open: openVal,
        high: highVal,
        low: lowVal,
        close: closeVal,
        volume: Number.isFinite(volVal) && volVal >= 0 ? volVal : 0,
        amountHkd: Number.isFinite(amtVal) && amtVal >= 0 ? amtVal : 0,
        corpAction: caRaw,
      };
    });

    const anomalies = [];
    const stepFactors = new Array(n).fill(1.0);
    const shareSteps = new Array(n).fill(1.0);
    const hasCa = new Array(n).fill(false);
    const notes = Array.from({ length: n }, () => []);

    // Inspect bar 0 metadata only
    const ev0 = parseCorpAction(bars[0].corpAction, bars[0].open, fxRates);
    if (ev0) {
      hasCa[0] = true;
      if (ev0.rawNote) notes[0].push(ev0.rawNote);
      if (ev0.unparsedClauses.length) {
        anomalies.push({
          type: "unparsed_corp_action",
          date: bars[0].date,
          clauses: ev0.unparsedClauses.slice(),
          rawNote: ev0.rawNote,
        });
      }
    }

    for (let i = 1; i < n; i += 1) {
      const bar = bars[i];
      const prevC = bars[i - 1].close;
      const ev = parseCorpAction(bar.corpAction, prevC, fxRates);
      if (!ev) continue;

      hasCa[i] = true;
      if (ev.rawNote) notes[i].push(ev.rawNote);
      if (ev.unparsedClauses.length) {
        anomalies.push({
          type: "unparsed_corp_action",
          date: bar.date,
          clauses: ev.unparsedClauses.slice(),
          rawNote: ev.rawNote,
        });
      }
      if (!(prevC > 0) || !Number.isFinite(prevC)) continue;

      let applyIdx = i;
      let refPrevC = prevC;

      // Guard 1: Zero-volume split/consolidation carry-forward (e.g. 02473 2024-12-05)
      if (
        Math.abs(ev.splitMult - 1.0) > 0.01 &&
        bar.volume <= 0 &&
        Math.abs(bar.close / prevC - 1.0) < 0.05
      ) {
        for (let k = i + 1; k < Math.min(n, i + 6); k += 1) {
          if (bar.close > 0 && Math.abs((bars[k].close / bar.close) * ev.splitMult - 1.0) < 0.35) {
            applyIdx = k;
            refPrevC = bars[k - 1].close;
            hasCa[k] = true;
            if (ev.rawNote && !notes[k].includes(ev.rawNote)) notes[k].push(ev.rawNote);
            anomalies.push({
              type: "shifted_zero_vol_split",
              origDate: bar.date,
              appliedDate: bars[k].date,
              splitMult: ev.splitMult,
              rawNote: ev.rawNote,
            });
            break;
          }
        }
      } else if (
        // Guard 2: Zero-volume full-market closure already ex-div (e.g. 00941 Typhoon Saola)
        ev.divHkd > 0 &&
        Math.abs(ev.splitMult - 1.0) < 1e-9 &&
        ev.rights === null &&
        i >= 2 &&
        bars[i - 1].volume <= 0 &&
        bars[i - 1].open === bars[i - 1].high &&
        bars[i - 1].high === bars[i - 1].low &&
        bars[i - 1].low === bars[i - 1].close
      ) {
        const prev2C = bars[i - 2].close;
        if (
          prev2C > ev.divHkd &&
          bars[i - 1].close < prev2C &&
          Math.abs(bars[i - 1].close - (prev2C - ev.divHkd)) <= Math.min(0.005 * prev2C, 0.25 * ev.divHkd)
        ) {
          applyIdx = i - 1;
          refPrevC = prev2C;
          hasCa[i - 1] = true;
          if (ev.rawNote && !notes[i - 1].includes(ev.rawNote)) notes[i - 1].push(ev.rawNote);
          anomalies.push({
            type: "shifted_zero_vol_exdiv",
            origDate: bar.date,
            appliedDate: bars[i - 1].date,
            divHkd: ev.divHkd,
            rawNote: ev.rawNote,
          });
        }
      }

      const sm = computeStepMetrics(ev.divHkd, ev.splitMult, ev.rights, refPrevC);
      if (sm.isExtreme) {
        anomalies.push({
          type: "extreme_dividend",
          date: bars[applyIdx].date,
          divHkd: ev.divHkd,
          prevClose: refPrevC,
          clampedDivHkd: Math.min(ev.divHkd, EXTREME_DIV_CLAMP_RATIO * refPrevC),
          rawNote: ev.rawNote,
        });
      }
      if (sm.stepFactor > 0 && Number.isFinite(sm.stepFactor)) stepFactors[applyIdx] *= sm.stepFactor;
      if (sm.shareStep > 0 && Number.isFinite(sm.shareStep)) shareSteps[applyIdx] *= sm.shareStep;
    }

    // Backward cumulative normalization: latest bar n-1 always has cumFactor == 1.0
    const cumFactor = new Array(n).fill(1.0);
    const cumShare = new Array(n).fill(1.0);
    let cf = 1.0;
    let cs = 1.0;
    for (let i = n - 1; i >= 1; i -= 1) {
      cumFactor[i] = cf;
      cumShare[i] = cs;
      cf *= stepFactors[i];
      cs *= shareSteps[i];
    }
    cumFactor[0] = cf;
    cumShare[0] = cs;

    const adjustedBars = bars.map((bar, i) => {
      const fac = cumFactor[i];
      const shFac = cumShare[i];
      return {
        date: bar.date,
        open: bar.open * fac,
        high: bar.high * fac,
        low: bar.low * fac,
        close: bar.close * fac,
        rawOpen: bar.open,
        rawHigh: bar.high,
        rawLow: bar.low,
        rawClose: bar.close,
        volume: bar.volume,
        adjVolume: bar.volume * shFac,
        amountHkd: bar.amountHkd,
        cumFactor: fac,
        hasCorpAction: hasCa[i],
        actionNote: notes[i].join(" | "),
      };
    });

    // Post-adjustment jump audit (> 35%)
    for (let i = 1; i < n; i += 1) {
      const prevAdj = adjustedBars[i - 1].close;
      const curAdj = adjustedBars[i].close;
      if (!(prevAdj > 0)) continue;
      const ret = curAdj / prevAdj - 1.0;
      if (Math.abs(ret) > JUMP_ANOMALY_THRESHOLD) {
        anomalies.push({
          type: adjustedBars[i].hasCorpAction ? "residual_jump_gt_35pct" : "unexplained_jump_gt_35pct",
          date: adjustedBars[i].date,
          retPct: Math.round(ret * 1000000) / 10000,
          rawPrevClose: bars[i - 1].close,
          rawClose: bars[i].close,
          adjPrevClose: prevAdj,
          adjClose: curAdj,
          actionNote: adjustedBars[i].actionNote,
        });
      }
    }

    return { adjustedBars, anomalies };
  }

  // ---------------------------------------------------------------------------
  // 2. Tencent newfqkline/get Payload Parser
  // ---------------------------------------------------------------------------
  function normalizeHkSymbol(symbol) {
    const raw = String(symbol || "").trim().replace(/\.HK$/i, "").trim();
    const upper = raw.toUpperCase();
    if (upper === "HSI" || upper === "HKHSI") return "hkHSI";
    if (upper === "HSCEI" || upper === "HKHSCEI") return "hkHSCEI";
    if (upper === "HSTECH" || upper === "HKHSTECH") return "hkHSTECH";
    const digits = upper.replace(/^HK/, "").replace(/\D/g, "");
    if (!digits) return "";
    return `hk${digits.padStart(5, "0").slice(-5)}`;
  }

  function isValidIsoDate(dt) {
    if (!DATE_RE.test(dt)) return false;
    const [y, m, d] = dt.split("-").map((x) => parseInt(x, 10));
    const obj = new Date(Date.UTC(y, m - 1, d));
    return obj.getUTCFullYear() === y && obj.getUTCMonth() === m - 1 && obj.getUTCDate() === d;
  }

  function safeFloat(val) {
    if (val === null || val === undefined || val === "") return null;
    const n = Number(val);
    return Number.isFinite(n) ? n : null;
  }

  function parseTencentPayload(json, code5) {
    if (!json || typeof json !== "object" || !json.data || typeof json.data !== "object") {
      return { code: "", symbol: "", bars: [], qtMeta: null, error: "Invalid payload structure" };
    }
    if ("code" in json && json.code !== 0) {
      return { code: "", symbol: "", bars: [], qtMeta: null, error: `Upstream code ${json.code}` };
    }

    const normSym = normalizeHkSymbol(code5);
    const dataMap = json.data;
    const node =
      dataMap[normSym] ||
      dataMap[String(code5 || "").trim()] ||
      dataMap[Object.keys(dataMap)[0]];
    if (!node || typeof node !== "object") {
      return { code: "", symbol: normSym, bars: [], qtMeta: null, error: "Symbol node missing" };
    }

    // Prefer raw `day` bars over `qfqday` so our own multiplicative adjuster never double-adjusts.
    const dayRows = Array.isArray(node.day) && node.day.length ? node.day : null;
    const qfqRows = Array.isArray(node.qfqday) && node.qfqday.length ? node.qfqday : null;
    const rows = dayRows || qfqRows || [];
    const byDate = new Map();

    for (const row of rows) {
      if (!Array.isArray(row) || row.length < 6) continue;
      const dt = String(row[0] || "").trim();
      if (!isValidIsoDate(dt)) continue;
      const o = safeFloat(row[1]);
      const c = safeFloat(row[2]);
      const hRaw = safeFloat(row[3]);
      const lRaw = safeFloat(row[4]);
      if (o == null || c == null || hRaw == null || lRaw == null || o <= 0 || c <= 0 || hRaw <= 0 || lRaw <= 0) {
        continue;
      }
      const h = Math.max(hRaw, lRaw, o, c);
      const l = Math.min(hRaw, lRaw, o, c);
      const vRaw = safeFloat(row[5]);
      const v = vRaw != null && vRaw >= 0 ? vRaw : 0;
      const ca = row.length > 6 && row[6] && typeof row[6] === "object" && !Array.isArray(row[6])
        ? { ...row[6] }
        : {};
      const tpRaw = row.length > 7 ? safeFloat(row[7]) : null;
      const turnoverPct = tpRaw != null && tpRaw >= 0 ? tpRaw : 0;
      const col8 = row.length > 8 ? safeFloat(row[8]) : null;
      const amountHkd = col8 != null && col8 > 0 ? col8 * 10000.0 : (v > 0 ? c * v : 0);

      byDate.set(dt, {
        date: dt,
        open: o,
        close: c,
        high: h,
        low: l,
        volume: v,
        amountHkd,
        turnoverPct,
        corpAction: ca,
      });
    }

    const sortedDates = Array.from(byDate.keys()).sort();
    const bars = sortedDates.map((dt) => byDate.get(dt));

    let qtMeta = null;
    if (node.qt && typeof node.qt === "object") {
      const qtArr = node.qt[normSym] || node.qt[String(code5 || "").trim()];
      if (Array.isArray(qtArr) && qtArr.length > 4) {
        qtMeta = {
          name: qtArr[1] || "",
          code: qtArr[2] || "",
          price: safeFloat(qtArr[3]),
          prevClose: safeFloat(qtArr[4]),
          lot: qtArr.length > 60 ? safeFloat(qtArr[60]) : null,
          marketNote: qtArr.length > 64 ? String(qtArr[64] || "") : "",
        };
      }
    }

    return {
      code: normSym.startsWith("hk") ? normSym.slice(2) : normSym,
      symbol: normSym,
      sourceKey: dayRows ? "day" : (qfqRows ? "qfqday" : "none"),
      bars,
      qtMeta,
      error: null,
    };
  }

  // ---------------------------------------------------------------------------
  // 3. Strictly Causal Technical Indicators & F1-F7 Strategy Registry
  // ---------------------------------------------------------------------------
  function sma(values, period) {
    const n = values.length;
    const out = new Array(n).fill(null);
    if (period <= 0 || n < period) return out;
    let sum = 0;
    for (let i = 0; i < period; i += 1) sum += values[i];
    out[period - 1] = sum / period;
    for (let i = period; i < n; i += 1) {
      sum += values[i] - values[i - period];
      out[i] = sum / period;
    }
    return out;
  }

  function ema(values, period) {
    const n = values.length;
    const out = new Array(n).fill(null);
    if (period <= 0 || n < period) return out;
    const k = 2.0 / (period + 1.0);
    let cur = 0;
    for (let i = 0; i < period; i += 1) cur += values[i];
    cur /= period;
    out[period - 1] = cur;
    for (let i = period; i < n; i += 1) {
      cur = values[i] * k + cur * (1.0 - k);
      out[i] = cur;
    }
    return out;
  }

  function wilderRsi(closes, period = 14) {
    const n = closes.length;
    const out = new Array(n).fill(null);
    if (period <= 0 || n <= period) return out;
    let gains = 0;
    let losses = 0;
    for (let i = 1; i <= period; i += 1) {
      const d = closes[i] - closes[i - 1];
      if (d > 0) gains += d;
      else losses -= d;
    }
    let avgG = gains / period;
    let avgL = losses / period;
    out[period] = avgL === 0 ? (avgG > 0 ? 100 : 50) : 100 - 100 / (1 + avgG / avgL);
    for (let i = period + 1; i < n; i += 1) {
      const d = closes[i] - closes[i - 1];
      const g = d > 0 ? d : 0;
      const l = d < 0 ? -d : 0;
      avgG = (avgG * (period - 1) + g) / period;
      avgL = (avgL * (period - 1) + l) / period;
      out[i] = avgL === 0 ? (avgG > 0 ? 100 : 50) : 100 - 100 / (1 + avgG / avgL);
    }
    return out;
  }

  function macd(closes, fast = 12, slow = 26, signal = 9) {
    const n = closes.length;
    const dif = new Array(n).fill(null);
    const dea = new Array(n).fill(null);
    const hist = new Array(n).fill(null);
    if (fast <= 0 || slow <= 0 || signal <= 0 || n < slow) return { dif, dea, hist };
    const ef = ema(closes, fast);
    const es = ema(closes, slow);
    const validVals = [];
    const validIdx = [];
    for (let i = 0; i < n; i += 1) {
      if (ef[i] != null && es[i] != null) {
        const v = ef[i] - es[i];
        dif[i] = v;
        validVals.push(v);
        validIdx.push(i);
      }
    }
    const deaCompact = ema(validVals, signal);
    for (let p = 0; p < validIdx.length; p += 1) {
      const idx = validIdx[p];
      if (deaCompact[p] != null && dif[idx] != null) {
        dea[idx] = deaCompact[p];
        hist[idx] = dif[idx] - deaCompact[p];
      }
    }
    return { dif, dea, hist };
  }

  function bollingerBands(closes, period = 20, numStd = 2.0) {
    const n = closes.length;
    const upper = new Array(n).fill(null);
    const mid = new Array(n).fill(null);
    const lower = new Array(n).fill(null);
    if (period <= 0 || n < period) return { upper, mid, lower };
    for (let i = period - 1; i < n; i += 1) {
      let sum = 0;
      for (let j = i - period + 1; j <= i; j += 1) sum += closes[j];
      const m = sum / period;
      let varSum = 0;
      for (let j = i - period + 1; j <= i; j += 1) {
        const diff = closes[j] - m;
        varSum += diff * diff;
      }
      const sd = Math.sqrt(varSum / period);
      mid[i] = m;
      upper[i] = m + numStd * sd;
      lower[i] = m - numStd * sd;
    }
    return { upper, mid, lower };
  }

  function wilderAtr(highs, lows, closes, period = 14) {
    const n = closes.length;
    const out = new Array(n).fill(null);
    if (period <= 0 || n < period) return out;
    const trs = new Array(n);
    trs[0] = highs[0] - lows[0];
    for (let i = 1; i < n; i += 1) {
      const h = highs[i];
      const l = lows[i];
      const pc = closes[i - 1];
      trs[i] = Math.max(h - l, Math.abs(h - pc), Math.abs(l - pc));
    }
    let cur = 0;
    for (let i = 0; i < period; i += 1) cur += trs[i];
    cur /= period;
    out[period - 1] = cur;
    for (let i = period; i < n; i += 1) {
      cur = (cur * (period - 1) + trs[i]) / period;
      out[i] = cur;
    }
    return out;
  }

  function calcObv(closes, volumes) {
    const n = closes.length;
    const out = new Array(n).fill(0);
    for (let i = 1; i < n; i += 1) {
      if (closes[i] > closes[i - 1]) out[i] = out[i - 1] + volumes[i];
      else if (closes[i] < closes[i - 1]) out[i] = out[i - 1] - volumes[i];
      else out[i] = out[i - 1];
    }
    return out;
  }

  function donchianHigh(values, period = 20) {
    const n = values.length;
    const out = new Array(n).fill(null);
    if (period <= 0 || n < period) return out;
    const dq = [];
    let head = 0;
    for (let i = 0; i < n; i += 1) {
      const v = values[i];
      while (dq.length > head && dq[dq.length - 1][1] <= v) dq.pop();
      dq.push([i, v]);
      const cutoff = i - period;
      while (dq.length > head && dq[head][0] <= cutoff) head += 1;
      if (i >= period - 1) out[i] = dq[head][1];
    }
    return out;
  }

  function causalPivotsLow(values, left = 3, right = 2) {
    const n = values.length;
    const pivots = [];
    if (left < 0 || right < 0 || n < left + right + 1) return pivots;
    for (let p = left; p < n - right; p += 1) {
      const v = values[p];
      if (!Number.isFinite(v)) continue;
      let isPivot = true;
      let strictlyLess = false;
      for (let j = p - left; j <= p + right; j += 1) {
        if (j === p) continue;
        const w = values[j];
        if (v > w) {
          isPivot = false;
          break;
        }
        if (v < w) strictlyLess = true;
      }
      if (isPivot && strictlyLess) pivots.push([p + right, p]);
    }
    return pivots;
  }

  function isoWeekKeyNum(dateStr) {
    const parts = dateStr.split("-");
    const y = parseInt(parts[0], 10);
    const m = parseInt(parts[1], 10) - 1;
    const d = parseInt(parts[2], 10);
    const dt = new Date(Date.UTC(y, m, d));
    const dayNum = dt.getUTCDay() || 7;
    dt.setUTCDate(dt.getUTCDate() + 4 - dayNum);
    const isoYear = dt.getUTCFullYear();
    const yearStart = new Date(Date.UTC(isoYear, 0, 1));
    const isoWeek = Math.ceil((((dt - yearStart) / 86400000) + 1) / 7);
    return isoYear * 100 + isoWeek;
  }

  function weeklyIndicatorsAlignedCausal(bars, emaPeriod = 10, rsiPeriod = 14) {
    const n = bars.length;
    const outClose = new Array(n).fill(null);
    const outEma = new Array(n).fill(null);
    const outPrevEma = new Array(n).fill(null);
    const outRsi = new Array(n).fill(null);
    if (n === 0) return { outClose, outEma, outPrevEma, outRsi };

    const wkBars = [];
    let curKey = -1;
    let cur = null;
    for (let i = 0; i < n; i += 1) {
      const b = bars[i];
      const wkKey = isoWeekKeyNum(b.date);
      if (wkKey !== curKey) {
        if (cur) wkBars.push(cur);
        curKey = wkKey;
        cur = { date: b.date, key: wkKey, open: b.open, high: b.high, low: b.low, close: b.close, volume: b.volume };
      } else {
        cur.date = b.date;
        cur.high = Math.max(cur.high, b.high);
        cur.low = Math.min(cur.low, b.low);
        cur.close = b.close;
        cur.volume += b.volume;
      }
    }
    if (cur) wkBars.push(cur);

    const wkCloses = wkBars.map((w) => w.close);
    const wkEma = ema(wkCloses, emaPeriod);
    const wkRsi = wilderRsi(wkCloses, rsiPeriod);

    let lastCompleted = -1;
    for (let i = 0; i < n; i += 1) {
      const curWk = isoWeekKeyNum(bars[i].date);
      while (lastCompleted + 1 < wkBars.length && wkBars[lastCompleted + 1].key < curWk) {
        lastCompleted += 1;
      }
      if (lastCompleted >= 0) {
        outClose[i] = wkCloses[lastCompleted];
        outEma[i] = wkEma[lastCompleted];
        outPrevEma[i] = lastCompleted >= 1 ? wkEma[lastCompleted - 1] : null;
        outRsi[i] = wkRsi[lastCompleted];
      }
    }
    return { outClose, outEma, outPrevEma, outRsi };
  }

  function classifyHsiRegime(hsiBars) {
    if (!Array.isArray(hsiBars) || !hsiBars.length) return {};
    const closes = hsiBars.map((b) => Number(b.close));
    const s50 = sma(closes, 50);
    const s200 = sma(closes, 200);
    const regimeMap = {};
    const closeMap = {};
    const ret60Map = {};
    for (let i = 0; i < hsiBars.length; i += 1) {
      const dt = String(hsiBars[i].date);
      closeMap[dt] = closes[i];
      if (i >= 60 && closes[i - 60] > 0) ret60Map[dt] = closes[i] / closes[i - 60] - 1.0;
      if (s50[i] == null || s200[i] == null) regimeMap[dt] = "sideways";
      else if (closes[i] > s200[i] && s50[i] > s200[i]) regimeMap[dt] = "bull";
      else if (closes[i] < s200[i] && s50[i] < s200[i]) regimeMap[dt] = "bear";
      else regimeMap[dt] = "sideways";
    }
    return { regimeMap, closeMap, ret60Map };
  }

  function buildStockIndicators(bars) {
    const dates = bars.map((b) => String(b.date));
    const opens = bars.map((b) => Number(b.open));
    const highs = bars.map((b) => Number(b.high));
    const lows = bars.map((b) => Number(b.low));
    const closes = bars.map((b) => Number(b.close));
    const vols = bars.map((b) => { const rv = Number(b.volume); if (!(rv > 0)) return 0; const av = Number(b.adjVolume != null ? b.adjVolume : b.adj_volume); return Number.isFinite(av) && av > 0 ? av : rv; });

    const bb = bollingerBands(closes, 20, 2.0);
    const bbL22 = bb.mid.map((m, i) => (m != null && bb.lower[i] != null ? m - 1.1 * (m - bb.lower[i]) : null));
    const bbw20 = bb.mid.map((m, i) =>
      bb.upper[i] != null && m != null && bb.lower[i] != null && m > 0
        ? (bb.upper[i] - bb.lower[i]) / m
        : null
    );
    const m = macd(closes, 12, 26, 9);
    const obvSeries = calcObv(closes, vols);
    const wk = weeklyIndicatorsAlignedCausal(bars, 10, 14);
    const pivLowsByConfirm = new Map();
    for (const [confIdx, pIdx] of causalPivotsLow(lows, 3, 2)) {
      if (!pivLowsByConfirm.has(confIdx)) pivLowsByConfirm.set(confIdx, []);
      pivLowsByConfirm.get(confIdx).push(pIdx);
    }

    return {
      dates, opens, highs, lows, closes, vols,
      sma5: sma(closes, 5),
      sma20: sma(closes, 20),
      sma50: sma(closes, 50),
      sma150: sma(closes, 150),
      sma200: sma(closes, 200),
      ema10: ema(closes, 10),
      ema20: ema(closes, 20),
      ema50: ema(closes, 50),
      rsi2: wilderRsi(closes, 2),
      rsi6: wilderRsi(closes, 6),
      rsi9: wilderRsi(closes, 9),
      rsi14: wilderRsi(closes, 14),
      macdDif: m.dif,
      macdDea: m.dea,
      macdHist: m.hist,
      bbU20: bb.upper,
      bbM20: bb.mid,
      bbL20: bb.lower,
      bbL22,
      bbw20,
      atr14: wilderAtr(highs, lows, closes, 14),
      volMa20: sma(vols, 20),
      obv: obvSeries,
      don20H: donchianHigh(highs, 20),
      don55H: donchianHigh(highs, 55),
      hi252: donchianHigh(highs, 252),
      obv60H: donchianHigh(obvSeries, 60),
      wkC: wk.outClose,
      wkEma10: wk.outEma,
      wkPrevEma10: wk.outPrevEma,
      wkRsi14: wk.outRsi,
      pivLowsByConfirm,
    };
  }

  function isBbwSqueeze(bbw, idx, lookback = 120) {
    const cur = bbw[idx];
    if (cur == null) return false;
    const start = Math.max(0, idx - lookback);
    const histVals = [];
    for (let k = start; k < idx; k += 1) {
      if (bbw[k] != null) histVals.push(bbw[k]);
    }
    if (histVals.length < 20) return false;
    histVals.sort((a, b) => a - b);
    const p20Idx = Math.max(0, Math.floor(0.20 * histVals.length) - 1);
    const thresh = histVals[p20Idx];
    for (let k = Math.max(0, idx - 3); k < idx; k += 1) {
      if (bbw[k] != null && bbw[k] <= thresh) return true;
    }
    return cur <= thresh;
  }

  function maxSlice(arr, from, to) {
    let mx = -Infinity;
    for (let j = from; j < to; j += 1) {
      if (arr[j] != null && arr[j] > mx) mx = arr[j];
    }
    return mx;
  }

  // Generators (matching scripts/hkex_backtest/strategies.py)
  const GENERATORS = {
    f1a(ind) {
      const { closes, lows, vols, ema10: e10, ema20: e20, ema50: e50, sma200: s200 } = ind;
      const out = [];
      for (let i = 201; i < closes.length; i += 1) {
        if (vols[i] <= 0 || e10[i] == null || e20[i] == null || e50[i] == null || s200[i] == null) continue;
        if (e10[i - 1] == null || e20[i - 1] == null) continue;
        const aligned = e20[i] > e50[i] && e50[i] > s200[i];
        const pulledBack = Math.min(lows[i], lows[i - 1]) <= e20[i] * 1.015;
        const bounced = closes[i] > e10[i] && closes[i - 1] <= e10[i - 1];
        if (aligned && pulledBack && bounced) out.push({ barIdx: i, reason: "EMA20回踩反彈" });
      }
      return out;
    },
    f1b(ind, mctx) {
      const { closes, vols, sma50: s50, sma150: s150, sma200: s200, hi252, volMa20: vma20, dates } = ind;
      const hsiR60 = mctx.ret60Map || {};
      const out = [];
      for (let i = 220; i < closes.length; i += 1) {
        if (vols[i] <= 0 || s50[i] == null || s150[i] == null || s200[i] == null || s200[i - 20] == null) continue;
        if (hi252[i] == null || vma20[i] == null || vma20[i] <= 0) continue;
        const stage2 = closes[i] > s50[i] && s50[i] > s150[i] && s150[i] > s200[i] && s200[i] > s200[i - 20];
        const nearHigh = closes[i] >= 0.75 * hi252[i];
        const prevR60 = closes[i] / closes[i - 60] - 1.0;
        const benchR60 = hsiR60[dates[i]] || 0.0;
        const rsOk = prevR60 > benchR60 + 0.05;
        const trigger = closes[i] > maxSlice(closes, i - 20, i) && vols[i] >= 1.2 * vma20[i];
        if (stage2 && nearHigh && rsOk && trigger) out.push({ barIdx: i, reason: "Minervini第二階段突破" });
      }
      return out;
    },
    f1c(ind) {
      const { closes, vols, ema10: e10, sma50: s50 } = ind;
      const out = [];
      for (let i = 52; i < closes.length; i += 1) {
        if (vols[i] <= 0 || e10[i] == null || s50[i] == null || e10[i - 1] == null || s50[i - 1] == null) continue;
        if (e10[i] > s50[i] && e10[i - 1] <= s50[i - 1]) out.push({ barIdx: i, reason: "EMA10上穿SMA50" });
      }
      return out;
    },
    f2a(ind) {
      const { closes, vols, bbw20: bbw, don20H, volMa20: vma20 } = ind;
      const out = [];
      for (let i = 60; i < closes.length; i += 1) {
        if (vols[i] <= 0 || don20H[i - 1] == null || vma20[i - 1] == null || vma20[i - 1] <= 0) continue;
        if (isBbwSqueeze(bbw, i, 120) && closes[i] > don20H[i - 1] && vols[i] >= 1.5 * vma20[i - 1]) {
          out.push({ barIdx: i, reason: "布林擠壓放量突破20日高" });
        }
      }
      return out;
    },
    f2b(ind) {
      const { closes, vols, don55H } = ind;
      const out = [];
      for (let i = 56; i < closes.length; i += 1) {
        if (vols[i] <= 0 || don55H[i - 1] == null) continue;
        const prevDon = don55H[i - 2] != null ? don55H[i - 2] : Infinity;
        if (closes[i] > don55H[i - 1] && closes[i - 1] <= prevDon) out.push({ barIdx: i, reason: "海龜55日突破" });
      }
      return out;
    },
    f3a(ind) {
      const { closes, vols, sma200: s200, rsi2: r2, rsi6: r6 } = ind;
      const out = [];
      for (let i = 200; i < closes.length; i += 1) {
        if (vols[i] <= 0 || s200[i] == null || r2[i] == null || r6[i] == null) continue;
        if (closes[i] > s200[i] && (r2[i] < 10.0 || r6[i] < 20.0)) out.push({ barIdx: i, reason: "Connors短期超賣" });
      }
      return out;
    },
    f3b(ind) {
      const { opens, closes, vols, bbL22, rsi14: r14 } = ind;
      const out = [];
      for (let i = 25; i < closes.length; i += 1) {
        if (vols[i] <= 0 || bbL22[i] == null || r14[i] == null) continue;
        if (closes[i] < bbL22[i] && r14[i] < 30.0 && closes[i] > opens[i]) out.push({ barIdx: i, reason: "深度超賣破布林收陽" });
      }
      return out;
    },
    f4a(ind) {
      const { lows, closes, vols, rsi14: r14, rsi9: r9, pivLowsByConfirm: pivMap } = ind;
      const confirmed = [];
      const out = [];
      for (let i = 20; i < closes.length; i += 1) {
        const newP = pivMap.get(i);
        if (!newP) continue;
        for (const p2 of newP) {
          if (confirmed.length >= 1 && vols[i] > 0) {
            const p1 = confirmed[confirmed.length - 1];
            const gap = p2 - p1;
            if (gap >= 5 && gap <= 60) {
              const r14_1 = r14[p1];
              const r14_2 = r14[p2];
              const r9_1 = r9[p1];
              const r9_2 = r9[p2];
              const div14 = r14_1 != null && r14_2 != null && lows[p2] < lows[p1] && r14_2 > r14_1 + 2.0 && r14_1 < 45.0;
              const div9 = r9_1 != null && r9_2 != null && lows[p2] < lows[p1] && r9_2 > r9_1 + 3.0 && r9_1 < 40.0;
              if (div14 || div9) {
                let isTriple = false;
                if (confirmed.length >= 2) {
                  const p0 = confirmed[confirmed.length - 2];
                  if (p1 - p0 <= 60 && lows[p1] < lows[p0] && r14[p0] != null && r14_1 != null && r14_1 > r14[p0]) {
                    isTriple = true;
                  }
                }
                out.push({ barIdx: i, reason: isTriple ? "RSI三底背馳v2(L3R2確認)" : "RSI雙底背馳v2(L3R2確認)" });
              }
            }
          }
          confirmed.push(p2);
        }
      }
      return out;
    },
    f4b(ind) {
      const { lows, closes, vols, macdHist: hist, pivLowsByConfirm: pivMap } = ind;
      const confirmed = [];
      const out = [];
      for (let i = 35; i < closes.length; i += 1) {
        const newP = pivMap.get(i);
        if (!newP) continue;
        for (const p2 of newP) {
          if (confirmed.length >= 1 && vols[i] > 0) {
            const p1 = confirmed[confirmed.length - 1];
            const gap = p2 - p1;
            if (gap >= 5 && gap <= 65) {
              const h1 = hist[p1];
              const h2 = hist[p2];
              const hCur = hist[i];
              const hPrev = hist[i - 1];
              if (h1 != null && h2 != null && hCur != null && hPrev != null && lows[p2] < lows[p1] && h1 < 0 && h2 > h1 && hCur > hPrev) {
                out.push({ barIdx: i, reason: "MACD柱底背馳(L3R2確認)" });
              }
            }
          }
          confirmed.push(p2);
        }
      }
      return out;
    },
    f5a(ind) {
      const { highs, lows, closes, vols, ema10: e10, ema20: e20, sma50: s50 } = ind;
      const out = [];
      for (let i = 51; i < closes.length; i += 1) {
        if (vols[i] <= 0 || e10[i] == null || e20[i] == null || s50[i] == null) continue;
        if (closes[i] <= closes[i - 1] || closes[i] <= s50[i]) continue;
        const rng = highs[i] - lows[i];
        if (rng <= 0 || (closes[i] - lows[i]) / rng < 0.65) continue;
        const nearMa = Math.abs(closes[i] - e10[i]) / e10[i] <= 0.04 || Math.abs(lows[i] - e20[i]) / e20[i] <= 0.03;
        if (!nearMa) continue;
        let maxDownVol = -1;
        for (let j = i - 10; j < i; j += 1) {
          if (closes[j] < closes[j - 1] && vols[j] > maxDownVol) maxDownVol = vols[j];
        }
        if (maxDownVol >= 0 && vols[i] > maxDownVol) out.push({ barIdx: i, reason: "口袋支點放量" });
      }
      return out;
    },
    f5b(ind) {
      const { closes, vols, obv, obv60H, volMa20: vma20, sma50: s50 } = ind;
      const out = [];
      for (let i = 62; i < closes.length; i += 1) {
        if (vols[i] <= 0 || obv60H[i - 1] == null || vma20[i - 1] == null || vma20[i - 1] <= 0 || s50[i] == null) continue;
        if (obv[i] > obv60H[i - 1] && closes[i] > maxSlice(closes, i - 10, i) && closes[i] > s50[i] && vols[i] >= 1.5 * vma20[i - 1]) {
          out.push({ barIdx: i, reason: "OBV創60日新高突破" });
        }
      }
      return out;
    },
    f6a(ind) {
      const { closes, lows, vols, ema20: e20, rsi14: r14, wkC, wkEma10, wkPrevEma10, macdDif: dif, macdDea: dea } = ind;
      const out = [];
      for (let i = 60; i < closes.length; i += 1) {
        if (vols[i] <= 0 || wkC[i] == null || wkEma10[i] == null || wkPrevEma10[i] == null) continue;
        if (e20[i] == null || r14[i] == null) continue;
        const wkUp = wkC[i] > wkEma10[i] && wkEma10[i] > wkPrevEma10[i];
        const dPb = lows[i] <= e20[i] * 1.01 && closes[i] > e20[i] && r14[i] >= 40.0 && r14[i] <= 58.0;
        const macdCross =
          dif[i] != null && dea[i] != null && dif[i - 1] != null && dea[i - 1] != null &&
          dif[i] > dea[i] && dif[i - 1] <= dea[i - 1];
        if (wkUp && (dPb || macdCross)) out.push({ barIdx: i, reason: "週線EMA10向上+日線回踩/MACD金叉" });
      }
      return out;
    },
    f6b(ind) {
      const { closes, vols, wkRsi14, bbw20: bbw, don20H, volMa20: vma20 } = ind;
      const out = [];
      for (let i = 80; i < closes.length; i += 1) {
        if (vols[i] <= 0 || wkRsi14[i] == null || don20H[i - 1] == null || vma20[i - 1] == null || vma20[i - 1] <= 0) continue;
        if (wkRsi14[i] > 50.0 && isBbwSqueeze(bbw, i, 120) && closes[i] > don20H[i - 1] && vols[i] >= 1.3 * vma20[i - 1]) {
          out.push({ barIdx: i, reason: "週線RSI>50+日線布林擠壓突破" });
        }
      }
      return out;
    },
    f7a(ind, mctx) {
      const { closes, vols, dates } = ind;
      const hsiR60 = mctx.ret60Map || {};
      const out = [];
      for (let i = 125; i < closes.length; i += 1) {
        if (vols[i] <= 0) continue;
        const r60Skip5 = closes[i - 5] / closes[i - 65] - 1.0;
        const bench = hsiR60[dates[i]] ?? 0.0;
        if (r60Skip5 > bench + 0.08) {
          const prevOk = (i - 1 >= 125) && ((closes[i - 6] / closes[i - 66] - 1.0) > ((hsiR60[dates[i - 1]] ?? 0.0) + 0.08));
          if (dates[i].slice(0, 7) !== dates[i - 1].slice(0, 7) || !prevOk) {
            out.push({ barIdx: i, reason: "RS動能領先恒指(跳過近5日)" });
          }
        }
      }
      return out;
    },
    f7b(ind, mctx) {
      const { closes, vols, dates, hi252 } = ind;
      const hsiClose = mctx.closeMap || {};
      const rsSeries = dates.map((dt, i) => {
        const hc = hsiClose[dt];
        return hc != null && hc > 0 ? closes[i] / hc : null;
      });
      const out = [];
      for (let i = 65; i < closes.length; i += 1) {
        if (vols[i] <= 0 || hi252[i] == null || closes[i] < 0.90 * hi252[i]) continue;
        const curRs = rsSeries[i];
        if (curRs != null) {
          let cnt = 0;
          let mx = -Infinity;
          for (let j = i - 60; j < i; j += 1) {
            if (rsSeries[j] != null) {
              cnt += 1;
              if (rsSeries[j] > mx) mx = rsSeries[j];
            }
          }
          if (cnt >= 40 && curRs > mx) out.push({ barIdx: i, reason: "相對恒指RS創60日新高" });
        } else if (closes[i] > maxSlice(closes, i - 60, i)) {
          out.push({ barIdx: i, reason: "相對強勢60日新高" });
        }
      }
      return out;
    },
  };

  function exitF3a(k, ind) {
    const c = ind.closes[k];
    const s5 = ind.sma5[k];
    const r2 = ind.rsi2[k];
    return (s5 != null && c > s5) || (r2 != null && r2 > 70.0);
  }

  function exitF3b(k, ind) {
    const m20 = ind.bbM20[k];
    return m20 != null && ind.closes[k] >= m20;
  }

  const STRATEGY_SPECS = [
    { id: "F1a_EMA_PULLBACK", family: "F1", nameZh: "EMA20回踩反彈（無體制）", regimeGated: false, maxHoldDays: 40, stopAtrMult: 2.5, targetRMult: 2.5, gen: GENERATORS.f1a },
    { id: "F1a_EMA_PULLBACK_RG", family: "F1", nameZh: "EMA20回踩反彈（熊市防守）", regimeGated: true, maxHoldDays: 40, stopAtrMult: 2.5, targetRMult: 2.5, gen: GENERATORS.f1a },
    { id: "F1b_MINERVINI_S2", family: "F1", nameZh: "Minervini第二階段（無體制）", regimeGated: false, maxHoldDays: 55, stopAtrMult: 2.5, targetRMult: 3.0, gen: GENERATORS.f1b },
    { id: "F1b_MINERVINI_S2_RG", family: "F1", nameZh: "Minervini第二階段（熊市防守）", regimeGated: true, maxHoldDays: 55, stopAtrMult: 2.5, targetRMult: 3.0, gen: GENERATORS.f1b },
    { id: "F1c_EMA10_SMA50", family: "F1", nameZh: "EMA10/SMA50金叉（無體制）", regimeGated: false, maxHoldDays: 45, stopAtrMult: 2.5, targetRMult: 2.5, gen: GENERATORS.f1c },
    { id: "F2a_BB_SQUEEZE_BO", family: "F2", nameZh: "布林擠壓放量突破（無體制）", regimeGated: false, maxHoldDays: 15, stopAtrMult: 2.0, targetRMult: 2.2, gen: GENERATORS.f2a },
    { id: "F2a_BB_SQUEEZE_BO_RG", family: "F2", nameZh: "布林擠壓放量突破（熊市防守）", regimeGated: true, maxHoldDays: 15, stopAtrMult: 2.0, targetRMult: 2.2, gen: GENERATORS.f2a },
    { id: "F2b_DONCHIAN_55", family: "F2", nameZh: "Donchian 55日突破（無體制）", regimeGated: false, maxHoldDays: 55, stopAtrMult: 2.5, targetRMult: null, trailingAtrMult: 2.5, gen: GENERATORS.f2b },
    { id: "F2b_DONCHIAN_55_RG", family: "F2", nameZh: "Donchian 55日突破（熊市防守）", regimeGated: true, maxHoldDays: 55, stopAtrMult: 2.5, targetRMult: null, trailingAtrMult: 2.5, gen: GENERATORS.f2b },
    { id: "F3a_CONNORS_RSI2", family: "F3", nameZh: "Connors RSI(2)超賣反彈（無體制）", regimeGated: false, maxHoldDays: 10, stopAtrMult: 3.0, targetRMult: null, exitCheck: exitF3a, gen: GENERATORS.f3a },
    { id: "F3a_CONNORS_RSI2_RG", family: "F3", nameZh: "Connors RSI(2)超賣反彈（熊市防守）", regimeGated: true, maxHoldDays: 10, stopAtrMult: 3.0, targetRMult: null, exitCheck: exitF3a, gen: GENERATORS.f3a },
    { id: "F3b_DEEP_OVERSOLD_BB", family: "F3", nameZh: "布林2.2深度超賣反彈（無體制）", regimeGated: false, maxHoldDays: 15, stopAtrMult: 2.5, targetRMult: null, exitCheck: exitF3b, gen: GENERATORS.f3b },
    { id: "F3b_DEEP_OVERSOLD_BB_RG", family: "F3", nameZh: "布林2.2深度超賣反彈（熊市防守）", regimeGated: true, maxHoldDays: 15, stopAtrMult: 2.5, targetRMult: null, exitCheck: exitF3b, gen: GENERATORS.f3b },
    { id: "F4a_RSI_DIV_V2", family: "F4", nameZh: "RSI雙/三底背馳v2（無體制）", regimeGated: false, maxHoldDays: 15, stopAtrMult: 2.5, targetRMult: 2.0, gen: GENERATORS.f4a },
    { id: "F4a_RSI_DIV_V2_RG", family: "F4", nameZh: "RSI雙/三底背馳v2（熊市防守）", regimeGated: true, maxHoldDays: 15, stopAtrMult: 2.5, targetRMult: 2.0, gen: GENERATORS.f4a },
    { id: "F4b_MACD_DIV", family: "F4", nameZh: "MACD柱底背馳（無體制）", regimeGated: false, maxHoldDays: 15, stopAtrMult: 2.5, targetRMult: 2.0, gen: GENERATORS.f4b },
    { id: "F5a_POCKET_PIVOT", family: "F5", nameZh: "口袋支點放量（無體制）", regimeGated: false, maxHoldDays: 15, stopAtrMult: 2.0, targetRMult: 2.2, gen: GENERATORS.f5a },
    { id: "F5b_OBV_60D_LEAD", family: "F5", nameZh: "OBV 60日領先突破（無體制）", regimeGated: false, maxHoldDays: 30, stopAtrMult: 2.5, targetRMult: 2.5, gen: GENERATORS.f5b },
    { id: "F5b_OBV_60D_LEAD_RG", family: "F5", nameZh: "OBV 60日領先突破（熊市防守）", regimeGated: true, maxHoldDays: 30, stopAtrMult: 2.5, targetRMult: 2.5, gen: GENERATORS.f5b },
    { id: "F6a_MTF_WK_EMA10_D_PB", family: "F6", nameZh: "週線EMA10+日線回踩/金叉（無體制）", regimeGated: false, maxHoldDays: 40, stopAtrMult: 2.5, targetRMult: 2.5, gen: GENERATORS.f6a },
    { id: "F6b_MTF_WK_RSI50_SQZ", family: "F6", nameZh: "週線RSI>50+布林擠壓（熊市防守）", regimeGated: true, maxHoldDays: 40, stopAtrMult: 2.5, targetRMult: 2.5, gen: GENERATORS.f6b },
    { id: "F7a_XS_RS_MOM_RAW", family: "F7", nameZh: "相對恒指RS動能領先（無體制）", regimeGated: false, maxHoldDays: 25, stopAtrMult: 3.0, targetRMult: null, gen: GENERATORS.f7a },
    { id: "F7a_XS_RS_MOM", family: "F7", nameZh: "相對恒指RS動能領先（熊市防守）", regimeGated: true, maxHoldDays: 25, stopAtrMult: 3.0, targetRMult: null, gen: GENERATORS.f7a },
    { id: "F7b_RS_NEW_HIGH", family: "F7", nameZh: "相對恒指RS創60日新高（熊市防守）", regimeGated: true, maxHoldDays: 45, stopAtrMult: 2.5, targetRMult: 2.5, gen: GENERATORS.f7b },
  ];

  const STRATEGY_MAP = new Map(STRATEGY_SPECS.map((s) => [s.id, s]));

  function resolveStrategy(strategyId) {
    const id = String(strategyId || "").trim();
    if (STRATEGY_MAP.has(id)) return STRATEGY_MAP.get(id);
    // Allow shorthand family IDs ("F1".."F7")
    const familyDefault = {
      F1: "F1b_MINERVINI_S2",
      F2: "F2b_DONCHIAN_55",
      F3: "F3b_DEEP_OVERSOLD_BB",
      F4: "F4a_RSI_DIV_V2",
      F5: "F5b_OBV_60D_LEAD",
      F6: "F6b_MTF_WK_RSI50_SQZ",
      F7: "F7b_RS_NEW_HIGH",
    };
    const mapped = familyDefault[id.toUpperCase()];
    return (mapped && STRATEGY_MAP.get(mapped)) || STRATEGY_MAP.get("F1b_MINERVINI_S2");
  }

  // ---------------------------------------------------------------------------
  // 4. Client-Side Single-Stock Causal Backtest Runner
  // ---------------------------------------------------------------------------
  function runClientBacktest(adjBarsInput, strategyId, costBps = 50, options = {}) {
    const bars = Array.isArray(adjBarsInput)
      ? adjBarsInput
      : (adjBarsInput && Array.isArray(adjBarsInput.adjustedBars) ? adjBarsInput.adjustedBars : []);
    const n = bars.length;
    const spec = resolveStrategy(strategyId);
    const bps = Number.isFinite(Number(costBps)) && Number(costBps) >= 0 ? Number(costBps) : 50;
    const costFrac = bps / 10000.0;

    if (n < 30) {
      return {
        strategyId: spec.id,
        strategyNameZh: spec.nameZh,
        family: spec.family,
        costBps: bps,
        regimeApplied: false,
        trades: [],
        equityCurve: bars.map((b) => ({ date: b.date, value: 1.0 })),
        buyHoldCurve: bars.map((b, i) => ({ date: b.date, value: bars[0].close > 0 ? b.close / bars[0].close : 1.0 })),
        drawdownCurve: bars.map((b) => ({ date: b.date, value: 0.0 })),
        metrics: {
          nTrades: 0, winRate: 0, profitFactor: 0, expectancy: 0, grossExpectancy: 0,
          avgWin: 0, avgLoss: 0, totalReturn: 0, buyHoldReturn: 0, excessReturn: 0,
          cagr: 0, sharpe: 0, maxDrawdown: 0, avgHoldDays: 0, timeInMarketPct: 0,
        },
      };
    }

    const hsiBars = options && Array.isArray(options.hsiBars) ? options.hsiBars : null;
    const mctx = hsiBars && hsiBars.length >= 200 ? classifyHsiRegime(hsiBars) : { regimeMap: {}, closeMap: {}, ret60Map: {} };
    const regimeApplied = Boolean(spec.regimeGated && hsiBars && hsiBars.length >= 200);

    const ind = buildStockIndicators(bars);
    const { dates, opens, highs, lows, closes, vols, atr14 } = ind;
    const signals = spec.gen(ind, mctx)
      .filter((s) => s.barIdx >= 20 && s.barIdx < n - 1)
      .sort((a, b) => a.barIdx - b.barIdx);

    const trades = [];
    const equityValues = new Array(n).fill(1.0);
    const inMarket = new Array(n).fill(false);

    let eq = 1.0;
    let lastFilledIdx = 0;
    let busyUntil = -1;

    for (const sig of signals) {
      const t = sig.barIdx;
      if (t <= busyUntil) continue;
      if (vols[t] <= 0) continue;

      if (spec.regimeGated && regimeApplied) {
        const reg = mctx.regimeMap[dates[t]] || "sideways";
        if (reg === "bear") continue;
      }

      const entryIdx = t + 1;
      if (entryIdx >= n || vols[entryIdx] <= 0 || opens[entryIdx] <= 0) continue;

      // Fill flat equity from last bar up to entry bar - 1
      for (let f = lastFilledIdx; f < entryIdx; f += 1) equityValues[f] = eq;

      const entryPrice = opens[entryIdx];
      let stopPrice = null;
      let targetPrice = null;
      if (spec.stopAtrMult != null) {
        const atrVal = atr14[t];
        if (atrVal != null && atrVal > 0) {
          const cand = entryPrice - spec.stopAtrMult * atrVal;
          stopPrice = cand > 0 ? cand : entryPrice * 0.50;
        }
      }
      if (spec.targetRMult != null && stopPrice != null && entryPrice > stopPrice) {
        targetPrice = entryPrice + spec.targetRMult * (entryPrice - stopPrice);
      }

      let exitIdx = null;
      let exitPrice = entryPrice;
      let exitReason = "time_stop";
      let pendingIndExit = false;

      for (let k = entryIdx; k < n; k += 1) {
        inMarket[k] = true;
        if (vols[k] <= 0) {
          equityValues[k] = eq * (closes[k] / entryPrice);
          continue;
        }

        const timeDue = (k - entryIdx) >= spec.maxHoldDays;
        if (pendingIndExit) {
          exitIdx = k;
          exitPrice = opens[k];
          exitReason = "indicator_exit";
          break;
        }
        if (stopPrice != null && opens[k] <= stopPrice) {
          exitIdx = k;
          exitPrice = opens[k];
          exitReason = "stop_gap";
          break;
        }
        if (timeDue) {
          exitIdx = k;
          exitPrice = opens[k];
          exitReason = "time_stop";
          break;
        }
        if (stopPrice != null && lows[k] <= stopPrice) {
          exitIdx = k;
          exitPrice = stopPrice;
          exitReason = "stop_hit";
          break;
        }
        if (targetPrice != null && highs[k] >= targetPrice) {
          exitIdx = k;
          exitPrice = targetPrice;
          exitReason = "target_hit";
          break;
        }

        // Still open at end of day k: mark-to-market
        equityValues[k] = eq * Math.max(0.01, closes[k] / entryPrice);

        if (spec.exitCheck && spec.exitCheck(k, ind)) pendingIndExit = true;
        if (spec.trailingAtrMult != null && atr14[k] != null && atr14[k] > 0) {
          const newTrail = highs[k] - spec.trailingAtrMult * atr14[k];
          if (stopPrice == null || newTrail > stopPrice) stopPrice = newTrail;
        }
      }

      if (exitIdx == null) {
        exitIdx = n - 1;
        exitPrice = closes[n - 1];
        exitReason = "end_of_sample";
      }

      const grossReturn = exitPrice / entryPrice - 1.0;
      const netReturn = grossReturn - costFrac;
      eq = eq * Math.max(0.01, 1.0 + netReturn);
      equityValues[exitIdx] = eq;
      lastFilledIdx = exitIdx + 1;
      busyUntil = exitIdx;

      trades.push({
        signalIdx: t,
        signalDate: dates[t],
        entryIdx,
        entryDate: dates[entryIdx],
        exitIdx,
        exitDate: dates[exitIdx],
        entryPrice,
        exitPrice,
        rawEntryPrice: bars[entryIdx].rawOpen ?? entryPrice,
        rawExitPrice: bars[exitIdx].rawClose ?? exitPrice,
        holdDays: Math.max(1, exitIdx - entryIdx),
        exitReason,
        entryReason: sig.reason,
        grossReturn,
        netReturn,
      });
    }

    for (let f = lastFilledIdx; f < n; f += 1) equityValues[f] = eq;

    const baseClose = closes[0] > 0 ? closes[0] : 1.0;
    const equityCurve = new Array(n);
    const buyHoldCurve = new Array(n);
    const drawdownCurve = new Array(n);
    let peak = 1.0;
    let maxDd = 0.0;
    let marketDays = 0;

    for (let i = 0; i < n; i += 1) {
      const ev = equityValues[i];
      if (ev > peak) peak = ev;
      const dd = peak > 0 ? (ev - peak) / peak : 0.0;
      if (-dd > maxDd) maxDd = -dd;
      if (inMarket[i]) marketDays += 1;
      equityCurve[i] = { date: dates[i], value: ev };
      buyHoldCurve[i] = { date: dates[i], value: closes[i] / baseClose };
      drawdownCurve[i] = { date: dates[i], value: dd };
    }

    const nTrades = trades.length;
    const rets = trades.map((t) => t.netReturn);
    const grossRets = trades.map((t) => t.grossReturn);
    const wins = rets.filter((r) => r > 0);
    const losses = rets.filter((r) => r <= 0);
    const sumW = wins.reduce((a, b) => a + b, 0);
    const sumL = Math.abs(losses.reduce((a, b) => a + b, 0));
    const pf = sumL > 0 ? sumW / sumL : (sumW > 0 ? 99.0 : 0.0);
    const meanR = nTrades > 0 ? rets.reduce((a, b) => a + b, 0) / nTrades : 0;
    const grossExp = nTrades > 0 ? grossRets.reduce((a, b) => a + b, 0) / nTrades : 0;
    const avgHold = nTrades > 0 ? trades.reduce((a, t) => a + t.holdDays, 0) / nTrades : 0;
    const totalReturn = eq - 1.0;
    const buyHoldReturn = buyHoldCurve[n - 1].value - 1.0;
    const years = Math.max(0.25, n / 252.0);
    const cagr = Math.pow(Math.max(0.01, eq), 1.0 / years) - 1.0;

    let sharpe = 0.0;
    if (nTrades >= 2) {
      const variance = rets.reduce((s, r) => s + (r - meanR) * (r - meanR), 0) / (nTrades - 1);
      const sd = Math.sqrt(variance);
      const tpy = Math.min(252.0 / Math.max(1.0, avgHold), nTrades / years);
      if (sd > 0) sharpe = (meanR / sd) * Math.sqrt(tpy);
    }

    return {
      strategyId: spec.id,
      strategyNameZh: spec.nameZh,
      family: spec.family,
      regimeGated: spec.regimeGated,
      regimeApplied,
      costBps: bps,
      trades,
      equityCurve,
      buyHoldCurve,
      drawdownCurve,
      metrics: {
        nTrades,
        winRate: nTrades > 0 ? wins.length / nTrades : 0,
        profitFactor: pf,
        expectancy: meanR,
        grossExpectancy: grossExp,
        avgWin: wins.length > 0 ? sumW / wins.length : 0,
        avgLoss: losses.length > 0 ? losses.reduce((a, b) => a + b, 0) / losses.length : 0,
        totalReturn,
        buyHoldReturn,
        excessReturn: totalReturn - buyHoldReturn,
        cagr,
        sharpe,
        maxDrawdown: maxDd,
        avgHoldDays: avgHold,
        timeInMarketPct: n > 0 ? (marketDays / n) * 100 : 0,
      },
    };
  }

  // ---------------------------------------------------------------------------
  // 5. HiDPI Canvas Chart Renderer & Interactive Mini-Backtest Panel
  // ---------------------------------------------------------------------------
  const PAYLOAD_CACHE = new Map();
  let HSI_CACHE_PROMISE = null;

  function escHtml(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtPrice(p) {
    if (p == null || !Number.isFinite(p)) return "—";
    const absP = Math.abs(p);
    return absP < 1 ? p.toFixed(4) : (absP <= 10 ? p.toFixed(3) : p.toFixed(2));
  }

  function fmtPct(r, dp = 2, signed = true) {
    if (r == null || !Number.isFinite(r)) return "—";
    const pct = r * 100;
    const prefix = signed && pct > 0 ? "+" : "";
    return `${prefix}${pct.toFixed(dp)}%`;
  }

  function normalizeCode5(raw) {
    const cleaned = String(raw || "").trim().toUpperCase().replace(/\.HK$/, "").replace(/^HK/, "");
    const digits = cleaned.replace(/\D/g, "");
    return digits ? digits.padStart(5, "0").slice(-5) : "00000";
  }

  async function fetchKlineJson(symbol, fetchFn) {
    const fn = fetchFn || (typeof fetch === "function" ? fetch : null);
    if (!fn) throw new Error("瀏覽器不支援 fetch");
    const url = `${TENCENT_KLINE_URL}?param=${encodeURIComponent(symbol)},day,,,2000,qfq`;
    const resp = await fn(url, { method: "GET" });
    if (!resp || !resp.ok) {
      throw new Error(`行情介面回應異常（HTTP ${resp ? resp.status : "ERR"}）`);
    }
    return resp.json();
  }

  async function fetchHsiBarsCached(fetchFn) {
    if (HSI_CACHE_PROMISE) return HSI_CACHE_PROMISE;
    HSI_CACHE_PROMISE = (async () => {
      try {
        const json = await fetchKlineJson("hkHSI", fetchFn);
        const parsed = parseTencentPayload(json, "hkHSI");
        if (parsed.bars.length >= 200) return parsed.bars;
      } catch (_err) {
        // Silent fallback to un-gated single-stock replay
      }
      return null;
    })();
    return HSI_CACHE_PROMISE;
  }

  function drawChart(canvas, adjBars, btResult, viewBarsCount, hoverIdx) {
    if (!canvas || !adjBars.length) return null;
    const rect = canvas.getBoundingClientRect();
    const width = Math.max(300, Math.floor(rect.width || canvas.clientWidth || 640));
    const height = Math.max(320, Math.floor(rect.height || 380));
    const dpr = Math.min(2.5, (typeof window !== "undefined" && window.devicePixelRatio) || 1);

    if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
    }

    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    // Resolve palette from CSS vars with safe institutional defaults
    const cs = typeof getComputedStyle === "function" ? getComputedStyle(canvas) : null;
    const cBg = (cs && cs.getPropertyValue("--surface").trim()) || "#ffffff";
    const cGrid = (cs && cs.getPropertyValue("--border").trim()) || "#e2e8f0";
    const cText = (cs && cs.getPropertyValue("--text-muted").trim()) || "#64748b";
    const cPrimary = (cs && cs.getPropertyValue("--primary").trim()) || "#0f4c81";
    const cUp = (cs && cs.getPropertyValue("--up").trim()) || "#15803d";
    const cDown = (cs && cs.getPropertyValue("--down").trim()) || "#b91c1c";
    const cTeal = (cs && cs.getPropertyValue("--teal").trim()) || "#0d9488";
    const cAmber = (cs && cs.getPropertyValue("--amber").trim()) || "#b45309";

    ctx.fillStyle = cBg;
    ctx.fillRect(0, 0, width, height);

    const total = adjBars.length;
    const startIdx = Math.max(0, total - (viewBarsCount > 0 ? viewBarsCount : total));
    const count = total - startIdx;
    const padL = 56;
    const padR = 14;
    const padT = 16;
    const plotW = Math.max(100, width - padL - padR);

    // Vertical layout: Price (52%) | Gap (16px) | Equity (24%) | Gap (14px) | Drawdown (16%)
    const availH = height - padT - 24 - 30;
    const priceH = Math.round(availH * 0.54);
    const eqTop = padT + priceH + 16;
    const eqH = Math.round(availH * 0.27);
    const ddTop = eqTop + eqH + 14;
    const ddH = Math.max(38, availH - priceH - eqH);

    const xOf = (i) => (count <= 1 ? padL + plotW / 2 : padL + ((i - startIdx) / (count - 1)) * plotW);

    // 1. Price Panel bounds
    let pMin = Infinity;
    let pMax = -Infinity;
    for (let i = startIdx; i < total; i += 1) {
      if (adjBars[i].low < pMin) pMin = adjBars[i].low;
      if (adjBars[i].high > pMax) pMax = adjBars[i].high;
    }
    if (!(pMax > pMin)) {
      pMin *= 0.95;
      pMax *= 1.05;
    }
    const pPad = (pMax - pMin) * 0.08;
    pMin = Math.max(0.0001, pMin - pPad);
    pMax += pPad;
    const yPrice = (v) => padT + priceH - ((v - pMin) / (pMax - pMin)) * priceH;

    // Price gridlines & labels
    ctx.strokeStyle = cGrid;
    ctx.lineWidth = 1;
    ctx.font = "11px -apple-system, BlinkMacSystemFont, 'SF Pro Text', sans-serif";
    ctx.fillStyle = cText;
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (let g = 0; g <= 3; g += 1) {
      const val = pMin + ((pMax - pMin) * g) / 3;
      const y = yPrice(val);
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(padL + plotW, y);
      ctx.stroke();
      ctx.fillText(fmtPrice(val), padL - 6, y);
    }

    // Panel label
    ctx.textAlign = "left";
    ctx.fillStyle = cText;
    ctx.fillText("乘法復權股價（港元）與買賣訊號", padL + 4, padT + 8);

    // Draw candles (<= 280 bars) or crisp close line
    const useCandles = count <= 280;
    if (useCandles) {
      const cw = Math.max(2, Math.min(8, (plotW / count) * 0.65));
      for (let i = startIdx; i < total; i += 1) {
        const b = adjBars[i];
        const x = xOf(i);
        const col = b.close >= b.open ? cUp : cDown;
        ctx.strokeStyle = col;
        ctx.fillStyle = col;
        ctx.beginPath();
        ctx.moveTo(x, yPrice(b.high));
        ctx.lineTo(x, yPrice(b.low));
        ctx.stroke();
        const yO = yPrice(b.open);
        const yC = yPrice(b.close);
        const top = Math.min(yO, yC);
        const bh = Math.max(1.2, Math.abs(yC - yO));
        ctx.fillRect(x - cw / 2, top, cw, bh);
      }
    } else {
      ctx.strokeStyle = cPrimary;
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      for (let i = startIdx; i < total; i += 1) {
        const x = xOf(i);
        const y = yPrice(adjBars[i].close);
        if (i === startIdx) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
    }

    // Subtle corporate-action ticks along bottom of price pane
    ctx.fillStyle = cAmber;
    for (let i = startIdx; i < total; i += 1) {
      if (adjBars[i].hasCorpAction) {
        ctx.fillRect(xOf(i) - 1, padT + priceH - 4, 2, 4);
      }
    }

    // Trade buy/sell arrows
    for (const tr of btResult.trades) {
      if (tr.entryIdx >= startIdx && tr.entryIdx < total) {
        const x = xOf(tr.entryIdx);
        const y = Math.min(padT + priceH - 5, yPrice(adjBars[tr.entryIdx].low) + 9);
        ctx.fillStyle = cUp;
        ctx.beginPath();
        ctx.moveTo(x, y - 7);
        ctx.lineTo(x - 4.5, y + 1);
        ctx.lineTo(x + 4.5, y + 1);
        ctx.closePath();
        ctx.fill();
      }
      if (tr.exitIdx >= startIdx && tr.exitIdx < total) {
        const x = xOf(tr.exitIdx);
        const y = Math.max(padT + 12, yPrice(adjBars[tr.exitIdx].high) - 9);
        ctx.fillStyle = tr.exitReason === "target_hit" ? cTeal : (tr.exitReason.startsWith("stop") ? cDown : cAmber);
        ctx.beginPath();
        ctx.moveTo(x, y + 7);
        ctx.lineTo(x - 4.5, y - 1);
        ctx.lineTo(x + 4.5, y - 1);
        ctx.closePath();
        ctx.fill();
      }
    }

    // 2. Equity vs Buy-and-Hold Panel (rebased to 1.0 at startIdx for clean visual comparison)
    const eqBase = btResult.equityCurve[startIdx].value || 1.0;
    const bhBase = btResult.buyHoldCurve[startIdx].value || 1.0;
    let eqMin = Infinity;
    let eqMax = -Infinity;
    for (let i = startIdx; i < total; i += 1) {
      const ev = btResult.equityCurve[i].value / eqBase;
      const bv = btResult.buyHoldCurve[i].value / bhBase;
      if (ev < eqMin) eqMin = ev;
      if (bv < eqMin) eqMin = bv;
      if (ev > eqMax) eqMax = ev;
      if (bv > eqMax) eqMax = bv;
    }
    if (!(eqMax > eqMin)) {
      eqMin = 0.9;
      eqMax = 1.1;
    }
    const eqPad = (eqMax - eqMin) * 0.1;
    eqMin = Math.max(0.05, eqMin - eqPad);
    eqMax += eqPad;
    const yEq = (v) => eqTop + eqH - ((v - eqMin) / (eqMax - eqMin)) * eqH;

    ctx.strokeStyle = cGrid;
    ctx.lineWidth = 1;
    ctx.textAlign = "right";
    for (let g = 0; g <= 2; g += 1) {
      const val = eqMin + ((eqMax - eqMin) * g) / 2;
      const y = yEq(val);
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(padL + plotW, y);
      ctx.stroke();
      ctx.fillStyle = cText;
      ctx.fillText(val.toFixed(2), padL - 6, y);
    }

    ctx.textAlign = "left";
    ctx.fillStyle = cText;
    ctx.fillText("策略淨值（藍實線）vs 買入持有（灰虛線）", padL + 4, eqTop + 7);

    // Buy & Hold dashed line
    ctx.save();
    ctx.strokeStyle = cText;
    ctx.lineWidth = 1.2;
    ctx.setLineDash([4, 3]);
    ctx.beginPath();
    for (let i = startIdx; i < total; i += 1) {
      const x = xOf(i);
      const y = yEq(btResult.buyHoldCurve[i].value / bhBase);
      if (i === startIdx) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
    ctx.restore();

    // Strategy equity solid line
    ctx.strokeStyle = cPrimary;
    ctx.lineWidth = 1.8;
    ctx.beginPath();
    for (let i = startIdx; i < total; i += 1) {
      const x = xOf(i);
      const y = yEq(btResult.equityCurve[i].value / eqBase);
      if (i === startIdx) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();

    // 3. Drawdown Subplot
    let minDd = -0.05;
    for (let i = startIdx; i < total; i += 1) {
      if (btResult.drawdownCurve[i].value < minDd) minDd = btResult.drawdownCurve[i].value;
    }
    const yDd = (v) => ddTop + (v / minDd) * ddH; // 0 at top, minDd at bottom

    ctx.strokeStyle = cGrid;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(padL, ddTop);
    ctx.lineTo(padL + plotW, ddTop);
    ctx.moveTo(padL, ddTop + ddH);
    ctx.lineTo(padL + plotW, ddTop + ddH);
    ctx.stroke();

    ctx.fillStyle = "rgba(185, 28, 28, 0.16)";
    ctx.beginPath();
    ctx.moveTo(xOf(startIdx), ddTop);
    for (let i = startIdx; i < total; i += 1) {
      ctx.lineTo(xOf(i), yDd(btResult.drawdownCurve[i].value));
    }
    ctx.lineTo(xOf(total - 1), ddTop);
    ctx.closePath();
    ctx.fill();

    ctx.strokeStyle = cDown;
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    for (let i = startIdx; i < total; i += 1) {
      const x = xOf(i);
      const y = yDd(btResult.drawdownCurve[i].value);
      if (i === startIdx) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();

    ctx.textAlign = "right";
    ctx.fillStyle = cText;
    ctx.fillText("0%", padL - 6, ddTop + 4);
    ctx.fillText(`${(minDd * 100).toFixed(0)}%`, padL - 6, ddTop + ddH - 3);
    ctx.textAlign = "left";
    ctx.fillText("動態回撤", padL + 4, ddTop + 8);

    // Date axis labels
    ctx.fillStyle = cText;
    ctx.textBaseline = "top";
    const tickCount = width < 420 ? 3 : 5;
    for (let t = 0; t < tickCount; t += 1) {
      const idx = startIdx + Math.round(((count - 1) * t) / Math.max(1, tickCount - 1));
      const x = xOf(idx);
      ctx.textAlign = t === 0 ? "left" : (t === tickCount - 1 ? "right" : "center");
      ctx.fillText(adjBars[idx].date, x, ddTop + ddH + 6);
    }

    // Crosshair hover guide
    if (hoverIdx != null && hoverIdx >= startIdx && hoverIdx < total) {
      const hx = xOf(hoverIdx);
      ctx.save();
      ctx.strokeStyle = cAmber;
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(hx, padT);
      ctx.lineTo(hx, ddTop + ddH);
      ctx.stroke();
      ctx.restore();
    }

    return { startIdx, count, padL, plotW };
  }

  function renderMiniBacktest(containerEl, stock, summaryData = null, options = {}) {
    if (!containerEl) return null;
    const s = stock || {};
    const code5 = normalizeCode5(s.code || s.id || "");
    const symbol = `hk${code5}`;

    const summaryStratMap = new Map();
    if (summaryData && Array.isArray(summaryData.strategies)) {
      for (const st of summaryData.strategies) summaryStratMap.set(st.id, st);
    }

    // Pick initial strategy: first triggered strategy on stock, else F1b_MINERVINI_S2
    let defaultStrat = "F1b_MINERVINI_S2";
    if (Array.isArray(s.triggeredStrategies) && s.triggeredStrategies.length) {
      const firstTrig = s.triggeredStrategies[0];
      if (STRATEGY_MAP.has(firstTrig)) defaultStrat = firstTrig;
    } else if (options.strategyId && STRATEGY_MAP.has(options.strategyId)) {
      defaultStrat = options.strategyId;
    }

    const state = {
      strategyId: defaultStrat,
      costBps: options.costBps != null ? Number(options.costBps) : 50,
      viewBars: options.viewBars != null ? Number(options.viewBars) : 2000,
      adjBars: [],
      anomalies: [],
      hsiBars: null,
      btResult: null,
      layout: null,
      hoverIdx: null,
    };

    const stratOptionsHtml = STRATEGY_SPECS.map((spec) => {
      const meta = summaryStratMap.get(spec.id);
      const badge = meta && meta.promotionLabelZh ? ` [${meta.promotionLabelZh}]` : "";
      return `<option value="${escHtml(spec.id)}"${spec.id === state.strategyId ? " selected" : ""}>${escHtml(spec.id)} · ${escHtml(spec.nameZh)}${escHtml(badge)}</option>`;
    }).join("");

    containerEl.innerHTML = `
      <section class="hkex-mb-panel" aria-label="2,000 日 K 線迷你回測器 ${escHtml(code5)}">
        <div class="hkex-mb-head">
          <div>
            <h4 class="hkex-mb-title">即時 2,000 日乘法復權回測（${escHtml(code5)}.HK）</h4>
            <p class="hkex-mb-sub" data-mb="status">準備拉取授權 K 線數據…</p>
          </div>
          <div class="hkex-mb-controls">
            <label class="hkex-mb-ctrl">
              <span>策略</span>
              <select data-mb-in="strategy">${stratOptionsHtml}</select>
            </label>
            <label class="hkex-mb-ctrl">
              <span>雙邊成本</span>
              <select data-mb-in="cost">
                <option value="40"${state.costBps === 40 ? " selected" : ""}>0.40%（40 bps）</option>
                <option value="50"${state.costBps === 50 ? " selected" : ""}>0.50%（50 bps）</option>
                <option value="75"${state.costBps === 75 ? " selected" : ""}>0.75%（75 bps）</option>
                <option value="100"${state.costBps === 100 ? " selected" : ""}>1.00%（100 bps）</option>
              </select>
            </label>
            <label class="hkex-mb-ctrl">
              <span>區間</span>
              <select data-mb-in="window">
                <option value="2000"${state.viewBars === 2000 ? " selected" : ""}>全部（2,000 日）</option>
                <option value="756"${state.viewBars === 756 ? " selected" : ""}>近 3 年</option>
                <option value="252"${state.viewBars === 252 ? " selected" : ""}>近 1 年</option>
              </select>
            </label>
          </div>
        </div>

        <div class="hkex-mb-error" data-mb="error" role="alert" hidden>
          <span data-mb="error-text"></span>
          <button type="button" class="hkex-mb-retry" data-mb-action="retry">重試拉取</button>
        </div>

        <div class="hkex-mb-hud" data-mb="hud">移動滑鼠或輕觸圖表以檢視每日復權價、淨值與回撤</div>
        <div class="hkex-mb-canvas-wrap">
          <canvas class="hkex-mb-canvas" data-mb="canvas" height="380" role="img" aria-label="${escHtml(code5)} 復權K線與策略資金曲線"></canvas>
        </div>

        <div class="hkex-mb-kpis" data-mb="kpis"></div>
        <div class="hkex-mb-note" data-mb="note"></div>
      </section>
    `;

    const elStatus = containerEl.querySelector('[data-mb="status"]');
    const elError = containerEl.querySelector('[data-mb="error"]');
    const elErrorText = containerEl.querySelector('[data-mb="error-text"]');
    const elRetry = containerEl.querySelector('[data-mb-action="retry"]');
    const elStrat = containerEl.querySelector('[data-mb-in="strategy"]');
    const elCost = containerEl.querySelector('[data-mb-in="cost"]');
    const elWin = containerEl.querySelector('[data-mb-in="window"]');
    const elHud = containerEl.querySelector('[data-mb="hud"]');
    const elCanvas = containerEl.querySelector('[data-mb="canvas"]');
    const elKpis = containerEl.querySelector('[data-mb="kpis"]');
    const elNote = containerEl.querySelector('[data-mb="note"]');

    let resizeObserver = null;
    let alive = true;

    function updateHud(idx) {
      if (!state.btResult || !state.adjBars.length) return;
      const i = idx != null ? Math.max(0, Math.min(state.adjBars.length - 1, idx)) : state.adjBars.length - 1;
      const bar = state.adjBars[i];
      const eq = state.btResult.equityCurve[i].value;
      const bh = state.btResult.buyHoldCurve[i].value;
      const dd = state.btResult.drawdownCurve[i].value;
      const hitTrade = state.btResult.trades.find((t) => t.entryIdx === i || t.exitIdx === i);
      let evtText = "";
      if (hitTrade && hitTrade.entryIdx === i) evtText = ` · ▲ 買入：${hitTrade.entryReason}`;
      else if (hitTrade && hitTrade.exitIdx === i) evtText = ` · ▼ 賣出（${hitTrade.exitReason}）：${fmtPct(hitTrade.netReturn)}`;
      else if (bar.hasCorpAction) evtText = ` · 除權日`;

      elHud.textContent =
        `${bar.date} · 復權收 ${fmtPrice(bar.close)} 港元（原始 ${fmtPrice(bar.rawClose)} 港元 · 因子 ${bar.cumFactor.toFixed(4)}）` +
        ` · 淨值 ${eq.toFixed(3)} · 買持 ${bh.toFixed(3)} · 回撤 ${fmtPct(dd)}${evtText}`;
    }

    function recomputeAndDraw() {
      if (!state.adjBars.length || !alive) return;
      state.btResult = runClientBacktest(state.adjBars, state.strategyId, state.costBps, { hsiBars: state.hsiBars });
      const m = state.btResult.metrics;
      state.layout = drawChart(elCanvas, state.adjBars, state.btResult, state.viewBars, state.hoverIdx);
      updateHud(state.hoverIdx);

      elKpis.innerHTML = `
        <div class="hkex-mb-kpi"><span>交易次數</span><strong>${m.nTrades} 筆</strong></div>
        <div class="hkex-mb-kpi"><span>勝率</span><strong>${(m.winRate * 100).toFixed(1)}%</strong></div>
        <div class="hkex-mb-kpi"><span>淨期望值/筆</span><strong class="${m.expectancy >= 0 ? "up" : "down"}">${fmtPct(m.expectancy)}</strong></div>
        <div class="hkex-mb-kpi"><span>盈虧比（PF）</span><strong>${m.profitFactor.toFixed(2)}</strong></div>
        <div class="hkex-mb-kpi"><span>策略總回報</span><strong class="${m.totalReturn >= 0 ? "up" : "down"}">${fmtPct(m.totalReturn)}</strong></div>
        <div class="hkex-mb-kpi"><span>買入持有</span><strong class="${m.buyHoldReturn >= 0 ? "up" : "down"}">${fmtPct(m.buyHoldReturn)}</strong></div>
        <div class="hkex-mb-kpi"><span>最大回撤</span><strong class="down">-${(m.maxDrawdown * 100).toFixed(1)}%</strong></div>
        <div class="hkex-mb-kpi"><span>平均持倉</span><strong>${m.avgHoldDays.toFixed(1)} 日</strong></div>
      `;

      const regimeHint =
        state.btResult.regimeGated && !state.btResult.regimeApplied
          ? "註：目前離線或未取得恒指序列，熊市防守閘門暫未套用。"
          : (state.btResult.regimeApplied ? "已連動恒指 2,000 日體制閘門（bear 停開新倉）。" : "");
      const metaSummary = summaryStratMap.get(state.strategyId);
      const byBps = metaSummary && metaSummary.oosMetrics && metaSummary.oosMetrics.byCostBps;
      const bpsKey = String(state.costBps);
      const oosBpsKey = byBps && byBps[bpsKey] ? bpsKey : (byBps && byBps["50"] ? "50" : null);
      const oosStats = oosBpsKey ? byBps[oosBpsKey] : (metaSummary && metaSummary.oosMetrics && metaSummary.oosMetrics.netExpectancy != null ? metaSummary.oosMetrics : null);
      const oosLine = oosStats
        ? `全市場 8 年樣本外（${oosBpsKey || "50"} bps）淨期望值：${fmtPct(oosStats.netExpectancy)}（${metaSummary.promotionLabelZh || metaSummary.promotionStatus}）`
        : "";
      elNote.textContent = [
        `已完成 ${state.adjBars.length} 根日線乘法總回報復權（最新因子 1.0000，異常記錄 ${state.anomalies.length} 項）。`,
        oosLine,
        regimeHint,
      ].filter(Boolean).join(" ");
    }

    async function loadData(forceRefresh = false) {
      elError.hidden = true;
      elStatus.textContent = `正在載入 ${code5}.HK 最多 2,000 交易日數據…`;

      try {
        let json;
        if (options.rawPayload && !forceRefresh) {
          json = options.rawPayload;
        } else if (PAYLOAD_CACHE.has(symbol) && !forceRefresh) {
          json = PAYLOAD_CACHE.get(symbol);
        } else {
          json = await fetchKlineJson(symbol, options.fetchFn);
          PAYLOAD_CACHE.set(symbol, json);
        }

        const parsed = parseTencentPayload(json, code5);
        if (!parsed.bars.length) {
          throw new Error(parsed.error || "未取得有效日線 K 線數據");
        }
        const adj = adjustBarsMultiplicative(parsed.bars);
        state.adjBars = adj.adjustedBars;
        state.anomalies = adj.anomalies;

        // Fetch HSI benchmark for regime gating / RS calculations (graceful non-blocking fallback)
        if (Array.isArray(options.hsiBars)) {
          state.hsiBars = options.hsiBars;
        } else {
          state.hsiBars = await fetchHsiBarsCached(options.fetchFn);
        }

        const firstDt = state.adjBars[0].date;
        const lastDt = state.adjBars[state.adjBars.length - 1].date;
        elStatus.textContent = `${firstDt} 至 ${lastDt} · ${state.adjBars.length} 日（來源：proxy.finance.qq.com，${parsed.sourceKey}）`;
        recomputeAndDraw();
      } catch (err) {
        if (!alive) return;
        elStatus.textContent = "載入失敗（離線或介面限流）";
        elErrorText.textContent = `無法載入 ${code5}.HK 的 2,000 日 K 線：${err && err.message ? err.message : "網絡錯誤"}。請稍後重試。`;
        elError.hidden = false;
      }
    }

    function handlePointer(evt) {
      if (!state.layout || !state.adjBars.length) return;
      const rect = elCanvas.getBoundingClientRect();
      const x = evt.clientX - rect.left;
      const { startIdx, count, padL, plotW } = state.layout;
      if (count <= 1) return;
      const rel = Math.max(0, Math.min(1, (x - padL) / plotW));
      const idx = startIdx + Math.round(rel * (count - 1));
      if (idx !== state.hoverIdx) {
        state.hoverIdx = idx;
        drawChart(elCanvas, state.adjBars, state.btResult, state.viewBars, state.hoverIdx);
        updateHud(idx);
      }
    }

    elStrat.addEventListener("change", () => {
      state.strategyId = elStrat.value;
      recomputeAndDraw();
    });
    elCost.addEventListener("change", () => {
      state.costBps = Number(elCost.value);
      recomputeAndDraw();
    });
    elWin.addEventListener("change", () => {
      state.viewBars = Number(elWin.value);
      recomputeAndDraw();
    });
    elRetry.addEventListener("click", () => loadData(true));
    elCanvas.addEventListener("pointermove", handlePointer);
    elCanvas.addEventListener("pointerdown", handlePointer);
    elCanvas.addEventListener("pointerleave", () => {
      state.hoverIdx = null;
      if (state.btResult) {
        drawChart(elCanvas, state.adjBars, state.btResult, state.viewBars, null);
        updateHud(null);
      }
    });

    if (typeof ResizeObserver === "function") {
      resizeObserver = new ResizeObserver(() => {
        if (state.btResult && alive) {
          state.layout = drawChart(elCanvas, state.adjBars, state.btResult, state.viewBars, state.hoverIdx);
        }
      });
      resizeObserver.observe(elCanvas);
    }

    const ready = loadData(false);

    return {
      ready,
      reload: () => loadData(true),
      destroy: () => {
        alive = false;
        if (resizeObserver) resizeObserver.disconnect();
      },
      getResult: () => state.btResult,
      getAdjustedBars: () => state.adjBars,
    };
  }

  const api = {
    TENCENT_KLINE_URL,
    DEFAULT_FX_RATES,
    STRATEGY_SPECS,
    parseCorpAction,
    adjustBarsMultiplicative,
    parseTencentPayload,
    buildStockIndicators,
    runClientBacktest,
    renderMiniBacktest,
  };

  if (typeof window !== "undefined") {
    window.HKEXMiniBacktest = api;
  } else if (typeof globalThis !== "undefined") {
    globalThis.HKEXMiniBacktest = api;
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})();
