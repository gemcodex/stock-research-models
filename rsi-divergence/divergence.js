/**
 * Full HKEX Main Board RSI Triple-Top / Triple-Bottom Divergence Analyzer UI Controller
 * Follows Modern Web Guidance for tabs, sortable tables (Invoker Commands + moveBefore),
 * and native <dialog closedby="any"> with 3-panel synchronized HiDPI Canvas trendline plotting.
 */
(function () {
  "use strict";

  const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
  const PAGE_SIZE = 100;

  const state = {
    updatedAtHkt: "",
    asOfDate: "",
    listDate: "",
    stats: {},
    dailyHistory: [],
    signals: [],
    mbRows: [], // array of objects parsed from compact columns
    mbCols: [],
    liveMap: {}, // code5 -> { price, chg1d }
    liveOk: false,
    liveTimeHkt: "",
    mode: "triple_all",
    minToM: 1, // default >= HK$1M 20D avg turnover
    divSortKey: "divScore",
    divSortDir: "descending",
    divFiltered: [],
    mbSortKey: "code",
    mbSortDir: "ascending",
    mbFiltered: [],
    mbPage: 1,
    liveBarsCache: new Map(), // code5 -> 400-day daily bars
    dialog: {
      code: null,
      name: "",
      modelLink: null,
      shortSell: false,
      avgTo20M: 0,
      mcapYi: null,
      baseSignal: null, // original snapshot signal (for exact display)
      activeSignal: null, // currently rendered signal (snapshot or recomputed)
      rawDailyBars: null,
      tf: "day",
      rsiPeriod: 14,
      pivotWindow: 3,
      minRsiSpread: 5.5,
      antiChase: true,
      bars: [],
      series: null, // { rsi, macd, sma20, sma50, sma200 }
      hoverIdx: -1,
      layout: null,
      usingCustomParams: false,
    },
  };

  const els = {
    universeBadge: document.getElementById("universe-badge"),
    statusDot: document.getElementById("status-dot"),
    statusText: document.getElementById("status-text"),
    matchSummary: document.getElementById("match-summary"),
    breadthKpis: document.getElementById("breadth-kpis"),
    modeTabs: document.getElementById("mode-tabs"),
    liqPills: document.getElementById("liq-pills"),
    fltSearch: document.getElementById("flt-search"),
    divFiltersGrid: document.getElementById("div-filters-grid"),
    mbFiltersGrid: document.getElementById("mb-filters-grid"),
    fltGrade: document.getElementById("flt-grade"),
    fltZone: document.getElementById("flt-zone"),
    fltRsiMode: document.getElementById("flt-rsi-mode"),
    fltAge: document.getElementById("flt-age"),
    fltConf: document.getElementById("flt-conf"),
    btnReset: document.getElementById("btn-reset"),
    mbRsiBand: document.getElementById("mb-rsi-band"),
    mbDivFlag: document.getElementById("mb-div-flag"),
    btnMbReset: document.getElementById("btn-mb-reset"),
    divSection: document.getElementById("div-section"),
    divTable: document.getElementById("div-table"),
    divTbody: document.getElementById("div-tbody"),
    divMobile: document.getElementById("div-mobile-cards"),
    divEmpty: document.getElementById("div-empty"),
    sortStatus: document.getElementById("sort-status"),
    mbSection: document.getElementById("mb-section"),
    mbTable: document.getElementById("mb-table"),
    mbTbody: document.getElementById("mb-tbody"),
    mbMobile: document.getElementById("mb-mobile-cards"),
    mbSortStatus: document.getElementById("mb-sort-status"),
    mbPagerInfo: document.getElementById("mb-pager-info"),
    mbPageNum: document.getElementById("mb-page-num"),
    btnMbPrev: document.getElementById("btn-mb-prev"),
    btnMbNext: document.getElementById("btn-mb-next"),
    histSection: document.getElementById("hist-section"),
    histStrip: document.getElementById("hist-strip"),
    btnExportCsv: document.getElementById("btn-export-csv"),
    btnRefreshLive: document.getElementById("btn-refresh-live"),
    dialog: document.getElementById("div-dialog"),
    dlgTitle: document.getElementById("dlg-title"),
    dlgSub: document.getElementById("dlg-sub"),
    btnLoadLive: document.getElementById("btn-load-live"),
    dlgTvLink: document.getElementById("dlg-tv-link"),
    dlgModelLink: document.getElementById("dlg-model-link"),
    dlgRsiPeriod: document.getElementById("dlg-rsi-period"),
    dlgPivotWin: document.getElementById("dlg-pivot-win"),
    dlgMinSpread: document.getElementById("dlg-min-spread"),
    dlgAntiChase: document.getElementById("dlg-antichase"),
    dlgLiveBadge: document.getElementById("dlg-live-badge"),
    chartHud: document.getElementById("chart-hud"),
    canvas: document.getElementById("div-canvas"),
    dlgDiagGrid: document.getElementById("dlg-diag-grid"),
  };

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtPrice(v) {
    if (v == null || !Number.isFinite(v)) return "—";
    const dec = v < 1 ? 3 : v < 10 ? 2 : 2;
    return `HK$${v.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec })}`;
  }

  function fmtRawPrice(v) {
    if (v == null || !Number.isFinite(v)) return "—";
    if (v < 1) return v.toFixed(3);
    if (v < 10) return v.toFixed(2);
    return v.toFixed(2);
  }

  function fmtNum(v, dec = 2, suffix = "") {
    if (v == null || !Number.isFinite(v)) return "—";
    return `${v.toFixed(dec)}${suffix}`;
  }

  function fmtSigned(v, dec = 2, suffix = "%") {
    if (v == null || !Number.isFinite(v)) return "—";
    return `${v > 0 ? "+" : ""}${v.toFixed(dec)}${suffix}`;
  }

  function fmtVol(v) {
    if (v == null || !Number.isFinite(v)) return "—";
    if (v >= 1e8) return `${(v / 1e8).toFixed(2)}億`;
    if (v >= 1e4) return `${(v / 1e4).toFixed(1)}萬`;
    return String(Math.round(v));
  }

  function tvUrl(code) {
    return `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(`HKEX:${parseInt(code, 10)}`)}`;
  }

  function getEffPrice(code, fallbackPrice, fallbackChg) {
    const lv = state.liveMap[code];
    if (lv && Number.isFinite(lv.price) && lv.price > 0) {
      return { price: lv.price, chg1d: lv.chg1d, isLive: true };
    }
    return { price: fallbackPrice, chg1d: fallbackChg, isLive: false };
  }

  function matchesMode(s, mode) {
    switch (mode) {
      case "triple_all":
        return s.pattern.startsWith("triple_");
      case "day_triple_bottom":
        return s.tf === "day" && s.pattern === "triple_bottom";
      case "day_triple_top":
        return s.tf === "day" && s.pattern === "triple_top";
      case "week_triple":
        return s.tf === "week" && s.pattern.startsWith("triple_");
      case "double_watch":
        return s.pattern.startsWith("double_");
      default:
        return false;
    }
  }

  function statusInfo(s) {
    const isTop = s.direction === "bearish";
    if (s.status === "neckline_broken") {
      return { label: isTop ? "跌破頸線" : "升破頸線", cls: isTop ? "st-broken-top" : "st-broken-bot" };
    }
    if (s.status === "confirmed") {
      return { label: "已確認轉折", cls: "st-confirmed" };
    }
    return { label: "構築第3點", cls: "st-forming" };
  }

  function entryZoneLabel(zone) {
    if (zone === "sweet_spot") return "黃金起爆";
    if (zone === "early") return "早段";
    return "延伸";
  }

  function getLiveMovePct(s, eff) {
    const p3 = s.pivots && s.pivots.length ? s.pivots[s.pivots.length - 1].price : null;
    if (eff && eff.isLive && eff.price > 0 && p3 > 0) {
      return s.direction === "bearish" ? ((p3 - eff.price) / p3) * 100 : ((eff.price - p3) / p3) * 100;
    }
    return s.moveFromP3Pct;
  }

  function formatMoveLabel(s, mv) {
    if (mv == null || !Number.isFinite(mv)) return "";
    const prefix = s.direction === "bearish" ? "回撤" : "反彈";
    return `${prefix} ${mv > 0 ? "+" : ""}${mv.toFixed(1)}%`;
  }

  function signalTagsHtml(s) {
    const tags = [];
    if (s.entryZone === "sweet_spot") tags.push(`<span class="dtag sweet">黃金起爆</span>`);
    if (s.tf === "week") tags.push(`<span class="dtag wk">週線</span>`);
    if (s.pattern === "triple_top") tags.push(`<span class="dtag top">三頂看跌</span>`);
    else if (s.pattern === "triple_bottom") tags.push(`<span class="dtag bot">三底看漲</span>`);
    else if (s.pattern === "double_top") tags.push(`<span class="dtag top">雙頂觀察</span>`);
    else if (s.pattern === "double_bottom") tags.push(`<span class="dtag bot">雙底觀察</span>`);
    if (s.fastRsiConfirm) tags.push(`<span class="dtag dual">14+9共振</span>`);
    else if (s.rsiPeriod === 9) tags.push(`<span class="dtag fast">RSI(9)靈敏</span>`);
    if (s.priceBasis === "close") tags.push(`<span class="dtag close-basis">收盤基準</span>`);
    if (s.mtfResonance) tags.push(`<span class="dtag mtf">日週共振</span>`);
    if (s.macdCoDiv) tags.push(`<span class="dtag macd">MACD共振</span>`);
    if (s.volExhaustion) tags.push(`<span class="dtag vol">量能衰竭</span>`);
    if (s.geometry === "strict") tags.push(`<span class="dtag">${s.direction === "bearish" ? "嚴格創高" : "嚴格創低"}</span>`);
    if (s.shortSell) tags.push(`<span class="dtag short">可賣空</span>`);
    return tags.join("");
  }

  function renderBreadthKpis() {
    const st = state.stats || {};
    els.breadthKpis.innerHTML = `
      <div class="kpi-box">
        <div class="kpi-title">港交所全主板覆蓋</div>
        <div class="kpi-num">${(st.totalMainBoard || state.mbRows.length).toLocaleString()} <span style="font-size:13px;font-weight:600;color:var(--text-muted);">隻</span></div>
        <div class="kpi-foot">成功掃描 ${(st.scannedActive || 0).toLocaleString()} 隻活躍／有線股</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">黃金起爆點（剛拐頭）</div>
        <div class="kpi-num" style="color:#0f766e;">${st.sweetSpotCount || 0} <span style="font-size:12.5px;font-weight:600;color:#92400e;">共振 ${st.dualRsiCount || 0}</span></div>
        <div class="kpi-foot">日 ≤ 2 日且距 P3 ≤ 4% · RSI(9)搶先 ${st.fastRsiOnlyCount || 0}</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">日線三底背馳（看漲）</div>
        <div class="kpi-num" style="color:var(--up);">${st.dailyTripleBottom || 0} <span style="font-size:12.5px;font-weight:600;">(≥1M: ${st.dailyTripleBottomLiq1M || 0})</span></div>
        <div class="kpi-foot">L3/R2 · 防追價（≤6 日 / ATR 限幅）</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">日線三頂背馳（看跌）</div>
        <div class="kpi-num" style="color:var(--down);">${st.dailyTripleTop || 0} <span style="font-size:12.5px;font-weight:600;">(≥1M: ${st.dailyTripleTopLiq1M || 0})</span></div>
        <div class="kpi-foot">價格創新高・RSI 連降三頂</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">週線三頂／三底 &amp; 共振</div>
        <div class="kpi-num"><span style="color:#6d28d9;">${(st.weeklyTripleTop || 0) + (st.weeklyTripleBottom || 0)}</span> <span style="font-size:12.5px;color:var(--amber);">共振 ${st.mtfResonanceCount || 0}</span></div>
        <div class="kpi-foot">週三頂 ${st.weeklyTripleTop || 0} · 週三底 ${st.weeklyTripleBottom || 0}（≤2週）</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">全主板 RSI 超賣 / 超買</div>
        <div class="kpi-num"><span class="up">${st.rsiOversold || 0}</span> <span style="color:var(--text-muted);font-size:14px;">/</span> <span class="down">${st.rsiOverbought || 0}</span></div>
        <div class="kpi-foot">S/A 級 ${st.gradeSA || 0} 檔 · MA200 ${st.aboveMa200Pct || 0}%</div>
      </div>
    `;
  }

  function renderHistory() {
    if (!state.dailyHistory.length) {
      els.histSection.hidden = true;
      return;
    }
    els.histSection.hidden = false;
    els.histStrip.innerHTML = state.dailyHistory
      .slice()
      .reverse()
      .map(
        (h) => `<div class="hist-chip">
          <strong>${esc(h.date)}</strong> ·
          ${h.sweetSpotCount != null ? `<span style="color:#0f766e;font-weight:700;">起爆 ${h.sweetSpotCount}</span> · ` : ""}
          <span class="up">三底 ${h.dailyTripleBottom} (≥1M:${h.dailyTripleBottomLiq1M})</span> ·
          <span class="down">三頂 ${h.dailyTripleTop} (≥1M:${h.dailyTripleTopLiq1M})</span> ·
          週 ${h.weeklyTripleTop + h.weeklyTripleBottom} · S/A ${h.gradeSA}
        </div>`
      )
      .join("");
  }

  function updateTabCounts() {
    const minTo = state.minToM;
    const passLiq = (s) => minTo <= 0 || (s.avgTo20M != null && s.avgTo20M >= minTo);
    for (const el of els.modeTabs.querySelectorAll("[data-cnt]")) {
      const m = el.dataset.cnt;
      if (m === "all_mainboard") {
        el.textContent = String(state.mbRows.filter((r) => minTo <= 0 || (r.avgTo20M != null && r.avgTo20M >= minTo)).length);
      } else {
        el.textContent = String(state.signals.filter((s) => matchesMode(s, m) && passLiq(s)).length);
      }
    }
  }

  function getDivSortVal(s, key) {
    const eff = getEffPrice(s.code, s.price, s.chg1d);
    if (key === "code") return s.code;
    if (key === "price") return eff.price ?? -Infinity;
    const v = s[key];
    return typeof v === "number" && Number.isFinite(v) ? v : -Infinity;
  }

  function compareDiv(a, b, key, dir) {
    const f = dir === "ascending" ? 1 : -1;
    if (key === "code") return f * collator.compare(a.code, b.code);
    const va = getDivSortVal(a, key);
    const vb = getDivSortVal(b, key);
    if (va === vb) {
      if (a.age !== b.age) return a.age - b.age;
      return collator.compare(a.code, b.code);
    }
    return f * (va - vb);
  }

  function applyAndRender() {
    updateTabCounts();
    const isMb = state.mode === "all_mainboard";
    els.divSection.hidden = isMb;
    els.mbSection.hidden = !isMb;
    els.divFiltersGrid.hidden = isMb;
    els.mbFiltersGrid.hidden = !isMb;

    if (isMb) {
      applyMainboardFilters();
    } else {
      applyDivergenceFilters();
    }
  }

  function applyDivergenceFilters() {
    const q = els.fltSearch.value.trim().toLowerCase();
    const minTo = state.minToM;
    const grade = els.fltGrade.value;
    const zone = els.fltZone.value;
    const rsiMode = els.fltRsiMode.value;
    const maxAge = parseInt(els.fltAge.value, 10) || 999;
    const conf = els.fltConf.value;

    const modePool = state.signals.filter((s) => matchesMode(s, state.mode));
    const filtered = modePool.filter((s) => {
      if (minTo > 0 && !(s.avgTo20M != null && s.avgTo20M >= minTo)) return false;
      if (q && !`${s.code} ${s.name}`.toLowerCase().includes(q)) return false;
      if (grade === "S" && s.grade !== "S") return false;
      if (grade === "A+" && s.grade !== "S" && s.grade !== "A") return false;
      if (grade === "B+" && s.grade === "C") return false;
      if (zone === "sweet_spot" && s.entryZone !== "sweet_spot") return false;
      if (zone === "early_plus" && s.entryZone !== "sweet_spot" && s.entryZone !== "early") return false;
      if (rsiMode === "dual" && !s.fastRsiConfirm) return false;
      if (rsiMode === "14" && (s.rsiPeriod || 14) !== 14) return false;
      if (rsiMode === "9" && s.rsiPeriod !== 9) return false;
      if (s.age > maxAge) return false;
      if (conf === "macd" && !s.macdCoDiv) return false;
      if (conf === "vol" && !s.volExhaustion) return false;
      if (conf === "mtf" && !s.mtfResonance) return false;
      if (conf === "strict" && s.geometry !== "strict") return false;
      if (conf === "short" && !s.shortSell) return false;
      if (conf === "model" && !s.modelLink) return false;
      return true;
    });

    filtered.sort((a, b) => compareDiv(a, b, state.divSortKey, state.divSortDir));
    state.divFiltered = filtered;

    const modeLabel = els.modeTabs.querySelector('[aria-selected="true"]')?.childNodes[0]?.textContent?.trim() || "";
    els.matchSummary.textContent = `${modeLabel}命中 ${filtered.length} / ${modePool.length} 筆訊號（全主板總庫 ${state.mbRows.length} 隻）`;
    els.divEmpty.hidden = filtered.length > 0;

    renderDivTable(filtered);
    renderDivMobile(filtered);
  }

  function renderDivTable(list) {
    els.divTbody.innerHTML = list
      .map((s, idx) => {
        const eff = getEffPrice(s.code, s.price, s.chg1d);
        const mv = getLiveMovePct(s, eff);
        const chgCls = (eff.chg1d ?? 0) > 0 ? "up" : (eff.chg1d ?? 0) < 0 ? "down" : "flat";
        const pStr = s.pivots.map((p) => fmtRawPrice(p.price)).join("→");
        const rStr = s.pivots.map((p) => (p.rsi != null ? p.rsi.toFixed(1) : "—")).join("→");
        const st = statusInfo(s);
        const pDeltaCls = s.direction === "bearish" ? "up" : "down";
        const rDeltaCls = s.direction === "bearish" ? "down" : "up";
        const unit = s.tf === "week" ? "週前" : "日前";
        const mvCls = s.entryZone === "sweet_spot" ? "sweet" : (mv != null && mv > (s.tf === "week" ? 8.5 : 6.5) ? "warn" : "");
        const sigKey = `${s.code}|${s.pattern}|${s.tf}`;

        return `<tr data-sig="${esc(sigKey)}" data-idx="${idx}">
          <th scope="row" data-value="${esc(s.code)}">
            <div class="row-head">
              <span class="row-code">${esc(s.code)}.HK</span>
              <span class="row-name" title="${esc(s.name)}">${esc(s.name)}</span>
            </div>
            <div class="tags-row">${signalTagsHtml(s)}</div>
          </th>
          <td data-value="${s.divScore}"><span class="grade-pill grade-${esc(s.grade)}">${esc(s.grade)} ${s.divScore}</span></td>
          <td data-value="${eff.price ?? ""}">
            <strong>${fmtPrice(eff.price)}</strong>
            <div class="${chgCls}" style="font-size:11px;">${fmtSigned(eff.chg1d)}${eff.isLive ? " 即時" : ""}</div>
          </td>
          <td data-value="${s.priceDeltaPct ?? ""}" class="traj-cell">
            <strong>${pStr}</strong>
            <div class="${pDeltaCls}">${fmtSigned(s.priceDeltaPct, 1)}</div>
          </td>
          <td data-value="${s.absRsiSpread ?? ""}" class="traj-cell">
            <strong>${rStr}</strong>
            <div class="${rDeltaCls}">ΔRSI ${fmtSigned(s.rsiSpread, 1, "")}</div>
          </td>
          <td data-value="${s.age}">
            <span class="status-chip ${st.cls}">${st.label}</span>
            <div class="move-sub ${mvCls}">${s.age === 0 ? "今日P3" : `${s.age}${unit}`} · ${formatMoveLabel(s, mv)}</div>
          </td>
          <td data-value="${s.distNecklinePct ?? ""}" class="traj-cell">
            <strong>${fmtRawPrice(s.neckline)}</strong>
            <div style="font-size:11px;">${fmtSigned(s.distNecklinePct, 1)}</div>
          </td>
          <td data-value="${s.riskReward ?? ""}" class="traj-cell">
            <strong>${fmtRawPrice(s.target)}</strong>
            <div style="font-size:11px;color:var(--primary);">R:R ${fmtNum(s.riskReward, 2)}x</div>
          </td>
          <td data-value="${s.avgTo20M ?? ""}">${fmtNum(s.avgTo20M, 1)}</td>
          <td data-value="${s.mcapYi ?? ""}">${s.mcapYi != null ? fmtNum(s.mcapYi, 1) : "—"}</td>
          <td style="text-align:center;">
            <div class="row-acts">
              <button type="button" class="btn-row" data-open-sig="${esc(sigKey)}">背馳圖表</button>
              ${s.modelLink ? `<a class="btn-row model" href="${esc(s.modelLink)}">模型</a>` : ""}
            </div>
          </td>
        </tr>`;
      })
      .join("");
  }

  function renderDivMobile(list) {
    els.divMobile.innerHTML = list
      .map((s) => {
        const eff = getEffPrice(s.code, s.price, s.chg1d);
        const mv = getLiveMovePct(s, eff);
        const chgCls = (eff.chg1d ?? 0) > 0 ? "up" : (eff.chg1d ?? 0) < 0 ? "down" : "flat";
        const pStr = s.pivots.map((p) => fmtRawPrice(p.price)).join("→");
        const rStr = s.pivots.map((p) => (p.rsi != null ? p.rsi.toFixed(1) : "—")).join("→");
        const st = statusInfo(s);
        const unit = s.tf === "week" ? "週前" : "日前";
        const mvCls = s.entryZone === "sweet_spot" ? "sweet" : (mv != null && mv > (s.tf === "week" ? 8.5 : 6.5) ? "warn" : "");
        const sigKey = `${s.code}|${s.pattern}|${s.tf}`;
        return `<div class="m-card">
          <div class="m-card-top">
            <div style="min-width:0;">
              <div class="row-head">
                <strong>${esc(s.code)}.HK</strong>
                <span class="row-name">${esc(s.name)}</span>
              </div>
              <div class="tags-row">${signalTagsHtml(s)}</div>
            </div>
            <div style="text-align:right;flex:none;">
              <span class="grade-pill grade-${esc(s.grade)}">${esc(s.grade)} ${s.divScore}</span>
              <div style="margin-top:3px;font-size:12.5px;"><strong>${fmtPrice(eff.price)}</strong> <span class="${chgCls}">${fmtSigned(eff.chg1d, 1)}</span></div>
            </div>
          </div>
          <div class="m-card-grid">
            <div style="grid-column:span 2;">價位：<strong>${pStr}</strong> (${fmtSigned(s.priceDeltaPct, 1)})</div>
            <div style="grid-column:span 2;">RSI(${s.rsiPeriod || 14})：<strong>${rStr}</strong> (Δ ${fmtSigned(s.rsiSpread, 1, "")})</div>
            <div>時機：<span class="status-chip ${st.cls}">${st.label}</span> <span class="move-sub ${mvCls}">${s.age === 0 ? "今日P3" : `${s.age}${unit}`} · ${formatMoveLabel(s, mv)}</span></div>
            <div>頸線 / 目標：<strong>${fmtRawPrice(s.neckline)}</strong> / <strong>${fmtRawPrice(s.target)}</strong></div>
            <div>風報比：<strong>${fmtNum(s.riskReward, 2)}x</strong></div>
            <div>20D均成：<strong>${fmtNum(s.avgTo20M, 1)}M</strong></div>
          </div>
          <div class="m-card-actions">
            <button type="button" class="btn-row" data-open-sig="${esc(sigKey)}">開啟三窗背馳趨勢線圖</button>
            ${s.modelLink ? `<a class="btn-row model" href="${esc(s.modelLink)}">估值模型 →</a>` : ""}
          </div>
        </div>`;
      })
      .join("");
  }

  /* ===== Full Main Board Directory Tab ===== */
  function applyMainboardFilters() {
    const q = els.fltSearch.value.trim().toLowerCase();
    const minTo = state.minToM;
    const rsiBand = els.mbRsiBand.value;
    const divFlag = els.mbDivFlag.value;

    const filtered = state.mbRows.filter((r) => {
      if (minTo > 0 && !(r.avgTo20M != null && r.avgTo20M >= minTo)) return false;
      if (q && !`${r.code} ${r.name}`.toLowerCase().includes(q)) return false;
      if (rsiBand === "os30" && !(r.rsi14 != null && r.rsi14 <= 30)) return false;
      if (rsiBand === "low40" && !(r.rsi14 != null && r.rsi14 <= 40)) return false;
      if (rsiBand === "ob70" && !(r.rsi14 != null && r.rsi14 >= 70)) return false;
      if (rsiBand === "high60" && !(r.rsi14 != null && r.rsi14 >= 60)) return false;
      if (divFlag === "ANY_TRIPLE" && !/\b(DT|DB|WT|WB)\b/.test(r.divMask)) return false;
      if (["DT", "DB", "WT", "WB"].includes(divFlag) && !r.divMask.split(",").includes(divFlag)) return false;
      if (divFlag === "SHORT" && !r.shortSell) return false;
      if (divFlag === "MODEL" && !r.modelLink) return false;
      return true;
    });

    const f = state.mbSortDir === "ascending" ? 1 : -1;
    const k = state.mbSortKey;
    filtered.sort((a, b) => {
      if (k === "code") return f * collator.compare(a.code, b.code);
      const va = typeof a[k] === "number" && Number.isFinite(a[k]) ? a[k] : -Infinity;
      const vb = typeof b[k] === "number" && Number.isFinite(b[k]) ? b[k] : -Infinity;
      if (va === vb) return collator.compare(a.code, b.code);
      return f * (va - vb);
    });

    state.mbFiltered = filtered;
    const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
    if (state.mbPage > totalPages) state.mbPage = totalPages;
    if (state.mbPage < 1) state.mbPage = 1;
    const start = (state.mbPage - 1) * PAGE_SIZE;
    const slice = filtered.slice(start, start + PAGE_SIZE);

    els.matchSummary.textContent = `全主板總庫命中 ${filtered.length.toLocaleString()} / ${state.mbRows.length.toLocaleString()} 隻（第 ${state.mbPage}/${totalPages} 頁）`;
    els.mbPagerInfo.textContent = `顯示第 ${filtered.length ? start + 1 : 0} – ${Math.min(start + PAGE_SIZE, filtered.length)} 筆，共 ${filtered.length.toLocaleString()} 筆`;
    els.mbPageNum.textContent = `${state.mbPage} / ${totalPages}`;
    els.btnMbPrev.disabled = state.mbPage <= 1;
    els.btnMbNext.disabled = state.mbPage >= totalPages;

    const maskTags = (mask, shortSell) => {
      const out = [];
      if (mask) {
        for (const t of mask.split(",")) {
          if (t === "DT") out.push(`<span class="dtag top">日三頂</span>`);
          else if (t === "DB") out.push(`<span class="dtag bot">日三底</span>`);
          else if (t === "WT") out.push(`<span class="dtag wk">週三頂</span>`);
          else if (t === "WB") out.push(`<span class="dtag wk">週三底</span>`);
          else if (t === "2T") out.push(`<span class="dtag">雙頂</span>`);
          else if (t === "2B") out.push(`<span class="dtag">雙底</span>`);
        }
      }
      if (shortSell) out.push(`<span class="dtag short">可賣空</span>`);
      return out.join("");
    };

    els.mbTbody.innerHTML = slice
      .map((r) => {
        const chgCls = (r.chg1d ?? 0) > 0 ? "up" : (r.chg1d ?? 0) < 0 ? "down" : "flat";
        const rsiCls = r.rsi14 != null && r.rsi14 <= 30 ? "up" : r.rsi14 != null && r.rsi14 >= 70 ? "down" : "";
        const m200Cls = (r.distMa200 ?? 0) > 0 ? "up" : (r.distMa200 ?? 0) < 0 ? "down" : "flat";
        return `<tr data-code="${esc(r.code)}">
          <th scope="row" data-value="${esc(r.code)}">
            <div class="row-head">
              <span class="row-code">${esc(r.code)}.HK</span>
              <span class="row-name" title="${esc(r.name)}">${esc(r.name)}</span>
            </div>
            <div class="tags-row">${maskTags(r.divMask, r.shortSell)}</div>
          </th>
          <td data-value="${r.price ?? ""}"><strong>${fmtPrice(r.price)}</strong></td>
          <td data-value="${r.chg1d ?? ""}" class="${chgCls}">${fmtSigned(r.chg1d)}</td>
          <td data-value="${r.avgTo20M ?? ""}">${fmtNum(r.avgTo20M, 2)}</td>
          <td data-value="${r.mcapYi ?? ""}">${r.mcapYi != null ? fmtNum(r.mcapYi, 1) : "—"}</td>
          <td data-value="${r.rsi14 ?? ""}" class="${rsiCls}"><strong>${fmtNum(r.rsi14, 1)}</strong></td>
          <td data-value="${r.rsi6 ?? ""}">${fmtNum(r.rsi6, 1)}</td>
          <td data-value="${r.wRsi14 ?? ""}">${fmtNum(r.wRsi14, 1)}</td>
          <td data-value="${r.distMa200 ?? ""}" class="${m200Cls}">${fmtSigned(r.distMa200, 1)}</td>
          <td style="text-align:center;">
            <div class="row-acts">
              <button type="button" class="btn-row" data-open-mb="${esc(r.code)}">即時分析</button>
              ${r.modelLink ? `<a class="btn-row model" href="${esc(r.modelLink)}">模型</a>` : ""}
            </div>
          </td>
        </tr>`;
      })
      .join("");

    els.mbMobile.innerHTML = slice
      .map((r) => {
        const chgCls = (r.chg1d ?? 0) > 0 ? "up" : (r.chg1d ?? 0) < 0 ? "down" : "flat";
        return `<div class="m-card">
          <div class="m-card-top">
            <div style="min-width:0;">
              <div class="row-head"><strong>${esc(r.code)}.HK</strong> <span class="row-name">${esc(r.name)}</span></div>
              <div class="tags-row">${maskTags(r.divMask, r.shortSell)}</div>
            </div>
            <div style="text-align:right;flex:none;">
              <strong>${fmtPrice(r.price)}</strong>
              <div class="${chgCls}" style="font-size:12px;">${fmtSigned(r.chg1d)}</div>
            </div>
          </div>
          <div class="m-card-grid">
            <div>日 RSI(14)：<strong>${fmtNum(r.rsi14, 1)}</strong></div>
            <div>週 RSI(14)：<strong>${fmtNum(r.wRsi14, 1)}</strong></div>
            <div>20D均成：<strong>${fmtNum(r.avgTo20M, 2)}M</strong></div>
            <div>市值：<strong>${r.mcapYi != null ? `${fmtNum(r.mcapYi, 1)}億` : "—"}</strong></div>
          </div>
          <div class="m-card-actions">
            <button type="button" class="btn-row" data-open-mb="${esc(r.code)}">即時分析（400日 K 線）</button>
            ${r.modelLink ? `<a class="btn-row model" href="${esc(r.modelLink)}">估值模型 →</a>` : ""}
          </div>
        </div>`;
      })
      .join("");
  }

  /* ===== Sortable Tables (Invoker Commands + moveBefore) ===== */
  function reorderRows(container, orderedRows) {
    const useMoveBefore = typeof container.moveBefore === "function";
    for (const row of orderedRows) {
      if (useMoveBefore) container.moveBefore(row, null);
      else container.appendChild(row);
    }
  }

  function handleDivSort(button) {
    const th = button.closest("th");
    if (!th) return;
    const key = th.dataset.key;
    const type = th.dataset.type || "string";
    const dir = th.getAttribute("aria-sort") === "ascending" ? "descending" : "ascending";
    for (const h of els.divTable.tHead.rows[0].cells) h.removeAttribute("aria-sort");
    th.setAttribute("aria-sort", dir);
    state.divSortKey = key;
    state.divSortDir = dir;

    const factor = dir === "ascending" ? 1 : -1;
    const colIdx = th.cellIndex;
    const rows = Array.from(els.divTbody.rows);
    rows.sort((a, b) => {
      const rawA = a.cells[colIdx].dataset.value ?? a.cells[colIdx].textContent.trim();
      const rawB = b.cells[colIdx].dataset.value ?? b.cells[colIdx].textContent.trim();
      if (type === "number") {
        const na = rawA === "" ? -Infinity : parseFloat(rawA);
        const nb = rawB === "" ? -Infinity : parseFloat(rawB);
        return factor * (na - nb);
      }
      return factor * collator.compare(rawA, rawB);
    });
    reorderRows(els.divTbody, rows);
    state.divFiltered.sort((a, b) => compareDiv(a, b, key, dir));
    renderDivMobile(state.divFiltered);
    els.sortStatus.textContent = `已依「${button.textContent.trim()}」${dir === "ascending" ? "遞增" : "遞減"}排序，共 ${rows.length} 筆。`;
  }

  function handleMbSort(button) {
    const th = button.closest("th");
    if (!th) return;
    const key = th.dataset.key;
    const dir = th.getAttribute("aria-sort") === "ascending" ? "descending" : "ascending";
    for (const h of els.mbTable.tHead.rows[0].cells) h.removeAttribute("aria-sort");
    th.setAttribute("aria-sort", dir);
    state.mbSortKey = key;
    state.mbSortDir = dir;
    state.mbPage = 1;
    applyMainboardFilters();
    els.mbSortStatus.textContent = `總庫已依「${button.textContent.trim()}」${dir === "ascending" ? "遞增" : "遞減"}排序。`;
  }

  els.divTable.addEventListener("command", (e) => {
    if (e.command === "--sort" && e.source) handleDivSort(e.source);
  });
  els.mbTable.addEventListener("command", (e) => {
    if (e.command === "--sort" && e.source) handleMbSort(e.source);
  });
  if (!("commandForElement" in HTMLButtonElement.prototype)) {
    for (const b of els.divTable.tHead.querySelectorAll('button[command="--sort"]')) {
      b.addEventListener("click", () => handleDivSort(b));
    }
    for (const b of els.mbTable.tHead.querySelectorAll('button[command="--sort"]')) {
      b.addEventListener("click", () => handleMbSort(b));
    }
  }

  /* ===== Mode Tabs (Single-row + Arrow Navigation) ===== */
  function selectModeTab(tabBtn, shouldFocus = false) {
    const tabs = Array.from(els.modeTabs.querySelectorAll('[role="tab"]'));
    for (const t of tabs) {
      const act = t === tabBtn;
      t.setAttribute("aria-selected", act ? "true" : "false");
      t.tabIndex = act ? 0 : -1;
    }
    if (shouldFocus) tabBtn.focus();
    tabBtn.scrollIntoView({ block: "nearest", inline: "nearest" });
    state.mode = tabBtn.dataset.mode;
    state.mbPage = 1;
    applyAndRender();
  }

  els.modeTabs.addEventListener("click", (e) => {
    const btn = e.target.closest('[role="tab"]');
    if (btn) selectModeTab(btn, false);
  });

  els.modeTabs.addEventListener("keydown", (e) => {
    const tabs = Array.from(els.modeTabs.querySelectorAll('[role="tab"]'));
    const cur = tabs.indexOf(document.activeElement);
    if (cur < 0) return;
    let next = -1;
    if (e.key === "ArrowRight") next = (cur + 1) % tabs.length;
    else if (e.key === "ArrowLeft") next = (cur - 1 + tabs.length) % tabs.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = tabs.length - 1;
    if (next >= 0) {
      e.preventDefault();
      selectModeTab(tabs[next], true);
    }
  });

  /* ===== Filters, Pagination & Reset ===== */
  els.liqPills.addEventListener("click", (e) => {
    const btn = e.target.closest(".liq-pill");
    if (!btn) return;
    for (const b of els.liqPills.querySelectorAll(".liq-pill")) b.classList.remove("active");
    btn.classList.add("active");
    state.minToM = parseFloat(btn.dataset.minTo) || 0;
    state.mbPage = 1;
    applyAndRender();
  });

  for (const el of [els.fltSearch, els.fltGrade, els.fltZone, els.fltRsiMode, els.fltAge, els.fltConf, els.mbRsiBand, els.mbDivFlag]) {
    el.addEventListener("input", () => { state.mbPage = 1; applyAndRender(); });
    el.addEventListener("change", () => { state.mbPage = 1; applyAndRender(); });
  }

  els.btnReset.addEventListener("click", () => {
    els.fltSearch.value = "";
    els.fltGrade.value = "ALL";
    els.fltZone.value = "ALL";
    els.fltRsiMode.value = "ALL";
    els.fltAge.value = "999";
    els.fltConf.value = "ALL";
    state.minToM = 1;
    for (const b of els.liqPills.querySelectorAll(".liq-pill")) {
      b.classList.toggle("active", b.dataset.minTo === "1");
    }
    applyAndRender();
  });

  els.btnMbReset.addEventListener("click", () => {
    els.fltSearch.value = "";
    els.mbRsiBand.value = "ALL";
    els.mbDivFlag.value = "ALL";
    state.minToM = 0;
    for (const b of els.liqPills.querySelectorAll(".liq-pill")) {
      b.classList.toggle("active", b.dataset.minTo === "0");
    }
    state.mbPage = 1;
    applyAndRender();
  });

  els.btnMbPrev.addEventListener("click", () => {
    if (state.mbPage > 1) { state.mbPage -= 1; applyMainboardFilters(); }
  });
  els.btnMbNext.addEventListener("click", () => {
    state.mbPage += 1;
    applyMainboardFilters();
  });

  /* ===== Live Quotes Overlay via assets/live-quotes.js ===== */
  async function refreshLiveQuotes() {
    if (!window.LiveMarket) return;
    els.btnRefreshLive.disabled = true;
    try {
      const codes = Array.from(new Set(state.signals.slice(0, 180).map((s) => `hk${s.code}`)));
      const api = await window.LiveMarket.refresh(codes, "../data/market-snapshot.json");
      let hits = 0;
      for (const sym of Object.keys(api.equities || {})) {
        if (!sym.startsWith("hk")) continue;
        const c = sym.slice(2).padStart(5, "0");
        const q = api.equities[sym];
        if (q && q.price > 0) {
          state.liveMap[c] = { price: q.price, chg1d: q.changePct };
          hits += 1;
        }
      }
      state.liveOk = api.state.liveOk && hits > 0;
      state.liveTimeHkt = api.state.updatedAtHkt || "";
      updateBanner();
      applyAndRender();
    } catch (_) {
      updateBanner();
    } finally {
      els.btnRefreshLive.disabled = false;
    }
  }

  function updateBanner() {
    els.statusDot.className = `dot ${state.liveOk ? "ok" : ""}`;
    els.statusText.textContent = state.liveOk
      ? `即時報價已連線（${state.liveTimeHkt}）· 全主板掃描快照：${state.asOfDate}（HKEX 名單 ${state.listDate}）`
      : `全主板掃描快照：${state.asOfDate || "—"}（更新於 ${state.updatedAtHkt || "—"} · HKEX 名單 ${state.listDate || "—"}）`;
  }

  /* ===== CSV Export ===== */
  function csvCell(v) {
    const s = String(v ?? "");
    return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  }

  els.btnExportCsv.addEventListener("click", () => {
    const list = state.mode === "all_mainboard" ? state.mbFiltered : state.divFiltered;
    let csv = "";
    if (state.mode === "all_mainboard") {
      const hdr = ["代號", "名稱", "現價", "1日%", "20D均成(M)", "市值(億)", "日RSI14", "日RSI6", "週RSI14", "距MA200%", "可賣空", "背馳標籤"];
      const rows = list.map((r) => [r.code + ".HK", r.name, r.price, r.chg1d, r.avgTo20M, r.mcapYi, r.rsi14, r.rsi6, r.wRsi14, r.distMa200, r.shortSell ? "Y" : "N", r.divMask].map(csvCell).join(","));
      csv = [hdr.join(","), ...rows].join("\n");
    } else {
      const hdr = ["代號", "名稱", "形態", "週期", "RSI週期", "14+9雙速共振", "價位基準", "起爆階段", "距P3波動%", "方向", "評級", "評分", "狀態", "第3點年齡", "幾何", "現價", "1日%", "P1日期", "P1價", "P1_RSI", "P2日期", "P2價", "P2_RSI", "P3日期", "P3價", "P3_RSI", "價變%", "ΔRSI", "頸線", "距頸線%", "失效價", "目標價", "風報比", "MACD共振", "量能衰竭", "日週共振", "20D均成(M)", "市值(億)", "可賣空"];
      const rows = list.map((s) => {
        const eff = getEffPrice(s.code, s.price, s.chg1d);
        const mv = getLiveMovePct(s, eff);
        const p1 = s.pivots[0] || {};
        const p2 = s.pivots[1] || {};
        const p3 = s.pivots[2] || s.pivots[1] || {};
        return [
          `${s.code}.HK`, s.name, s.pattern, s.tf, s.rsiPeriod || 14,
          s.fastRsiConfirm ? "Y" : "N", s.priceBasis === "close" ? "close" : "wick",
          entryZoneLabel(s.entryZone), mv != null ? mv.toFixed(2) : "",
          s.direction, s.grade, s.divScore,
          statusInfo(s).label, s.age, s.geometry, eff.price, eff.chg1d,
          p1.date, p1.price, p1.rsi, p2.date, p2.price, p2.rsi, p3.date, p3.price, p3.rsi,
          s.priceDeltaPct, s.rsiSpread, s.neckline, s.distNecklinePct, s.invalidation, s.target, s.riskReward,
          s.macdCoDiv ? "Y" : "N", s.volExhaustion ? "Y" : "N", s.mtfResonance ? "Y" : "N",
          s.avgTo20M, s.mcapYi, s.shortSell ? "Y" : "N",
        ].map(csvCell).join(",");
      });
      csv = [hdr.join(","), ...rows].join("\n");
    }
    const blob = new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `hkex-rsi-divergence-${state.mode}-${state.asOfDate || new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });

  /* ===== Native <dialog> 3-Panel Visual Analyzer ===== */
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const outside = (e, dlg) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    els.dialog.addEventListener("pointerdown", (e) => { pressedOutside = outside(e, els.dialog); });
    els.dialog.addEventListener("pointerup", (e) => { if (pressedOutside && outside(e, els.dialog)) els.dialog.close(); });
  }
  els.dialog.addEventListener("close", () => { els.dialog.returnValue = ""; });

  function syncDlgTfBtns() {
    for (const b of els.dialog.querySelectorAll("[data-tf]")) {
      b.classList.toggle("active", b.dataset.tf === state.dialog.tf);
    }
  }

  function updateDialogSub() {
    const d = state.dialog;
    const sig = d.activeSignal;
    const modeTxt = d.antiChase ? "防追價" : "歷史回看";
    const sigTxt = sig
      ? `${sig.tf === "week" ? "週線" : "日線"} ${sig.pattern === "triple_top" ? "三頂看跌" : sig.pattern === "triple_bottom" ? "三底看漲" : sig.pattern === "double_top" ? "雙頂觀察" : "雙底觀察"} · RSI(${sig.rsiPeriod || d.rsiPeriod}) · 評級 ${sig.grade} (${sig.divScore}分)`
      : `目前參數（${d.tf === "week" ? "週線" : "日線"} RSI(${d.rsiPeriod}) / L=${d.pivotWindow} / Δ≥${d.minRsiSpread} / ${modeTxt}）下無符合三頂/三底訊號`;
    els.dlgTitle.textContent = `${d.code}.HK ${d.name}`;
    els.dlgSub.innerHTML = `
      <span>${esc(sigTxt)}</span>
      <span>20D均成 <strong>HK$${fmtNum(d.avgTo20M, 2)}M</strong></span>
      ${d.mcapYi != null ? `<span>市值 <strong>${fmtNum(d.mcapYi, 1)}億</strong></span>` : ""}
      <span>${d.bars.length} 根 K 線</span>
    `;
  }

  function renderDialogDiagnostics() {
    const d = state.dialog;
    const sig = d.activeSignal;
    if (!sig) {
      els.dlgDiagGrid.innerHTML = `<div class="diag-box" style="grid-column:1/-1;"><h3>當前參數下未偵測到符合條件的三頂／三底背馳</h3><p style="margin:0;font-size:12.5px;color:var(--text-sec);">若該股已反彈超過 ATR 防追價限幅或超過 6 個交易日，可將上方「模式」切換為<strong>「歷史回看（20根）」</strong>檢視過去結構；或嘗試切換 RSI(9)、L2/R1、最小背馳差 ≥4.5 與日線／週線。</p></div>`;
      return;
    }
    const st = statusInfo(sig);
    const waveMarks = ["①", "②", "③"];
    const waveRows = sig.pivots
      .map(
        (p, i) => `<tr>
          <td><strong>${waveMarks[i]} ${p.confirmed ? "確認" : "構築中"}</strong></td>
          <td>${esc(p.date)}</td>
          <td><strong>${fmtRawPrice(p.price)}</strong></td>
          <td><strong>${fmtNum(p.rsi, 1)}</strong></td>
          <td>${p.macdDif != null ? fmtNum(p.macdDif, 3) : "—"}</td>
          <td>${fmtVol(p.vol)}</td>
        </tr>`
      )
      .join("");
    const valleyRows = (sig.valleys || [])
      .map(
        (v, i) => `<tr>
          <td style="color:var(--amber);">回檔/反彈 ${i + 1}</td>
          <td>${esc(v.date)}</td>
          <td>${fmtRawPrice(v.price)}</td>
          <td>${fmtNum(v.rsi, 1)}</td>
          <td>—</td>
          <td>—</td>
        </tr>`
      )
      .join("");

    const bd = sig.scoreBreakdown || {};
    const engTxt = `RSI(${sig.rsiPeriod || 14})${sig.fastRsiConfirm ? " · 14+9雙速共振" : ""}`;
    const basisTxt = sig.priceBasis === "close" ? "收盤價基準" : "影線高低基準";
    const zoneTxt = entryZoneLabel(sig.entryZone);
    els.dlgDiagGrid.innerHTML = `
      <div class="diag-box">
        <h3>三浪關鍵點位明細（${sig.tf === "week" ? "週線" : "日線"} · ${esc(basisTxt)}）</h3>
        <div style="overflow-x:auto;">
          <table class="wave-table">
            <thead><tr><th>點位</th><th>日期</th><th>價位</th><th>RSI</th><th>MACD DIF</th><th>均量</th></tr></thead>
            <tbody>${waveRows}${valleyRows}</tbody>
          </table>
        </div>
      </div>
      <div class="diag-box">
        <h3>交易計劃與確認訊號</h3>
        <div class="kv-grid">
          <div class="kv-row"><span>確認狀態</span><span class="status-chip ${st.cls}">${st.label}</span></div>
          <div class="kv-row"><span>起爆階段</span><span style="color:${sig.entryZone === "sweet_spot" ? "#0f766e" : "var(--text)"};">${esc(zoneTxt)}</span></div>
          <div class="kv-row"><span>偵測引擎</span><span>${esc(engTxt)}</span></div>
          <div class="kv-row"><span>價位基準</span><span>${esc(basisTxt)}</span></div>
          <div class="kv-row"><span>距 P3 波動</span><span>${formatMoveLabel(sig, sig.moveFromP3Pct) || "—"}</span></div>
          <div class="kv-row"><span>形態幾何</span><span>${sig.geometry === "strict" ? "嚴格遞增/遞減" : sig.geometry === "plateau" ? "平台三頂/三底" : "雙頂/雙底"}</span></div>
          <div class="kv-row"><span>頸線位</span><span style="color:var(--amber);">${fmtRawPrice(sig.neckline)} (${fmtSigned(sig.distNecklinePct, 1)})</span></div>
          <div class="kv-row"><span>失效止損 (±1.5%)</span><span class="down">${fmtRawPrice(sig.invalidation)}</span></div>
          <div class="kv-row"><span>等幅目標位</span><span class="up">${fmtRawPrice(sig.target)}</span></div>
          <div class="kv-row"><span>理論風報比</span><span style="color:var(--primary);">${fmtNum(sig.riskReward, 2)}x</span></div>
          <div class="kv-row"><span>MACD 同步背馳</span><span class="${sig.macdCoDiv ? "up" : "flat"}">${sig.macdCoDiv ? "✓ 成立" : "—"}</span></div>
          <div class="kv-row"><span>量能衰竭 (P3&lt;P1)</span><span class="${sig.volExhaustion ? "up" : "flat"}">${sig.volExhaustion ? "✓ 成立" : "—"}</span></div>
          <div class="kv-row"><span>日週跨週期共振</span><span class="${sig.mtfResonance ? "up" : "flat"}">${sig.mtfResonance ? "✓ 共振" : "—"}</span></div>
          <div class="kv-row" style="grid-column:1/-1;"><span>評分拆解</span><span>幅 ${bd.rsiSpread ?? 0} / 源 ${bd.origin ?? 0} / 時機 ${bd.freshEntry ?? 0} / 構 ${bd.structure ?? 0} / 證 ${bd.confirm ?? 0} / 流 ${bd.liq ?? 0}</span></div>
        </div>
      </div>
    `;
  }

  function updateHud(idx) {
    const d = state.dialog;
    if (!d.bars.length || !d.series || idx < 0 || idx >= d.bars.length) return;
    const b = d.bars[idx];
    const prevC = idx > 0 ? d.bars[idx - 1][4] : b[1];
    const pct = prevC > 0 ? ((b[4] - prevC) / prevC) * 100 : 0;
    const cls = pct > 0 ? "up" : pct < 0 ? "down" : "flat";
    els.chartHud.innerHTML = `
      <span><strong>${b[0]}</strong></span>
      <span>開 <strong>${fmtRawPrice(b[1])}</strong></span>
      <span>高 <strong>${fmtRawPrice(b[2])}</strong></span>
      <span>低 <strong>${fmtRawPrice(b[3])}</strong></span>
      <span>收 <strong>${fmtRawPrice(b[4])}</strong> (<span class="${cls}">${fmtSigned(pct)}</span>)</span>
      <span>量 <strong>${fmtVol(b[5])}</strong></span>
      <span style="color:#0f4c81;">RSI(${d.rsiPeriod}) <strong>${fmtNum(d.series.rsi[idx], 1)}</strong></span>
      <span>DIF <strong>${fmtNum(d.series.macd.dif[idx], 3)}</strong></span>
      <span>柱 <strong>${fmtNum(d.series.macd.hist[idx], 3)}</strong></span>
    `;
  }

  function drawLineSeries(ctx, vals, start, end, toX, toY, color, width = 1.2, dash = []) {
    ctx.save();
    ctx.beginPath();
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.setLineDash(dash);
    let started = false;
    for (let i = start; i <= end; i += 1) {
      const v = vals[i];
      if (v == null || !Number.isFinite(v)) { started = false; continue; }
      const x = toX(i);
      const y = toY(v);
      if (!started) { ctx.moveTo(x, y); started = true; }
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
    ctx.restore();
  }

  function drawChart() {
    const canvas = els.canvas;
    const d = state.dialog;
    const bars = d.bars;
    const series = d.series;
    if (!bars.length || !series) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const rect = canvas.getBoundingClientRect();
    const cssW = Math.max(300, Math.round(rect.width));
    const cssH = Math.max(360, Math.round(rect.height));
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    ctx.clearRect(0, 0, cssW, cssH);
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, cssW, cssH);

    const padL = 10;
    const padR = 62;
    const padT = 16;
    const padB = 22;
    const plotW = cssW - padL - padR;

    const mainTop = padT;
    const mainH = Math.round((cssH - padT - padB) * 0.49);
    const rsiTop = mainTop + mainH + 16;
    const rsiH = Math.round((cssH - padT - padB) * 0.23);
    const macdTop = rsiTop + rsiH + 16;
    const macdH = cssH - padB - macdTop;

    const sig = d.activeSignal;
    const dateIdxMap = new Map();
    for (let i = 0; i < bars.length; i += 1) dateIdxMap.set(bars[i][0], i);

    let start = Math.max(0, bars.length - (d.tf === "week" ? 70 : 145));
    if (sig && sig.pivots && sig.pivots.length) {
      const p1Date = sig.pivots[0].date;
      const p1Idx = dateIdxMap.get(p1Date);
      if (p1Idx != null) {
        start = Math.min(start, Math.max(0, p1Idx - 12));
      }
    }
    const end = bars.length - 1;
    const count = end - start + 1;
    const stepX = plotW / Math.max(count, 1);
    const candleW = Math.max(2, Math.min(10, stepX * 0.66));
    const toX = (i) => padL + (i - start + 0.5) * stepX;

    d.layout = { padL, plotW, start, end, stepX, cssW, cssH, mainTop, mainH, rsiTop, rsiH, macdTop, macdH };

    // Price range including neckline/invalidation/target (clamped so extreme targets don't squash candles)
    let minP = Infinity;
    let maxP = -Infinity;
    for (let i = start; i <= end; i += 1) {
      minP = Math.min(minP, bars[i][3]);
      maxP = Math.max(maxP, bars[i][2]);
    }
    if (sig) {
      if (sig.invalidation != null) { minP = Math.min(minP, sig.invalidation); maxP = Math.max(maxP, sig.invalidation); }
      if (sig.neckline != null) { minP = Math.min(minP, sig.neckline); maxP = Math.max(maxP, sig.neckline); }
      if (sig.target != null && sig.target > minP * 0.55 && sig.target < maxP * 1.45) {
        minP = Math.min(minP, sig.target);
        maxP = Math.max(maxP, sig.target);
      }
    }
    const pPad = (maxP - minP) * 0.09 || 0.1;
    minP -= pPad;
    maxP += pPad;
    const toY = (p) => mainTop + mainH - ((p - minP) / (maxP - minP)) * mainH;

    // Grid & Price Axis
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
      ctx.fillText(fmtRawPrice(val), cssW - padR + 5, y + 4);
    }

    // MA Overlays (subtle)
    drawLineSeries(ctx, series.sma20, start, end, toX, toY, "rgba(37, 99, 235, 0.55)", 1.1);
    drawLineSeries(ctx, series.sma50, start, end, toX, toY, "rgba(217, 119, 6, 0.5)", 1.1);
    drawLineSeries(ctx, series.sma200, start, end, toX, toY, "rgba(124, 58, 237, 0.55)", 1.2);

    // Horizontal Neckline / Invalidation / Target
    const drawHLine = (val, color, label, dash) => {
      if (val == null || val < minP || val > maxP) return;
      const y = toY(val);
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.25;
      ctx.setLineDash(dash);
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(cssW - padR, y);
      ctx.stroke();
      ctx.fillStyle = color;
      ctx.font = "bold 10px -apple-system, BlinkMacSystemFont, sans-serif";
      ctx.fillText(label, padL + 4, y - 3);
      ctx.restore();
    };
    if (sig) {
      drawHLine(sig.neckline, "#d97706", `頸線 ${fmtRawPrice(sig.neckline)}`, [6, 4]);
      drawHLine(sig.invalidation, "#dc2626", `失效 ${fmtRawPrice(sig.invalidation)}`, [3, 3]);
      drawHLine(sig.target, "#0d9488", `目標 ${fmtRawPrice(sig.target)}`, [4, 4]);
    }

    // Candlesticks
    for (let i = start; i <= end; i += 1) {
      const [, o, h, l, c] = bars[i];
      const x = toX(i);
      const isUp = c >= o;
      const color = isUp ? "#15803d" : "#b91c1c";
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x, toY(h));
      ctx.lineTo(x, toY(l));
      ctx.stroke();
      const yo = toY(o);
      const yc = toY(c);
      ctx.fillStyle = color;
      ctx.fillRect(x - candleW / 2, Math.min(yo, yc), candleW, Math.max(1.5, Math.abs(yc - yo)));
    }

    // Panel 2: Wilder RSI (0..100)
    ctx.strokeStyle = "#cbd5e1";
    ctx.beginPath();
    ctx.moveTo(padL, rsiTop - 7);
    ctx.lineTo(cssW - padR, rsiTop - 7);
    ctx.stroke();

    const toRsiY = (v) => rsiTop + rsiH - (Math.max(0, Math.min(100, v)) / 100) * rsiH;
    // Shaded OB/OS zones
    ctx.fillStyle = "rgba(185, 28, 28, 0.06)";
    ctx.fillRect(padL, toRsiY(100), plotW, toRsiY(70) - toRsiY(100));
    ctx.fillStyle = "rgba(21, 128, 61, 0.06)";
    ctx.fillRect(padL, toRsiY(30), plotW, toRsiY(0) - toRsiY(30));

    ctx.font = "10.5px -apple-system, BlinkMacSystemFont, sans-serif";
    for (const lvl of [30, 50, 70]) {
      const y = toRsiY(lvl);
      ctx.save();
      ctx.strokeStyle = lvl === 50 ? "#e2e8f0" : "rgba(100,116,139,0.45)";
      if (lvl !== 50) ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(cssW - padR, y);
      ctx.stroke();
      ctx.restore();
      ctx.fillStyle = "#64748b";
      ctx.fillText(String(lvl), cssW - padR + 5, y + 3.5);
    }
    drawLineSeries(ctx, series.rsi, start, end, toX, toRsiY, "#0f4c81", 1.5);
    ctx.fillStyle = "#0f4c81";
    ctx.font = "bold 10.5px -apple-system, BlinkMacSystemFont, sans-serif";
    ctx.fillText(`RSI(${d.rsiPeriod})`, padL + 4, rsiTop + 11);

    // Draw BOLD ① → ② → ③ Divergence Trendlines & Numbered Markers on BOTH Price & RSI Panels
    if (sig && sig.pivots && sig.pivots.length >= 2) {
      const isTop = sig.direction === "bearish";
      const lineColor = isTop ? "#dc2626" : "#15803d";
      const pts = [];
      for (let m = 0; m < sig.pivots.length; m += 1) {
        const pv = sig.pivots[m];
        const bi = dateIdxMap.get(pv.date);
        if (bi != null && bi >= start && bi <= end) {
          pts.push({
            idx: bi,
            x: toX(bi),
            py: toY(pv.price),
            ry: toRsiY(pv.rsi),
            label: ["①", "②", "③"][m] || String(m + 1),
            pVal: pv.price,
            rVal: pv.rsi,
          });
        }
      }
      if (pts.length >= 2) {
        // Price connecting trendline
        ctx.save();
        ctx.strokeStyle = lineColor;
        ctx.lineWidth = 2.6;
        ctx.beginPath();
        ctx.moveTo(pts[0].x, pts[0].py);
        for (let m = 1; m < pts.length; m += 1) ctx.lineTo(pts[m].x, pts[m].py);
        ctx.stroke();

        // RSI connecting divergent trendline
        ctx.beginPath();
        ctx.moveTo(pts[0].x, pts[0].ry);
        for (let m = 1; m < pts.length; m += 1) ctx.lineTo(pts[m].x, pts[m].ry);
        ctx.stroke();

        // Vertical faint guides & numbered badges
        for (const pt of pts) {
          ctx.save();
          ctx.strokeStyle = isTop ? "rgba(220,38,38,0.22)" : "rgba(21,128,61,0.22)";
          ctx.lineWidth = 1;
          ctx.setLineDash([3, 3]);
          ctx.beginPath();
          ctx.moveTo(pt.x, pt.py);
          ctx.lineTo(pt.x, pt.ry);
          ctx.stroke();
          ctx.restore();

          // Price marker circle + number
          ctx.fillStyle = lineColor;
          ctx.beginPath();
          ctx.arc(pt.x, pt.py, 5.2, 0, Math.PI * 2);
          ctx.fill();
          ctx.strokeStyle = "#ffffff";
          ctx.lineWidth = 1.5;
          ctx.stroke();

          ctx.fillStyle = lineColor;
          ctx.font = "bold 11.5px -apple-system, BlinkMacSystemFont, sans-serif";
          ctx.textAlign = "center";
          ctx.fillText(`${pt.label} ${fmtRawPrice(pt.pVal)}`, pt.x, isTop ? pt.py - 10 : pt.py + 18);

          // RSI marker circle + number
          ctx.beginPath();
          ctx.arc(pt.x, pt.ry, 4.6, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
          ctx.fillText(`${pt.label} ${pt.rVal.toFixed(1)}`, pt.x, isTop ? Math.max(rsiTop + 12, pt.ry - 9) : Math.min(rsiTop + rsiH - 3, pt.ry + 15));
        }
        ctx.restore();
      }
      ctx.textAlign = "left";
    }

    // Panel 3: MACD (12,26,9)
    ctx.strokeStyle = "#cbd5e1";
    ctx.beginPath();
    ctx.moveTo(padL, macdTop - 7);
    ctx.lineTo(cssW - padR, macdTop - 7);
    ctx.stroke();

    let maxAbs = 0.01;
    for (let i = start; i <= end; i += 1) {
      if (series.macd.dif[i] != null) maxAbs = Math.max(maxAbs, Math.abs(series.macd.dif[i]));
      if (series.macd.dea[i] != null) maxAbs = Math.max(maxAbs, Math.abs(series.macd.dea[i]));
      if (series.macd.hist[i] != null) maxAbs = Math.max(maxAbs, Math.abs(series.macd.hist[i]));
    }
    const toMacdY = (v) => macdTop + macdH / 2 - (v / (maxAbs * 1.15)) * (macdH / 2);
    const y0 = toMacdY(0);
    ctx.strokeStyle = "#cbd5e1";
    ctx.beginPath();
    ctx.moveTo(padL, y0);
    ctx.lineTo(cssW - padR, y0);
    ctx.stroke();
    for (let i = start; i <= end; i += 1) {
      const hv = series.macd.hist[i];
      if (hv == null) continue;
      const x = toX(i);
      const yh = toMacdY(hv);
      ctx.fillStyle = hv >= 0 ? "rgba(21, 128, 61, 0.55)" : "rgba(185, 28, 28, 0.55)";
      ctx.fillRect(x - candleW / 2, Math.min(y0, yh), candleW, Math.max(1, Math.abs(yh - y0)));
    }
    drawLineSeries(ctx, series.macd.dif, start, end, toX, toMacdY, "#0f4c81", 1.25);
    drawLineSeries(ctx, series.macd.dea, start, end, toX, toMacdY, "#d97706", 1.25);
    ctx.fillStyle = "#64748b";
    ctx.font = "bold 10px -apple-system, BlinkMacSystemFont, sans-serif";
    ctx.fillText("MACD", cssW - padR + 5, macdTop + 10);

    // Date ticks
    ctx.fillStyle = "#64748b";
    ctx.textAlign = "center";
    ctx.font = "10.5px -apple-system, BlinkMacSystemFont, sans-serif";
    const ticks = Math.min(6, count);
    for (let t = 0; t < ticks; t += 1) {
      const idx = start + Math.round((t / Math.max(ticks - 1, 1)) * (count - 1));
      ctx.fillText(bars[idx][0].slice(2), toX(idx), cssH - 6);
    }

    // Crosshair across all 3 panels
    if (d.hoverIdx >= start && d.hoverIdx <= end) {
      const x = toX(d.hoverIdx);
      ctx.save();
      ctx.strokeStyle = "rgba(15, 23, 42, 0.35)";
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(x, mainTop);
      ctx.lineTo(x, macdTop + macdH);
      ctx.stroke();
      ctx.restore();
    }
  }

  function recomputeDialogView(forceEngine = false) {
    const d = state.dialog;
    if (!d.rawDailyBars || !d.rawDailyBars.length) return;
    const base = d.baseSignal;
    const defRsi = base ? (base.rsiPeriod || 14) : 14;
    const defWin = (base && Array.isArray(base.pivotWindow) && base.pivotWindow[0]) || (d.tf === "week" ? 2 : 3);
    const defSpread = defRsi <= 9 ? 6.5 : 5.5;
    const isDefault =
      d.rsiPeriod === defRsi &&
      d.pivotWindow === defWin &&
      d.minRsiSpread === defSpread &&
      d.antiChase === true &&
      !forceEngine &&
      base &&
      base.tf === d.tf;

    const res = window.RsiDivergenceEngine.analyzeBars(d.rawDailyBars, {
      tf: d.tf,
      rsiPeriod: d.rsiPeriod,
      pivotWindow: d.pivotWindow,
      minRsiSpread: d.minRsiSpread,
      avgTo20M: d.avgTo20M,
      antiChase: d.antiChase,
    });
    d.bars = res.bars;
    d.series = { rsi: res.rsi, macd: res.macd, sma20: res.sma20, sma50: res.sma50, sma200: res.sma200 };

    if (isDefault && base) {
      d.activeSignal = base;
    } else {
      const candTop = res.top;
      const candBot = res.bottom;
      if (base && base.direction === "bearish" && candTop) d.activeSignal = candTop;
      else if (base && base.direction === "bullish" && candBot) d.activeSignal = candBot;
      else if (candTop && candBot) d.activeSignal = candTop.divScore >= candBot.divScore ? candTop : candBot;
      else d.activeSignal = candTop || candBot || null;
    }

    d.hoverIdx = -1;
    updateDialogSub();
    renderDialogDiagnostics();
    updateHud(d.bars.length - 1);
    requestAnimationFrame(drawChart);
  }

  async function ensureLive400(code) {
    if (state.liveBarsCache.has(code)) return state.liveBarsCache.get(code);
    els.btnLoadLive.disabled = true;
    els.btnLoadLive.textContent = "載入中…";
    els.dlgLiveBadge.textContent = `正在連線騰訊前復權 400 日 K 線…`;
    try {
      const bars = await window.RsiDivergenceEngine.fetchHkLiveKlines(code, 400);
      state.liveBarsCache.set(code, bars);
      els.btnLoadLive.textContent = "已載入 400 日即時";
      els.dlgLiveBadge.textContent = `已載入 ${bars.length} 根即時前復權 K 線`;
      return bars;
    } catch (err) {
      els.btnLoadLive.disabled = false;
      els.btnLoadLive.textContent = "重試載入即時 K 線";
      els.dlgLiveBadge.textContent = `即時 K 線載入失敗：${err.message || "網路錯誤"}`;
      return null;
    }
  }

  async function openSignalDialog(sig) {
    const d = state.dialog;
    d.code = sig.code;
    d.name = sig.name;
    d.modelLink = sig.modelLink;
    d.shortSell = sig.shortSell;
    d.avgTo20M = sig.avgTo20M || 0;
    d.mcapYi = sig.mcapYi;
    d.baseSignal = sig;
    d.activeSignal = sig;
    d.tf = sig.tf || "day";
    d.rsiPeriod = sig.rsiPeriod || 14;
    d.pivotWindow = (Array.isArray(sig.pivotWindow) && sig.pivotWindow[0]) || (d.tf === "week" ? 2 : 3);
    d.minRsiSpread = d.rsiPeriod <= 9 ? 6.5 : 5.5;
    d.antiChase = true;
    els.dlgRsiPeriod.value = String(d.rsiPeriod);
    els.dlgPivotWin.value = String(d.pivotWindow);
    els.dlgMinSpread.value = String(d.minRsiSpread);
    els.dlgAntiChase.value = "strict";
    syncDlgTfBtns();
    els.dlgTvLink.href = tvUrl(sig.code);
    els.dlgModelLink.hidden = !sig.modelLink;
    if (sig.modelLink) els.dlgModelLink.href = sig.modelLink;

    els.btnLoadLive.disabled = false;
    els.btnLoadLive.textContent = state.liveBarsCache.has(sig.code) ? "已載入 400 日即時" : "載入 400 日即時 K 線";
    els.dlgLiveBadge.textContent = "快照模式（可切換參數 / 歷史回看或載入 400 日即時）";

    // Use cached live bars if available, else embedded daily bars, else fetch live
    if (state.liveBarsCache.has(sig.code)) {
      d.rawDailyBars = state.liveBarsCache.get(sig.code);
      els.dialog.showModal();
      recomputeDialogView(false);
    } else if (sig.tf === "day" && Array.isArray(sig.ohlcv) && sig.ohlcv.length >= 60) {
      d.rawDailyBars = sig.ohlcv;
      els.dialog.showModal();
      recomputeDialogView(false);
    } else if (sig.tf === "week" && Array.isArray(sig.ohlcv) && sig.ohlcv.length >= 30) {
      // Display embedded weekly immediately, fetch 400D on demand when switching to day/params
      d.rawDailyBars = null;
      const wCloses = sig.ohlcv.map((b) => b[4]);
      d.bars = sig.ohlcv;
      d.series = {
        rsi: window.RsiDivergenceEngine.calcRsi(wCloses, d.rsiPeriod),
        macd: window.RsiDivergenceEngine.calcMacd(wCloses),
        sma20: window.RsiDivergenceEngine.calcSma(wCloses, 20),
        sma50: window.RsiDivergenceEngine.calcSma(wCloses, 50),
        sma200: window.RsiDivergenceEngine.calcSma(wCloses, 200),
      };
      updateDialogSub();
      renderDialogDiagnostics();
      updateHud(d.bars.length - 1);
      els.dialog.showModal();
      requestAnimationFrame(drawChart);
    } else {
      d.rawDailyBars = null;
      d.bars = [];
      els.dlgTitle.textContent = `${sig.code}.HK ${sig.name}`;
      els.dlgSub.textContent = "正在載入 400 日即時前復權 K 線…";
      els.dlgDiagGrid.innerHTML = "";
      els.dialog.showModal();
      const bars = await ensureLive400(sig.code);
      if (bars) {
        d.rawDailyBars = bars;
        recomputeDialogView(true);
      }
    }
  }

  async function openMainboardDialog(code) {
    const row = state.mbRows.find((r) => r.code === code);
    if (!row) return;
    const matchedSig = state.signals.find((s) => s.code === code && s.pattern.startsWith("triple_")) || null;
    if (matchedSig) {
      openSignalDialog(matchedSig);
      return;
    }
    const d = state.dialog;
    d.code = row.code;
    d.name = row.name;
    d.modelLink = row.modelLink || null;
    d.shortSell = Boolean(row.shortSell);
    d.avgTo20M = row.avgTo20M || 0;
    d.mcapYi = row.mcapYi;
    d.baseSignal = null;
    d.activeSignal = null;
    d.tf = "day";
    d.rsiPeriod = 14;
    d.pivotWindow = 3;
    d.minRsiSpread = 5.5;
    d.antiChase = true;
    els.dlgRsiPeriod.value = "14";
    els.dlgPivotWin.value = "3";
    els.dlgMinSpread.value = "5.5";
    els.dlgAntiChase.value = "strict";
    syncDlgTfBtns();
    els.dlgTvLink.href = tvUrl(row.code);
    els.dlgModelLink.hidden = !row.modelLink;
    if (row.modelLink) els.dlgModelLink.href = row.modelLink;
    els.dlgTitle.textContent = `${row.code}.HK ${row.name}`;
    els.dlgSub.textContent = "正在即時拉取 400 日前復權 K 線並執行 v2 三頂／三底背馳偵測…";
    els.dlgDiagGrid.innerHTML = "";
    els.dialog.showModal();
    const bars = await ensureLive400(row.code);
    if (bars) {
      d.rawDailyBars = bars;
      recomputeDialogView(true);
    }
  }

  els.btnLoadLive.addEventListener("click", async () => {
    if (!state.dialog.code) return;
    const bars = await ensureLive400(state.dialog.code);
    if (bars) {
      state.dialog.rawDailyBars = bars;
      recomputeDialogView(true);
    }
  });

  // Dialog parameter changes
  for (const sel of [els.dlgRsiPeriod, els.dlgPivotWin, els.dlgMinSpread, els.dlgAntiChase]) {
    sel.addEventListener("change", async () => {
      const prevRsi = state.dialog.rsiPeriod;
      const nextRsi = parseInt(els.dlgRsiPeriod.value, 10) || 14;
      state.dialog.rsiPeriod = nextRsi;
      state.dialog.pivotWindow = parseInt(els.dlgPivotWin.value, 10) || (state.dialog.tf === "week" ? 2 : 3);
      if (sel === els.dlgRsiPeriod && nextRsi !== prevRsi) {
        if (state.dialog.minRsiSpread === 5.5 && nextRsi <= 9) {
          state.dialog.minRsiSpread = 6.5;
          els.dlgMinSpread.value = "6.5";
        } else if (state.dialog.minRsiSpread === 6.5 && nextRsi >= 14) {
          state.dialog.minRsiSpread = 5.5;
          els.dlgMinSpread.value = "5.5";
        }
      } else {
        state.dialog.minRsiSpread = parseFloat(els.dlgMinSpread.value) || (nextRsi <= 9 ? 6.5 : 5.5);
      }
      state.dialog.antiChase = els.dlgAntiChase.value !== "history";
      if (!state.dialog.rawDailyBars && state.dialog.code) {
        const bars = await ensureLive400(state.dialog.code);
        if (bars) state.dialog.rawDailyBars = bars;
      }
      recomputeDialogView(true);
    });
  }

  document.addEventListener("click", async (e) => {
    const sigBtn = e.target.closest("[data-open-sig]");
    if (sigBtn) {
      const [code, pattern, tf] = sigBtn.dataset.openSig.split("|");
      const found = state.signals.find((s) => s.code === code && s.pattern === pattern && s.tf === tf);
      if (found) openSignalDialog(found);
      return;
    }
    const mbBtn = e.target.closest("[data-open-mb]");
    if (mbBtn) {
      openMainboardDialog(mbBtn.dataset.openMb);
      return;
    }
    const tfBtn = e.target.closest("[data-tf]");
    if (tfBtn && els.dialog.open) {
      state.dialog.tf = tfBtn.dataset.tf;
      state.dialog.pivotWindow = state.dialog.tf === "week" ? 2 : 3;
      els.dlgPivotWin.value = String(state.dialog.pivotWindow);
      syncDlgTfBtns();
      if (!state.dialog.rawDailyBars && state.dialog.code) {
        const bars = await ensureLive400(state.dialog.code);
        if (bars) state.dialog.rawDailyBars = bars;
      }
      recomputeDialogView(false);
    }
  });

  els.canvas.addEventListener("pointermove", (e) => {
    const lay = state.dialog.layout;
    if (!lay) return;
    const rect = els.canvas.getBoundingClientRect();
    const idx = lay.start + Math.floor((e.clientX - rect.left - lay.padL) / lay.stepX);
    if (idx >= lay.start && idx <= lay.end && idx !== state.dialog.hoverIdx) {
      state.dialog.hoverIdx = idx;
      updateHud(idx);
      drawChart();
    }
  });
  els.canvas.addEventListener("pointerleave", () => {
    state.dialog.hoverIdx = -1;
    updateHud(state.dialog.bars.length - 1);
    drawChart();
  });

  window.addEventListener("resize", () => {
    if (els.dialog.open) drawChart();
  });
  els.btnRefreshLive.addEventListener("click", refreshLiveQuotes);

  /* ===== Boot ===== */
  async function init() {
    try {
      const [divRes, idxRes] = await Promise.all([
        fetch("../data/hkex-rsi-divergence.json", { cache: "no-store" }),
        fetch("../data/hkex-mainboard-index.json", { cache: "no-store" }),
      ]);
      if (!divRes.ok) throw new Error(`divergence JSON HTTP ${divRes.status}`);
      if (!idxRes.ok) throw new Error(`index JSON HTTP ${idxRes.status}`);
      const [divData, idxData] = await Promise.all([divRes.json(), idxRes.json()]);

      state.updatedAtHkt = divData.updatedAtHkt || "";
      state.asOfDate = divData.asOfDate || "";
      state.listDate = divData.listDate || idxData.listDate || "";
      state.stats = divData.stats || {};
      state.dailyHistory = Array.isArray(divData.dailyHistory) ? divData.dailyHistory : [];
      state.signals = Array.isArray(divData.signals) ? divData.signals : [];

      const cols = idxData.columns || [];
      state.mbCols = cols;
      state.mbRows = (idxData.rows || []).map((arr) => {
        const obj = {};
        for (let i = 0; i < cols.length; i += 1) obj[cols[i]] = arr[i];
        obj.shortSell = Boolean(obj.shortSell);
        obj.divMask = obj.divMask || "";
        return obj;
      });

      els.universeBadge.textContent = `HKEX 主板 ${state.mbRows.length.toLocaleString()} 股`;
      renderBreadthKpis();
      renderHistory();
      updateBanner();
      applyAndRender();
      refreshLiveQuotes();
    } catch (err) {
      els.statusText.textContent = `資料載入失敗：${err.message}`;
      els.universeBadge.textContent = "載入失敗";
    }
  }

  init();
})();
