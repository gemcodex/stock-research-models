/**
 * Multi-Market Stock Technical Analysis Screener UI Controller
 * Follows Modern Web Guidance for tabs, sortable tables (Invoker Commands + moveBefore),
 * and native <dialog closedby="any"> with HiDPI Canvas candlestick & indicator charts.
 */
(function () {
  "use strict";

  const CUSTOM_STORAGE_KEY = "gemcodex_screener_custom_v1";
  const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

  const state = {
    updatedAtHkt: "",
    baseStocks: [],
    customStocks: [],
    liveOverrides: {}, // id -> { price, changePct }
    liveOk: false,
    liveTimeHkt: "",
    preset: "all",
    market: "ALL",
    sortKey: "techScore",
    sortDir: "descending",
    currentFiltered: [],
    chart: {
      stock: null,
      tf: "day", // "day" | "week"
      sub: "macd", // "macd" | "rsi" | "kdj"
      bars: [],
      series: null,
      hoverIdx: -1,
      layout: null,
    },
    liveKlineCache: new Map(), // id -> 260-bar analyzed OHLCV
  };

  const els = {
    universeBadge: document.getElementById("universe-badge"),
    statusDot: document.getElementById("status-dot"),
    statusText: document.getElementById("status-text"),
    matchSummary: document.getElementById("match-summary"),
    breadthKpis: document.getElementById("breadth-kpis"),
    presetTabs: document.getElementById("preset-tabs"),
    marketPills: document.getElementById("market-pills"),
    fltSector: document.getElementById("flt-sector"),
    fltSearch: document.getElementById("flt-search"),
    fltRsiMin: document.getElementById("flt-rsi-min"),
    fltRsiMax: document.getElementById("flt-rsi-max"),
    fltScore: document.getElementById("flt-score"),
    fltRs: document.getElementById("flt-rs"),
    fltVol: document.getElementById("flt-vol"),
    fltMa: document.getElementById("flt-ma"),
    fltMacd: document.getElementById("flt-macd"),
    fltWeekly: document.getElementById("flt-weekly"),
    fltBb: document.getElementById("flt-bb"),
    flt52h: document.getElementById("flt-52h"),
    btnReset: document.getElementById("btn-reset-filters"),
    customInput: document.getElementById("custom-ticker-input"),
    btnScanCustom: document.getElementById("btn-scan-custom"),
    btnClearCustom: document.getElementById("btn-clear-custom"),
    customStatus: document.getElementById("custom-scan-status"),
    table: document.getElementById("screener-table"),
    tbody: document.getElementById("screener-tbody"),
    sortStatus: document.getElementById("sort-status"),
    mobileCards: document.getElementById("screener-mobile-cards"),
    emptyState: document.getElementById("empty-state"),
    btnExportCsv: document.getElementById("btn-export-csv"),
    btnRefreshLive: document.getElementById("btn-refresh-live"),
    dialog: document.getElementById("chart-dialog"),
    dlgTitle: document.getElementById("dialog-title"),
    dlgSub: document.getElementById("dialog-sub"),
    btnLoad260: document.getElementById("btn-load-260"),
    dlgTvLink: document.getElementById("dlg-tv-link"),
    dlgModelLink: document.getElementById("dlg-model-link"),
    chartHud: document.getElementById("chart-hud"),
    canvas: document.getElementById("kline-canvas"),
    diagGrid: document.getElementById("diag-grid"),
    ovMa20: document.getElementById("ov-ma20"),
    ovMa50: document.getElementById("ov-ma50"),
    ovMa200: document.getElementById("ov-ma200"),
    ovBoll: document.getElementById("ov-boll"),
  };

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtNum(val, dec = 2, suffix = "") {
    if (val == null || !Number.isFinite(val)) return "—";
    return `${val.toFixed(dec)}${suffix}`;
  }

  function fmtSigned(val, dec = 2, suffix = "%") {
    if (val == null || !Number.isFinite(val)) return "—";
    return `${val > 0 ? "+" : ""}${val.toFixed(dec)}${suffix}`;
  }

  function fmtPrice(val, currency) {
    if (val == null || !Number.isFinite(val)) return "—";
    if (currency === "KRW") return `₩${Math.round(val).toLocaleString("en-US")}`;
    const sym =
      currency === "USD" ? "$" :
      currency === "CNY" ? "¥" :
      currency === "AUD" ? "A$" :
      currency === "TWD" ? "NT$" : "HK$";
    const dec = val < 1 ? 3 : 2;
    return `${sym}${val.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec })}`;
  }

  function fmtVol(v) {
    if (v == null || !Number.isFinite(v)) return "—";
    if (v >= 1e8) return `${(v / 1e8).toFixed(2)}億`;
    if (v >= 1e4) return `${(v / 1e4).toFixed(1)}萬`;
    return String(Math.round(v));
  }

  function getAllStocks() {
    const byId = new Map();
    for (const s of state.baseStocks) byId.set(s.id, s);
    for (const c of state.customStocks) byId.set(c.id, c);
    return Array.from(byId.values());
  }

  function getEffectivePrice(s) {
    const ov = state.liveOverrides[s.id];
    if (ov && Number.isFinite(ov.price) && ov.price > 0) {
      return { price: ov.price, chg1d: ov.changePct, isLive: true };
    }
    return { price: s.price, chg1d: s.chg1d, isLive: false };
  }

  function tradingViewUrl(s) {
    let sym = s.id;
    if (s.market === "HK") {
      sym = `HKEX:${parseInt(s.id.replace(".HK", ""), 10)}`;
    } else if (s.market === "CN") {
      const [code, ex] = s.id.split(".");
      sym = `${ex === "SZ" ? "SZSE" : "SSE"}:${code}`;
    } else if (s.market === "KR") {
      sym = `KRX:${s.id.replace(".KS", "")}`;
    } else if (s.market === "AU") {
      sym = `ASX:${s.id.replace(".AX", "")}`;
    } else if (s.market === "TW") {
      sym = `TWSE:${s.id.replace(".TW", "")}`;
    } else {
      sym = s.id.replace("-", ".");
    }
    return `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(sym)}`;
  }

  function matchesMarket(s, mkt) {
    if (mkt === "ALL") return true;
    if (mkt === "INTL") return s.market === "KR" || s.market === "AU" || s.market === "TW";
    if (mkt === "CUSTOM") return Boolean(s.isCustom);
    return s.market === mkt;
  }

  function matchesPreset(s, preset) {
    switch (preset) {
      case "stage2":
        return s.minerviniScore >= 6 && s.rsRating >= 70;
      case "bull":
        return s.maTrend === "bull_stack" && (s.weeklyTrend === "up" || s.weeklyTrend === "cross_up");
      case "macd":
        return (
          (s.macd.state === "golden_cross" ||
            (s.macd.hist != null && s.macd.prevHist != null && s.macd.hist > 0 && s.macd.prevHist <= 0)) &&
          s.rsi14 != null && s.rsi14 >= 45 && s.rsi14 <= 75
        );
      case "oversold":
        return (s.rsi14 != null && s.rsi14 <= 35) || (s.kdj && s.kdj.j != null && s.kdj.j <= 15);
      case "breakout":
        return Boolean(s.volBreakout) || Boolean(s.high20Breakout && s.volRatio != null && s.volRatio >= 1.3);
      case "squeeze":
        return Boolean(s.bbSqueeze) && (s.distSma20Pct != null && s.distSma20Pct >= 0);
      case "model":
        return Boolean(s.modelLink);
      default:
        return true;
    }
  }

  function signalMeta(sig) {
    switch (sig) {
      case "strong_buy": return { label: "強力偏多", cls: "s-strong" };
      case "buy": return { label: "偏多", cls: "s-buy" };
      case "oversold_watch": return { label: "超賣觀察", cls: "s-neutral" };
      case "bearish": return { label: "偏弱", cls: "s-bear" };
      default: return { label: "中性", cls: "s-neutral" };
    }
  }

  function buildSignalTags(s) {
    const tags = [];
    if (s.isCustom) tags.push(`<span class="stag custom">自訂</span>`);
    if (s.minerviniScore >= 6 && s.rsRating >= 70) tags.push(`<span class="stag bull">Stage2</span>`);
    if (s.maTrend === "bull_stack") tags.push(`<span class="stag bull">多排</span>`);
    else if (s.maTrend === "bear_stack") tags.push(`<span class="stag bear">空排</span>`);
    if (s.maCross === "ma50_200_golden") tags.push(`<span class="stag bull">50/200金叉</span>`);
    else if (s.maCross === "ma20_50_golden") tags.push(`<span class="stag bull">20/50金叉</span>`);
    else if (s.maCross === "ma50_200_death") tags.push(`<span class="stag bear">50/200死叉</span>`);
    if (s.macd.state === "golden_cross") tags.push(`<span class="stag bull">MACD金叉</span>`);
    else if (s.macd.state === "death_cross") tags.push(`<span class="stag bear">MACD死叉</span>`);
    if (s.weeklyTrend === "cross_up") tags.push(`<span class="stag info">週線突破</span>`);
    if (s.volBreakout) tags.push(`<span class="stag warn">放量突破</span>`);
    if (s.bbSqueeze) tags.push(`<span class="stag info">布林縮口</span>`);
    if (s.rsi14 != null && s.rsi14 <= 35) tags.push(`<span class="stag warn">超賣</span>`);
    if (s.rsi14 != null && s.rsi14 >= 70) tags.push(`<span class="stag bear">超買</span>`);
    return tags.slice(0, 4).join("");
  }

  function populateSectors() {
    const prev = els.fltSector.value || "ALL";
    const sectors = new Set();
    for (const s of getAllStocks()) {
      if (s.sector) sectors.add(s.sector);
    }
    const sorted = Array.from(sectors).sort((a, b) => collator.compare(a, b));
    els.fltSector.innerHTML =
      `<option value="ALL">全部板塊 (${sorted.length})</option>` +
      sorted.map((sec) => `<option value="${esc(sec)}">${esc(sec)}</option>`).join("");
    if (sectors.has(prev)) els.fltSector.value = prev;
  }

  function getSortValue(s, key) {
    const eff = getEffectivePrice(s);
    switch (key) {
      case "id": return s.id;
      case "price": return eff.price ?? -Infinity;
      case "chg1d": return eff.chg1d ?? -Infinity;
      case "macdHist": return s.macd ? (s.macd.hist ?? -Infinity) : -Infinity;
      case "kdjJ": return s.kdj ? (s.kdj.j ?? -Infinity) : -Infinity;
      default: {
        const v = s[key];
        return typeof v === "number" && Number.isFinite(v) ? v : -Infinity;
      }
    }
  }

  function compareStocks(a, b, key, dir) {
    const factor = dir === "ascending" ? 1 : -1;
    if (key === "id") {
      return factor * collator.compare(a.id, b.id);
    }
    const va = getSortValue(a, key);
    const vb = getSortValue(b, key);
    if (va === vb) return collator.compare(a.id, b.id);
    return factor * (va - vb);
  }

  function applyFiltersAndRender() {
    const all = getAllStocks();

    // Update market-scoped breadth KPIs and tab counts
    const marketPool = all.filter((s) => matchesMarket(s, state.market));
    renderBreadth(marketPool);
    for (const cntEl of els.presetTabs.querySelectorAll("[data-cnt]")) {
      const p = cntEl.dataset.cnt;
      cntEl.textContent = String(marketPool.filter((s) => matchesPreset(s, p)).length);
    }

    const q = els.fltSearch.value.trim().toLowerCase();
    const sector = els.fltSector.value;
    const rsiMin = els.fltRsiMin.value !== "" ? parseFloat(els.fltRsiMin.value) : null;
    const rsiMax = els.fltRsiMax.value !== "" ? parseFloat(els.fltRsiMax.value) : null;
    const minScore = parseFloat(els.fltScore.value) || 0;
    const minRs = parseFloat(els.fltRs.value) || 0;
    const minVol = parseFloat(els.fltVol.value) || 0;
    const maFlt = els.fltMa.value;
    const macdFlt = els.fltMacd.value;
    const wkFlt = els.fltWeekly.value;
    const bbFlt = els.fltBb.value;
    const h52Flt = els.flt52h.value;

    const filtered = marketPool.filter((s) => {
      if (!matchesPreset(s, state.preset)) return false;
      if (sector !== "ALL" && s.sector !== sector) return false;
      if (q) {
        const hay = `${s.id} ${s.name} ${s.sector} ${s.market}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      if (rsiMin != null && (s.rsi14 == null || s.rsi14 < rsiMin)) return false;
      if (rsiMax != null && (s.rsi14 == null || s.rsi14 > rsiMax)) return false;
      if (minScore > 0 && s.techScore < minScore) return false;
      if (minRs > 0 && s.rsRating < minRs) return false;
      if (minVol > 0 && (s.volRatio == null || s.volRatio < minVol)) return false;
      if (maFlt === "bull_stack" && s.maTrend !== "bull_stack") return false;
      if (maFlt === "bear_stack" && s.maTrend !== "bear_stack") return false;
      if (maFlt === "above_200" && !(s.distSma200Pct != null && s.distSma200Pct > 0)) return false;
      if (maFlt === "above_50" && !(s.distSma50Pct != null && s.distSma50Pct > 0)) return false;
      if (maFlt === "golden_cross" && s.maCross !== "ma50_200_golden" && s.maCross !== "ma20_50_golden") return false;
      if (macdFlt !== "ALL" && s.macd.state !== macdFlt) return false;
      if (wkFlt === "up_any" && s.weeklyTrend !== "up" && s.weeklyTrend !== "cross_up") return false;
      if (wkFlt === "cross_up" && s.weeklyTrend !== "cross_up") return false;
      if (wkFlt === "down" && s.weeklyTrend !== "down") return false;
      if (bbFlt === "squeeze" && !s.bbSqueeze) return false;
      if (bbFlt === "upper" && !(s.bbPctB != null && s.bbPctB >= 1.0)) return false;
      if (bbFlt === "lower" && !(s.bbPctB != null && s.bbPctB <= 0.1)) return false;
      if (h52Flt === "near5" && !(s.pctFrom52wHigh != null && s.pctFrom52wHigh >= -5)) return false;
      if (h52Flt === "near15" && !(s.pctFrom52wHigh != null && s.pctFrom52wHigh >= -15)) return false;
      if (h52Flt === "near25" && !(s.pctFrom52wHigh != null && s.pctFrom52wHigh >= -25)) return false;
      if (h52Flt === "deep25" && !(s.pctFrom52wHigh != null && s.pctFrom52wHigh <= -25)) return false;
      return true;
    });

    filtered.sort((a, b) => compareStocks(a, b, state.sortKey, state.sortDir));
    state.currentFiltered = filtered;

    els.matchSummary.textContent = `目前篩選命中 ${filtered.length} / ${marketPool.length} 隻標的（全庫 ${all.length} 隻）`;
    els.emptyState.hidden = filtered.length > 0;

    renderTableRows(filtered);
    renderMobileCards(filtered);
  }

  function renderBreadth(pool) {
    const total = pool.length;
    const bull = pool.filter((s) => s.maTrend === "bull_stack").length;
    const abv200 = pool.filter((s) => s.distSma200Pct != null && s.distSma200Pct > 0).length;
    const s2 = pool.filter((s) => s.minerviniScore >= 6 && s.rsRating >= 70).length;
    const oversold = pool.filter((s) => s.rsi14 != null && s.rsi14 <= 35).length;
    const overbought = pool.filter((s) => s.rsi14 != null && s.rsi14 >= 70).length;
    const macdG = pool.filter((s) => s.macd.state === "golden_cross").length;
    const brk = pool.filter((s) => s.volBreakout).length;
    const pct = (n) => (total ? `${((n / total) * 100).toFixed(1)}%` : "0.0%");

    els.breadthKpis.innerHTML = `
      <div class="kpi-box">
        <div class="kpi-title">當前市場範圍</div>
        <div class="kpi-num">${total} <span style="font-size:13px;font-weight:600;color:var(--text-muted);">隻</span></div>
        <div class="kpi-foot">${state.market === "ALL" ? "港／美／A／韓／澳／台 6 市場" : esc(state.market)}</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">均線多頭排列</div>
        <div class="kpi-num" style="color:var(--up);">${bull} <span style="font-size:13px;">(${pct(bull)})</span></div>
        <div class="kpi-foot">現價 &gt; MA20 &gt; MA50 &gt; MA200</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">站上年線 MA200</div>
        <div class="kpi-num">${abv200} <span style="font-size:13px;color:var(--text-sec);">(${pct(abv200)})</span></div>
        <div class="kpi-foot">長線趨勢位於牛熊分界上方</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">Minervini Stage 2</div>
        <div class="kpi-num" style="color:var(--teal);">${s2} <span style="font-size:13px;">(${pct(s2)})</span></div>
        <div class="kpi-foot">模板 ≥ 6/7 且 RS ≥ 70</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">RSI 超賣 / 超買</div>
        <div class="kpi-num"><span class="up">${oversold}</span> <span style="color:var(--text-muted);font-size:14px;">/</span> <span class="down">${overbought}</span></div>
        <div class="kpi-foot">RSI ≤ 35 超賣 · ≥ 70 超買</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">MACD 金叉 / 放量突破</div>
        <div class="kpi-num"><span style="color:var(--primary);">${macdG}</span> <span style="color:var(--text-muted);font-size:14px;">/</span> <span style="color:var(--amber);">${brk}</span></div>
        <div class="kpi-foot">3 日內金叉 · 量比 ≥ 1.5x</div>
      </div>
    `;
  }

  function rsiColor(v) {
    if (v == null) return "#94a3b8";
    if (v >= 70) return "#b91c1c";
    if (v <= 35) return "#15803d";
    return "#0f4c81";
  }

  function renderTableRows(list) {
    els.tbody.innerHTML = list
      .map((s) => {
        const eff = getEffectivePrice(s);
        const sm = signalMeta(s.signal);
        const chgCls = (eff.chg1d ?? 0) > 0 ? "up" : (eff.chg1d ?? 0) < 0 ? "down" : "flat";
        const chg20Cls = (s.chg20d ?? 0) > 0 ? "up" : (s.chg20d ?? 0) < 0 ? "down" : "flat";
        const histVal = s.macd ? s.macd.hist : null;
        const histCls = (histVal ?? 0) > 0 ? "up" : (histVal ?? 0) < 0 ? "down" : "flat";
        const jVal = s.kdj ? s.kdj.j : null;
        const jCls = jVal != null && jVal <= 15 ? "up" : jVal != null && jVal >= 95 ? "down" : "flat";
        const d50Cls = (s.distSma50Pct ?? 0) > 0 ? "up" : (s.distSma50Pct ?? 0) < 0 ? "down" : "flat";
        const d200Cls = (s.distSma200Pct ?? 0) > 0 ? "up" : (s.distSma200Pct ?? 0) < 0 ? "down" : "flat";
        const vrCls = s.volRatio != null && s.volRatio >= 1.5 ? "up" : "flat";
        const rsiW = s.rsi14 != null ? Math.max(0, Math.min(100, s.rsi14)) : 0;

        return `<tr data-id="${esc(s.id)}">
          <th scope="row" data-value="${esc(s.id)}">
            <div class="row-head-top">
              <span class="mkt-tag ${esc(s.market)}">${esc(s.market)}</span>
              <span class="row-code">${esc(s.id)}</span>
              <span class="row-name" title="${esc(s.name)}">${esc(s.name)}</span>
            </div>
            <div class="signal-tags">${buildSignalTags(s)}</div>
          </th>
          <td data-value="${s.techScore}"><span class="score-badge ${sm.cls}" title="${sm.label}">${s.techScore}</span></td>
          <td data-value="${s.minerviniScore}">${s.minerviniScore}/7</td>
          <td data-value="${s.rsRating}"><strong>${s.rsRating}</strong></td>
          <td data-value="${eff.price ?? ""}"><strong>${fmtPrice(eff.price, s.currency)}</strong>${eff.isLive ? '<span style="display:block;font-size:10px;color:var(--up);">即時</span>' : ""}</td>
          <td data-value="${eff.chg1d ?? ""}" class="${chgCls}">${fmtSigned(eff.chg1d)}</td>
          <td data-value="${s.chg20d ?? ""}" class="${chg20Cls}">${fmtSigned(s.chg20d)}</td>
          <td data-value="${s.rsi14 ?? ""}">
            <div class="rsi-bar-cell">
              <span>${fmtNum(s.rsi14, 1)}</span>
              <span class="rsi-track"><span class="rsi-fill" style="width:${rsiW}%;background:${rsiColor(s.rsi14)};"></span></span>
            </div>
          </td>
          <td data-value="${histVal ?? ""}" class="${histCls}">${fmtNum(histVal, 2)}</td>
          <td data-value="${jVal ?? ""}" class="${jCls}">${fmtNum(jVal, 1)}</td>
          <td data-value="${s.distSma50Pct ?? ""}" class="${d50Cls}">${fmtSigned(s.distSma50Pct, 1)}</td>
          <td data-value="${s.distSma200Pct ?? ""}" class="${d200Cls}">${fmtSigned(s.distSma200Pct, 1)}</td>
          <td data-value="${s.volRatio ?? ""}" class="${vrCls}">${fmtNum(s.volRatio, 2, "x")}</td>
          <td data-value="${s.pctFrom52wHigh ?? ""}">${fmtSigned(s.pctFrom52wHigh, 1)}</td>
          <td style="text-align:center;">
            <div class="row-actions">
              <button type="button" class="btn-row" data-chart-id="${esc(s.id)}">K線圖</button>
              ${s.modelLink ? `<a class="btn-row model" href="${esc(s.modelLink)}">模型</a>` : ""}
            </div>
          </td>
        </tr>`;
      })
      .join("");
  }

  function renderMobileCards(list) {
    els.mobileCards.innerHTML = list
      .map((s) => {
        const eff = getEffectivePrice(s);
        const sm = signalMeta(s.signal);
        const chgCls = (eff.chg1d ?? 0) > 0 ? "up" : (eff.chg1d ?? 0) < 0 ? "down" : "flat";
        return `<div class="m-card">
          <div class="m-card-top">
            <div style="min-width:0;">
              <div class="row-head-top">
                <span class="mkt-tag ${esc(s.market)}">${esc(s.market)}</span>
                <strong>${esc(s.id)}</strong>
                <span class="row-name">${esc(s.name)}</span>
              </div>
              <div class="signal-tags">${buildSignalTags(s)}</div>
            </div>
            <div style="text-align:right;flex:none;">
              <div><strong>${fmtPrice(eff.price, s.currency)}</strong></div>
              <div class="${chgCls}" style="font-size:12px;">${fmtSigned(eff.chg1d)}</div>
            </div>
          </div>
          <div class="m-card-grid">
            <div>評分：<span class="score-badge ${sm.cls}">${s.techScore}</span></div>
            <div>RS / Stage2：<strong>${s.rsRating}</strong> / <strong>${s.minerviniScore}/7</strong></div>
            <div>RSI(14)：<strong>${fmtNum(s.rsi14, 1)}</strong></div>
            <div>MACD 柱：<strong>${fmtNum(s.macd.hist, 2)}</strong></div>
            <div>距 MA50：<strong>${fmtSigned(s.distSma50Pct, 1)}</strong></div>
            <div>距 MA200：<strong>${fmtSigned(s.distSma200Pct, 1)}</strong></div>
            <div>量比：<strong>${fmtNum(s.volRatio, 2, "x")}</strong></div>
            <div>距52W高：<strong>${fmtSigned(s.pctFrom52wHigh, 1)}</strong></div>
          </div>
          <div class="m-card-actions">
            <button type="button" class="btn-row" data-chart-id="${esc(s.id)}">查看 K 線圖與診斷</button>
            ${s.modelLink ? `<a class="btn-row model" href="${esc(s.modelLink)}">估值模型 →</a>` : ""}
          </div>
        </div>`;
      })
      .join("");
  }

  /* ===== Sortable Table (Invoker Commands + moveBefore) ===== */
  function reorderRows(container, orderedRows) {
    const useMoveBefore = typeof container.moveBefore === "function";
    for (const row of orderedRows) {
      if (useMoveBefore) container.moveBefore(row, null);
      else container.appendChild(row);
    }
  }

  function sortByButton(button) {
    const th = button.closest("th");
    if (!th) return;
    const key = th.dataset.key;
    const type = th.dataset.type || "string";
    const direction = th.getAttribute("aria-sort") === "ascending" ? "descending" : "ascending";

    for (const header of els.table.tHead.rows[0].cells) {
      header.removeAttribute("aria-sort");
    }
    th.setAttribute("aria-sort", direction);
    state.sortKey = key;
    state.sortDir = direction;

    const factor = direction === "ascending" ? 1 : -1;
    const colIdx = th.cellIndex;
    const rows = Array.from(els.tbody.rows);
    rows.sort((a, b) => {
      const cellA = a.cells[colIdx];
      const cellB = b.cells[colIdx];
      const rawA = cellA.dataset.value ?? cellA.textContent.trim();
      const rawB = cellB.dataset.value ?? cellB.textContent.trim();
      if (type === "number") {
        const na = rawA === "" ? -Infinity : parseFloat(rawA);
        const nb = rawB === "" ? -Infinity : parseFloat(rawB);
        return factor * (na - nb);
      }
      return factor * collator.compare(rawA, rawB);
    });

    reorderRows(els.tbody, rows);

    // Keep mobile cards in sync
    state.currentFiltered.sort((a, b) => compareStocks(a, b, key, direction));
    renderMobileCards(state.currentFiltered);

    els.sortStatus.textContent = `已依「${button.textContent.trim()}」${direction === "ascending" ? "遞增" : "遞減"}排序，共 ${rows.length} 筆。`;
  }

  els.table.addEventListener("command", (event) => {
    if (event.command === "--sort" && event.source) {
      sortByButton(event.source);
    }
  });

  // Only attach click fallback when native Invoker Commands are absent (avoids double-sorting)
  if (!("commandForElement" in HTMLButtonElement.prototype)) {
    for (const button of els.table.tHead.querySelectorAll('button[command="--sort"]')) {
      button.addEventListener("click", () => sortByButton(button));
    }
  }

  /* ===== Strategy Preset Tabs (Single-row + Arrow Key Support) ===== */
  function selectPresetTab(tabBtn, shouldFocus = false) {
    const tabs = Array.from(els.presetTabs.querySelectorAll('[role="tab"]'));
    for (const t of tabs) {
      const active = t === tabBtn;
      t.setAttribute("aria-selected", active ? "true" : "false");
      t.tabIndex = active ? 0 : -1;
    }
    if (shouldFocus) tabBtn.focus();
    tabBtn.scrollIntoView({ block: "nearest", inline: "nearest" });
    state.preset = tabBtn.dataset.preset;
    applyFiltersAndRender();
  }

  els.presetTabs.addEventListener("click", (e) => {
    const btn = e.target.closest('[role="tab"]');
    if (btn) selectPresetTab(btn, false);
  });

  els.presetTabs.addEventListener("keydown", (e) => {
    const tabs = Array.from(els.presetTabs.querySelectorAll('[role="tab"]'));
    const cur = tabs.indexOf(document.activeElement);
    if (cur < 0) return;
    let next = -1;
    if (e.key === "ArrowRight") next = (cur + 1) % tabs.length;
    else if (e.key === "ArrowLeft") next = (cur - 1 + tabs.length) % tabs.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = tabs.length - 1;
    if (next >= 0) {
      e.preventDefault();
      selectPresetTab(tabs[next], true);
    }
  });

  /* ===== Market Pills & Filter Inputs ===== */
  els.marketPills.addEventListener("click", (e) => {
    const btn = e.target.closest(".mkt-pill");
    if (!btn) return;
    for (const b of els.marketPills.querySelectorAll(".mkt-pill")) b.classList.remove("active");
    btn.classList.add("active");
    state.market = btn.dataset.mkt;
    applyFiltersAndRender();
  });

  const filterInputs = [
    els.fltSector,
    els.fltSearch,
    els.fltRsiMin,
    els.fltRsiMax,
    els.fltScore,
    els.fltRs,
    els.fltVol,
    els.fltMa,
    els.fltMacd,
    els.fltWeekly,
    els.fltBb,
    els.flt52h,
  ];
  for (const el of filterInputs) {
    el.addEventListener("input", applyFiltersAndRender);
    el.addEventListener("change", applyFiltersAndRender);
  }

  els.btnReset.addEventListener("click", () => {
    els.fltSector.value = "ALL";
    els.fltSearch.value = "";
    els.fltRsiMin.value = "";
    els.fltRsiMax.value = "";
    els.fltScore.value = "0";
    els.fltRs.value = "0";
    els.fltVol.value = "0";
    els.fltMa.value = "ALL";
    els.fltMacd.value = "ALL";
    els.fltWeekly.value = "ALL";
    els.fltBb.value = "ALL";
    els.flt52h.value = "ALL";
    state.market = "ALL";
    for (const b of els.marketPills.querySelectorAll(".mkt-pill")) {
      b.classList.toggle("active", b.dataset.mkt === "ALL");
    }
    const allTab = els.presetTabs.querySelector('[data-preset="all"]');
    if (allTab) selectPresetTab(allTab, false);
    else applyFiltersAndRender();
  });

  /* ===== Live Quotes Overlay via assets/live-quotes.js ===== */
  async function refreshLiveQuotes() {
    if (!window.LiveMarket) return;
    els.btnRefreshLive.disabled = true;
    try {
      const syms = getAllStocks()
        .map((s) => s.qt)
        .filter(Boolean);
      const api = await window.LiveMarket.refresh(syms, "../data/market-snapshot.json");
      let updatedCount = 0;
      for (const s of getAllStocks()) {
        if (s.qt && api.equities[s.qt]) {
          const q = api.equities[s.qt];
          if (q.price > 0) {
            state.liveOverrides[s.id] = { price: q.price, changePct: q.changePct };
            updatedCount += 1;
          }
        }
      }
      state.liveOk = api.state.liveOk && updatedCount > 0;
      state.liveTimeHkt = api.state.updatedAtHkt || "";
      updateStatusBanner();
      applyFiltersAndRender();
    } catch (_) {
      updateStatusBanner();
    } finally {
      els.btnRefreshLive.disabled = false;
    }
  }

  function updateStatusBanner() {
    els.statusDot.className = `dot ${state.liveOk ? "ok" : ""}`;
    if (state.liveOk) {
      els.statusText.textContent = `即時報價已連線（${state.liveTimeHkt}）· 技術指標快照：${state.updatedAtHkt || "—"}`;
    } else {
      els.statusText.textContent = `技術指標快照模式（${state.updatedAtHkt || "載入中…"}）· 港/美/A 股支援瀏覽器直連即時 K 線`;
    }
  }

  /* ===== Custom Live Ticker Scanner (localStorage + Tencent CORS) ===== */
  function saveCustomTickers() {
    try {
      const ids = state.customStocks.map((s) => s.id);
      localStorage.setItem(CUSTOM_STORAGE_KEY, JSON.stringify(ids));
    } catch (_) {}
  }

  async function scanTickers(tokens) {
    const clean = tokens.map((t) => t.trim()).filter(Boolean);
    if (!clean.length) return;
    els.btnScanCustom.disabled = true;
    els.customStatus.className = "custom-scan-status";
    els.customStatus.textContent = `正在直連騰訊 K 線掃描 ${clean.join(", ")} …`;

    const okList = [];
    const errList = [];
    for (const raw of clean) {
      try {
        const res = await window.TechIndicators.fetchLiveKlines(raw, 260);
        const item = res.analyzed;
        const existingBase = state.baseStocks.find((b) => b.id === item.id);
        item.isCustom = true;
        if (existingBase) {
          item.name = existingBase.name;
          item.sector = existingBase.sector;
          item.modelLink = existingBase.modelLink;
          item.rsRating = existingBase.rsRating;
        }
        state.liveKlineCache.set(item.id, item);
        const idx = state.customStocks.findIndex((c) => c.id === item.id);
        if (idx >= 0) state.customStocks[idx] = item;
        else state.customStocks.push(item);
        okList.push(item.id);
      } catch (err) {
        errList.push(`${raw}(${err.message || "失敗"})`);
      }
    }

    saveCustomTickers();
    populateSectors();
    els.btnScanCustom.disabled = false;
    if (okList.length) {
      els.customStatus.className = "custom-scan-status ok";
      els.customStatus.textContent = `已即時掃描加入：${okList.join(", ")}${errList.length ? `（失敗：${errList.join(", ")}）` : ""}`;
      els.customInput.value = "";
      applyFiltersAndRender();
      refreshLiveQuotes();
    } else {
      els.customStatus.className = "custom-scan-status err";
      els.customStatus.textContent = `掃描失敗：${errList.join("；")}`;
    }
  }

  async function restoreCustomTickers() {
    try {
      const saved = JSON.parse(localStorage.getItem(CUSTOM_STORAGE_KEY) || "[]");
      if (Array.isArray(saved) && saved.length) {
        await scanTickers(saved.slice(0, 12));
      }
    } catch (_) {}
  }

  els.btnScanCustom.addEventListener("click", () => {
    const tokens = els.customInput.value.split(/[\s,，;；]+/);
    scanTickers(tokens);
  });

  els.customInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      const tokens = els.customInput.value.split(/[\s,，;；]+/);
      scanTickers(tokens);
    }
  });

  els.btnClearCustom.addEventListener("click", () => {
    state.customStocks = [];
    saveCustomTickers();
    els.customStatus.className = "custom-scan-status";
    els.customStatus.textContent = "已清除自訂掃描清單。";
    if (state.market === "CUSTOM") {
      state.market = "ALL";
      for (const b of els.marketPills.querySelectorAll(".mkt-pill")) {
        b.classList.toggle("active", b.dataset.mkt === "ALL");
      }
    }
    populateSectors();
    applyFiltersAndRender();
  });

  /* ===== CSV Export ===== */
  function csvCell(val) {
    const str = String(val ?? "");
    if (/[",\n\r]/.test(str)) return `"${str.replace(/"/g, '""')}"`;
    return str;
  }

  els.btnExportCsv.addEventListener("click", () => {
    const headers = [
      "ID", "名稱", "市場", "板塊", "訊號", "綜合評分", "Stage2(7項)", "RS強度",
      "現價", "幣種", "1日%", "5日%", "20日%", "60日%", "RSI14",
      "MACD_DIF", "MACD_DEA", "MACD_柱", "MACD狀態",
      "K", "D", "J", "MA趨勢", "距MA20%", "距MA50%", "距MA200%",
      "量比", "距52W高%", "ATR%", "2xATR止損", "週線趨勢", "資料日",
    ];
    const rows = state.currentFiltered.map((s) => {
      const eff = getEffectivePrice(s);
      return [
        s.id, s.name, s.market, s.sector, signalMeta(s.signal).label, s.techScore,
        s.minerviniScore, s.rsRating, eff.price, s.currency, eff.chg1d,
        s.chg5d, s.chg20d, s.chg60d, s.rsi14,
        s.macd.dif, s.macd.dea, s.macd.hist, s.macd.state,
        s.kdj.k, s.kdj.d, s.kdj.j, s.maTrend, s.distSma20Pct, s.distSma50Pct, s.distSma200Pct,
        s.volRatio, s.pctFrom52wHigh, s.atrPct, s.stopLoss2Atr, s.weeklyTrend, s.asOfDate,
      ].map(csvCell).join(",");
    });
    const bom = "\uFEFF";
    const blob = new Blob([bom + [headers.join(","), ...rows].join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `tech-screener-${state.preset}-${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });

  /* ===== Native <dialog> Chart Modal + Safari closedby Fallback ===== */
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const outside = (e, dlg) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    els.dialog.addEventListener("pointerdown", (e) => {
      pressedOutside = outside(e, els.dialog);
    });
    els.dialog.addEventListener("pointerup", (e) => {
      if (pressedOutside && outside(e, els.dialog)) els.dialog.close();
    });
  }

  els.dialog.addEventListener("close", () => {
    els.dialog.returnValue = "";
  });

  function getActiveChartStock(id) {
    if (state.liveKlineCache.has(id)) return state.liveKlineCache.get(id);
    return getAllStocks().find((s) => s.id === id) || null;
  }

  function prepareChartSeries() {
    const st = state.chart.stock;
    if (!st || !Array.isArray(st.ohlcv)) return;
    const bars = state.chart.tf === "week" ? window.TechIndicators.resampleWeekly(st.ohlcv) : st.ohlcv;
    state.chart.bars = bars;
    state.chart.series = window.TechIndicators.computeSeries(bars);
    state.chart.hoverIdx = -1;
    updateHud(bars.length - 1);
  }

  function renderDiagnostics(s) {
    const checkLabels = [
      "現價同時高於 MA150 與 MA200",
      "MA150 高於 MA200",
      "MA200 較 20 個交易日前上升",
      "MA50 同時高於 MA150 與 MA200",
      "現價高於 MA50",
      "高於 52 週低點 ≥ 30%",
      "距 52 週高點 ≤ 25%",
    ];
    const checksHtml = (s.minerviniChecks || [])
      .map(
        (ok, i) => `<li><span>${i + 1}. ${checkLabels[i]}</span><span class="${ok ? "ck-pass" : "ck-fail"}">${ok ? "通過" : "未達"}</span></li>`
      )
      .join("");

    const bd = s.scoreBreakdown || { trend: 0, momentum: 0, strength: 0, structure: 0 };
    const meter = (label, val, max, color) => `
      <div>
        <div class="meter-head"><span>${label}</span><span>${val} / ${max}</span></div>
        <div class="meter-track"><div class="meter-fill" style="width:${Math.min(100, (val / max) * 100)}%;background:${color};"></div></div>
      </div>`;

    const eff = getEffectivePrice(s);
    els.diagGrid.innerHTML = `
      <div class="diag-box">
        <h3>Minervini Stage 2 趨勢模板（${s.minerviniScore}/7）</h3>
        <ul class="check-list">${checksHtml}</ul>
      </div>
      <div class="diag-box">
        <h3>綜合技術評分拆解（${s.techScore} / 100）</h3>
        <div class="meter-row">
          ${meter("趨勢結構（均線 / 週線）", bd.trend, 30, "#0f4c81")}
          ${meter("動能訊號（MACD / RSI / KDJ）", bd.momentum, 25, "#0d9488")}
          ${meter("相對強度（RS / 52W 位置）", bd.strength, 25, "#d97706")}
          ${meter("形態量能（Stage 2 / 突破 / 縮口）", bd.structure, 20, "#7c3aed")}
        </div>
      </div>
      <div class="diag-box">
        <h3>關鍵支撐壓力與風控參考（ATR）</h3>
        <div class="level-kv">
          <div class="level-item"><span>現價</span><span>${fmtPrice(eff.price, s.currency)}</span></div>
          <div class="level-item"><span>2×ATR 止損參考</span><span class="down">${fmtPrice(s.stopLoss2Atr, s.currency)}</span></div>
          <div class="level-item"><span>52W 高點</span><span>${fmtPrice(s.high52w, s.currency)}</span></div>
          <div class="level-item"><span>52W 低點</span><span>${fmtPrice(s.low52w, s.currency)}</span></div>
          <div class="level-item"><span>MA20 / MA50</span><span>${fmtNum(s.sma20, 2)} / ${fmtNum(s.sma50, 2)}</span></div>
          <div class="level-item"><span>MA200 年線</span><span>${fmtPrice(s.sma200, s.currency)}</span></div>
          <div class="level-item"><span>布林上 / 下軌</span><span>${fmtNum(s.bbUpper, 2)} / ${fmtNum(s.bbLower, 2)}</span></div>
          <div class="level-item"><span>ATR(14) 波動率</span><span>${fmtNum(s.atrPct, 2, "%")}</span></div>
          <div class="level-item"><span>週線 EMA10</span><span>${fmtPrice(s.weeklyEma10, s.currency)}</span></div>
          <div class="level-item"><span>週線 RSI(14)</span><span>${fmtNum(s.weeklyRsi14, 1)}</span></div>
        </div>
      </div>
    `;
  }

  function updateHud(idx) {
    const { bars, series, stock, sub } = state.chart;
    if (!bars.length || !series || idx < 0 || idx >= bars.length) return;
    const b = bars[idx];
    const prevC = idx > 0 ? bars[idx - 1][4] : b[1];
    const pct = prevC > 0 ? ((b[4] - prevC) / prevC) * 100 : 0;
    const cls = pct > 0 ? "up" : pct < 0 ? "down" : "flat";
    let subText = "";
    if (sub === "macd") {
      subText = `<span>DIF <strong>${fmtNum(series.macd.dif[idx], 2)}</strong></span><span>DEA <strong>${fmtNum(series.macd.dea[idx], 2)}</strong></span><span>柱 <strong>${fmtNum(series.macd.hist[idx], 2)}</strong></span>`;
    } else if (sub === "rsi") {
      subText = `<span>RSI(14) <strong>${fmtNum(series.rsi14[idx], 1)}</strong></span>`;
    } else {
      subText = `<span>K <strong>${fmtNum(series.kdj.k[idx], 1)}</strong></span><span>D <strong>${fmtNum(series.kdj.d[idx], 1)}</strong></span><span>J <strong>${fmtNum(series.kdj.j[idx], 1)}</strong></span>`;
    }
    const ma200Val = series.sma200[idx] ?? (state.chart.tf === "day" && stock ? stock.sma200 : null);
    els.chartHud.innerHTML = `
      <span><strong>${b[0]}</strong></span>
      <span>開 <strong>${fmtNum(b[1], 2)}</strong></span>
      <span>高 <strong>${fmtNum(b[2], 2)}</strong></span>
      <span>低 <strong>${fmtNum(b[3], 2)}</strong></span>
      <span>收 <strong>${fmtNum(b[4], 2)}</strong> (<span class="${cls}">${fmtSigned(pct)}</span>)</span>
      <span>量 <strong>${fmtVol(b[5])}</strong></span>
      <span style="color:#2563eb;">MA20 ${fmtNum(series.sma20[idx], 2)}</span>
      <span style="color:#d97706;">MA50 ${fmtNum(series.sma50[idx], 2)}</span>
      <span style="color:#7c3aed;">MA200 ${fmtNum(ma200Val, 2)}</span>
      ${subText}
    `;
  }

  function drawLineSeries(ctx, vals, start, end, toX, toY, color, width = 1.4, dash = []) {
    ctx.save();
    ctx.beginPath();
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.setLineDash(dash);
    let started = false;
    for (let i = start; i <= end; i += 1) {
      const v = vals[i];
      if (v == null || !Number.isFinite(v)) {
        started = false;
        continue;
      }
      const x = toX(i);
      const y = toY(v);
      if (!started) {
        ctx.moveTo(x, y);
        started = true;
      } else {
        ctx.lineTo(x, y);
      }
    }
    ctx.stroke();
    ctx.restore();
  }

  function drawChart() {
    const canvas = els.canvas;
    const { bars, series, stock, sub, hoverIdx } = state.chart;
    if (!bars.length || !series) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const rect = canvas.getBoundingClientRect();
    const cssW = Math.max(300, Math.round(rect.width));
    const cssH = Math.max(280, Math.round(rect.height));
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    ctx.clearRect(0, 0, cssW, cssH);
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, cssW, cssH);

    const padL = 10;
    const padR = 58;
    const padT = 14;
    const padB = 22;
    const plotW = cssW - padL - padR;

    const mainTop = padT;
    const mainH = Math.round((cssH - padT - padB) * 0.56);
    const volTop = mainTop + mainH + 12;
    const volH = Math.round((cssH - padT - padB) * 0.14);
    const subTop = volTop + volH + 16;
    const subH = cssH - padB - subTop;

    const visibleCount = state.chart.tf === "week" ? Math.min(bars.length, 60) : Math.min(bars.length, 130);
    const start = bars.length - visibleCount;
    const end = bars.length - 1;
    const count = end - start + 1;
    const stepX = plotW / Math.max(count, 1);
    const candleW = Math.max(2, Math.min(11, stepX * 0.66));
    const toX = (i) => padL + (i - start + 0.5) * stepX;

    state.chart.layout = { padL, plotW, start, end, stepX, cssW, cssH, mainTop, mainH, volTop, volH, subTop, subH };

    const showMa20 = els.ovMa20.checked;
    const showMa50 = els.ovMa50.checked;
    const showMa200 = els.ovMa200.checked;
    const showBoll = els.ovBoll.checked;

    // Price range
    let minP = Infinity;
    let maxP = -Infinity;
    let maxV = 1;
    for (let i = start; i <= end; i += 1) {
      minP = Math.min(minP, bars[i][3]);
      maxP = Math.max(maxP, bars[i][2]);
      maxV = Math.max(maxV, bars[i][5] || 0);
      if (showMa20 && series.sma20[i] != null) { minP = Math.min(minP, series.sma20[i]); maxP = Math.max(maxP, series.sma20[i]); }
      if (showMa50 && series.sma50[i] != null) { minP = Math.min(minP, series.sma50[i]); maxP = Math.max(maxP, series.sma50[i]); }
      if (showMa200 && series.sma200[i] != null) { minP = Math.min(minP, series.sma200[i]); maxP = Math.max(maxP, series.sma200[i]); }
      if (showBoll && series.bbLower[i] != null && series.bbUpper[i] != null) {
        minP = Math.min(minP, series.bbLower[i]);
        maxP = Math.max(maxP, series.bbUpper[i]);
      }
    }
    const pPad = (maxP - minP) * 0.08 || 1;
    minP -= pPad;
    maxP += pPad;
    const toY = (p) => mainTop + mainH - ((p - minP) / (maxP - minP)) * mainH;

    // Horizontal grid & price axis labels
    ctx.strokeStyle = "#e2e8f0";
    ctx.lineWidth = 1;
    ctx.font = "11px -apple-system, BlinkMacSystemFont, sans-serif";
    ctx.fillStyle = "#64748b";
    ctx.textAlign = "left";
    for (let g = 0; g <= 4; g += 1) {
      const y = mainTop + (mainH * g) / 4;
      const val = maxP - ((maxP - minP) * g) / 4;
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(cssW - padR, y);
      ctx.stroke();
      const lbl = stock && stock.currency === "KRW" ? Math.round(val).toLocaleString() : val.toFixed(val < 5 ? 2 : 1);
      ctx.fillText(lbl, cssW - padR + 5, y + 4);
    }

    // Optional Bollinger Shaded Band
    if (showBoll) {
      ctx.save();
      ctx.beginPath();
      let started = false;
      for (let i = start; i <= end; i += 1) {
        if (series.bbUpper[i] == null) continue;
        const x = toX(i);
        const y = toY(series.bbUpper[i]);
        if (!started) { ctx.moveTo(x, y); started = true; }
        else ctx.lineTo(x, y);
      }
      for (let i = end; i >= start; i -= 1) {
        if (series.bbLower[i] == null) continue;
        ctx.lineTo(toX(i), toY(series.bbLower[i]));
      }
      ctx.closePath();
      ctx.fillStyle = "rgba(13, 148, 136, 0.08)";
      ctx.fill();
      ctx.restore();
      drawLineSeries(ctx, series.bbUpper, start, end, toX, toY, "#0d9488", 1.0, [4, 3]);
      drawLineSeries(ctx, series.bbLower, start, end, toX, toY, "#0d9488", 1.0, [4, 3]);
      drawLineSeries(ctx, series.bbMid, start, end, toX, toY, "#0f766e", 1.0);
    }

    // Candlesticks + Volume Bars
    for (let i = start; i <= end; i += 1) {
      const [, o, h, l, c, v] = bars[i];
      const x = toX(i);
      const isUp = c >= o;
      const color = isUp ? "#15803d" : "#b91c1c";

      // Wick
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x, toY(h));
      ctx.lineTo(x, toY(l));
      ctx.stroke();

      // Body
      const yo = toY(o);
      const yc = toY(c);
      const bodyTop = Math.min(yo, yc);
      const bodyH = Math.max(1.5, Math.abs(yc - yo));
      ctx.fillStyle = color;
      ctx.fillRect(x - candleW / 2, bodyTop, candleW, bodyH);

      // Volume
      const vh = ((v || 0) / maxV) * volH;
      ctx.fillStyle = isUp ? "rgba(21, 128, 61, 0.45)" : "rgba(185, 28, 28, 0.45)";
      ctx.fillRect(x - candleW / 2, volTop + volH - vh, candleW, vh);
    }

    // MA Overlays
    if (showMa20) drawLineSeries(ctx, series.sma20, start, end, toX, toY, "#2563eb", 1.4);
    if (showMa50) drawLineSeries(ctx, series.sma50, start, end, toX, toY, "#d97706", 1.4);
    if (showMa200) {
      let hasMa200 = false;
      for (let i = start; i <= end; i += 1) {
        if (series.sma200[i] != null) { hasMa200 = true; break; }
      }
      if (hasMa200) {
        drawLineSeries(ctx, series.sma200, start, end, toX, toY, "#7c3aed", 1.6);
      } else if (state.chart.tf === "day" && stock && stock.sma200 != null && stock.sma200 >= minP && stock.sma200 <= maxP) {
        const y200 = toY(stock.sma200);
        ctx.save();
        ctx.setLineDash([5, 4]);
        ctx.strokeStyle = "#7c3aed";
        ctx.lineWidth = 1.3;
        ctx.beginPath();
        ctx.moveTo(padL, y200);
        ctx.lineTo(cssW - padR, y200);
        ctx.stroke();
        ctx.fillStyle = "#7c3aed";
        ctx.fillText("MA200", padL + 4, y200 - 4);
        ctx.restore();
      }
    }

    // Vol label
    ctx.fillStyle = "#64748b";
    ctx.fillText("VOL", cssW - padR + 5, volTop + 10);

    // Sub-chart separator
    ctx.strokeStyle = "#cbd5e1";
    ctx.beginPath();
    ctx.moveTo(padL, subTop - 6);
    ctx.lineTo(cssW - padR, subTop - 6);
    ctx.stroke();

    // Subplot: MACD / RSI / KDJ
    if (sub === "macd") {
      let maxAbs = 0.01;
      for (let i = start; i <= end; i += 1) {
        const a = series.macd.dif[i];
        const b = series.macd.dea[i];
        const c = series.macd.hist[i];
        if (a != null) maxAbs = Math.max(maxAbs, Math.abs(a));
        if (b != null) maxAbs = Math.max(maxAbs, Math.abs(b));
        if (c != null) maxAbs = Math.max(maxAbs, Math.abs(c));
      }
      const toSubY = (v) => subTop + subH / 2 - (v / (maxAbs * 1.15)) * (subH / 2);
      const y0 = toSubY(0);
      ctx.strokeStyle = "#cbd5e1";
      ctx.beginPath();
      ctx.moveTo(padL, y0);
      ctx.lineTo(cssW - padR, y0);
      ctx.stroke();
      for (let i = start; i <= end; i += 1) {
        const hv = series.macd.hist[i];
        if (hv == null) continue;
        const x = toX(i);
        const yh = toSubY(hv);
        ctx.fillStyle = hv >= 0 ? "rgba(21, 128, 61, 0.55)" : "rgba(185, 28, 28, 0.55)";
        ctx.fillRect(x - candleW / 2, Math.min(y0, yh), candleW, Math.max(1, Math.abs(yh - y0)));
      }
      drawLineSeries(ctx, series.macd.dif, start, end, toX, toSubY, "#0f4c81", 1.3);
      drawLineSeries(ctx, series.macd.dea, start, end, toX, toSubY, "#d97706", 1.3);
      ctx.fillStyle = "#64748b";
      ctx.fillText("MACD", cssW - padR + 5, subTop + 11);
    } else if (sub === "rsi") {
      const toSubY = (v) => subTop + subH - (Math.max(0, Math.min(100, v)) / 100) * subH;
      for (const lvl of [30, 50, 70]) {
        const y = toSubY(lvl);
        ctx.save();
        ctx.strokeStyle = lvl === 50 ? "#cbd5e1" : "rgba(185,28,28,0.28)";
        if (lvl !== 50) ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.moveTo(padL, y);
        ctx.lineTo(cssW - padR, y);
        ctx.stroke();
        ctx.restore();
        ctx.fillStyle = "#64748b";
        ctx.fillText(String(lvl), cssW - padR + 5, y + 3);
      }
      drawLineSeries(ctx, series.rsi14, start, end, toX, toSubY, "#0f4c81", 1.6);
    } else {
      let loK = 0;
      let hiK = 100;
      for (let i = start; i <= end; i += 1) {
        loK = Math.min(loK, series.kdj.j[i]);
        hiK = Math.max(hiK, series.kdj.j[i]);
      }
      const toSubY = (v) => subTop + subH - ((v - loK) / Math.max(hiK - loK, 1)) * subH;
      for (const lvl of [20, 80]) {
        const y = toSubY(lvl);
        ctx.save();
        ctx.strokeStyle = "#cbd5e1";
        ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.moveTo(padL, y);
        ctx.lineTo(cssW - padR, y);
        ctx.stroke();
        ctx.restore();
        ctx.fillStyle = "#64748b";
        ctx.fillText(String(lvl), cssW - padR + 5, y + 3);
      }
      drawLineSeries(ctx, series.kdj.k, start, end, toX, toSubY, "#0f4c81", 1.3);
      drawLineSeries(ctx, series.kdj.d, start, end, toX, toSubY, "#d97706", 1.3);
      drawLineSeries(ctx, series.kdj.j, start, end, toX, toSubY, "#7c3aed", 1.2);
    }

    // Date ticks
    ctx.fillStyle = "#64748b";
    ctx.textAlign = "center";
    const tickCount = Math.min(5, count);
    for (let t = 0; t < tickCount; t += 1) {
      const idx = start + Math.round((t / Math.max(tickCount - 1, 1)) * (count - 1));
      ctx.fillText(bars[idx][0].slice(2), toX(idx), cssH - 6);
    }

    // Crosshair on hover
    if (hoverIdx >= start && hoverIdx <= end) {
      const x = toX(hoverIdx);
      ctx.save();
      ctx.strokeStyle = "rgba(15, 23, 42, 0.35)";
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(x, mainTop);
      ctx.lineTo(x, subTop + subH);
      ctx.stroke();
      ctx.restore();
    }
  }

  function handleCanvasPointer(clientX) {
    const lay = state.chart.layout;
    if (!lay) return;
    const rect = els.canvas.getBoundingClientRect();
    const relX = clientX - rect.left - lay.padL;
    const idx = lay.start + Math.floor(relX / lay.stepX);
    if (idx >= lay.start && idx <= lay.end && idx !== state.chart.hoverIdx) {
      state.chart.hoverIdx = idx;
      updateHud(idx);
      drawChart();
    }
  }

  els.canvas.addEventListener("pointermove", (e) => handleCanvasPointer(e.clientX));
  els.canvas.addEventListener("pointerleave", () => {
    state.chart.hoverIdx = -1;
    updateHud(state.chart.bars.length - 1);
    drawChart();
  });

  function openChartModal(stockId) {
    const stock = getActiveChartStock(stockId);
    if (!stock) return;
    state.chart.stock = stock;
    const eff = getEffectivePrice(stock);
    const sm = signalMeta(stock.signal);

    els.dlgTitle.textContent = `${stock.id} ${stock.name}`;
    els.dlgSub.innerHTML = `
      <span>${esc(stock.market)} · ${esc(stock.sector)}</span>
      <span>現價 <strong>${fmtPrice(eff.price, stock.currency)}</strong> (${fmtSigned(eff.chg1d)})</span>
      <span>綜合評分 <strong>${stock.techScore}</strong>（${sm.label}）</span>
      <span>${stock.barsCount} 根 K 線（${esc(stock.source)} · ${esc(stock.asOfDate)}）</span>
    `;
    els.dlgTvLink.href = tradingViewUrl(stock);
    if (stock.modelLink) {
      els.dlgModelLink.href = stock.modelLink;
      els.dlgModelLink.hidden = false;
    } else {
      els.dlgModelLink.hidden = true;
    }
    els.btnLoad260.hidden = !(stock.qt && stock.ohlcv.length < 200);
    els.btnLoad260.textContent = "載入 260 日即時 K 線";
    els.btnLoad260.disabled = false;

    renderDiagnostics(stock);
    prepareChartSeries();
    els.dialog.showModal();
    requestAnimationFrame(drawChart);
  }

  els.btnLoad260.addEventListener("click", async () => {
    const s = state.chart.stock;
    if (!s || !s.qt) return;
    els.btnLoad260.disabled = true;
    els.btnLoad260.textContent = "載入中…";
    try {
      const res = await window.TechIndicators.fetchLiveKlines(s, 260);
      const updated = res.analyzed;
      updated.rsRating = s.rsRating;
      updated.modelLink = s.modelLink;
      updated.sector = s.sector;
      updated.name = s.name;
      updated.isCustom = s.isCustom;
      state.liveKlineCache.set(s.id, updated);
      state.chart.stock = updated;
      els.btnLoad260.hidden = true;
      els.dlgSub.innerHTML = `
        <span>${esc(updated.market)} · ${esc(updated.sector)}</span>
        <span>現價 <strong>${fmtPrice(updated.price, updated.currency)}</strong> (${fmtSigned(updated.chg1d)})</span>
        <span>綜合評分 <strong>${updated.techScore}</strong></span>
        <span>${updated.ohlcv.length} 根即時 K 線（${esc(updated.asOfDate)}）</span>
      `;
      renderDiagnostics(updated);
      prepareChartSeries();
      drawChart();
    } catch (err) {
      els.btnLoad260.disabled = false;
      els.btnLoad260.textContent = `載入失敗，重試`;
      els.chartHud.textContent = `即時 260 日 K 線載入失敗：${err.message || "網路錯誤"}`;
    }
  });

  // Delegate clicks for "K線圖" buttons in table and mobile cards
  document.addEventListener("click", (e) => {
    const chartBtn = e.target.closest("[data-chart-id]");
    if (chartBtn) {
      openChartModal(chartBtn.dataset.chartId);
      return;
    }
    const tfBtn = e.target.closest("[data-tf]");
    if (tfBtn && els.dialog.open) {
      for (const b of els.dialog.querySelectorAll("[data-tf]")) b.classList.remove("active");
      tfBtn.classList.add("active");
      state.chart.tf = tfBtn.dataset.tf;
      prepareChartSeries();
      drawChart();
      return;
    }
    const subBtn = e.target.closest("[data-sub]");
    if (subBtn && els.dialog.open) {
      for (const b of els.dialog.querySelectorAll("[data-sub]")) b.classList.remove("active");
      subBtn.classList.add("active");
      state.chart.sub = subBtn.dataset.sub;
      updateHud(state.chart.hoverIdx >= 0 ? state.chart.hoverIdx : state.chart.bars.length - 1);
      drawChart();
    }
  });

  for (const ov of [els.ovMa20, els.ovMa50, els.ovMa200, els.ovBoll]) {
    ov.addEventListener("change", () => {
      if (els.dialog.open) drawChart();
    });
  }

  window.addEventListener("resize", () => {
    if (els.dialog.open) drawChart();
  });

  els.btnRefreshLive.addEventListener("click", refreshLiveQuotes);

  /* ===== Boot ===== */
  async function init() {
    try {
      const res = await fetch("../data/tech-screener.json", { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      state.updatedAtHkt = data.updatedAtHkt || "";
      state.baseStocks = Array.isArray(data.stocks) ? data.stocks : [];
      els.universeBadge.textContent = `6 大市場 · ${state.baseStocks.length} 標的`;
      populateSectors();
      updateStatusBanner();
      applyFiltersAndRender();
    } catch (err) {
      els.statusText.textContent = `技術指標快照載入失敗（${err.message}），仍可使用下方「即時自訂掃描」。`;
      els.universeBadge.textContent = "離線掃描模式";
    }

    await refreshLiveQuotes();
    restoreCustomTickers();
  }

  init();
})();
