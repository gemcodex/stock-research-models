/**
 * HKEX Empirical Quant Screener Workbench Controller (1A 3-Tab Dual-Mode Upgrade)
 * Follows Modern Web Guidance for accessible tabs, native <dialog closedby="any">,
 * responsive tables, live-region announcements, and HiDPI Canvas charts.
 */
(function () {
  "use strict";

  const FAMILY_NAMES = {
    F1: "趨勢與 Minervini",
    F2: "布林擠壓／55日突破",
    F3: "極端超賣均值回歸",
    F4: "RSI／MACD 背馳",
    F5: "口袋支點與 OBV",
    F6: "週線／日線共振",
    F7: "相對恒指橫截面動能",
  };

  const PRICE_TIER_LABELS = {
    lt_1_hkd: "低於 1 港元",
    "1_to_5_hkd": "1–5 港元",
    "5_to_20_hkd": "5–20 港元",
    gte_20_hkd: "20 港元以上",
  };

  const LIQ_TIER_LABELS = {
    core_10m: "核心 ≥1,000萬",
    bt_verified_10m: "回測實證池（滯後20日 ≥1,000萬）",
    mid_2m: "中等 200–1,000萬",
    low_liq: "低流動 <200萬",
  };

  const MCAP_TIER_LABELS = {
    large_cap: "大型權重",
    mid_cap: "中型活躍",
    small_cap: "小型高波",
    unknown: "未分類",
  };

  const REGIME_LABELS = {
    bull: "牛市趨勢",
    sideways: "橫行震盪",
    bear: "熊市防守",
  };

  const PROMO_LABELS = {
    verified: "實證推薦",
    watch: "觀察級",
    ineffective: "已驗證無效",
  };

  const PROMO_RANK = { verified: 3, watch: 2, ineffective: 1 };

  const GATE_LABELS = {
    positiveNet50bps: "50 bps 淨期望值為正",
    positiveStress75bps: "75 bps 壓力測試為正",
    positiveStress100bps: "100 bps 壓力測試為正",
    profitFactorGte1_20: "盈虧比 PF ≥ 1.20",
    sampleTradesGte100: "OOS 交易樣本 ≥ 100 筆",
    distinctStocksGte20: "獨立涵蓋股數 ≥ 20 隻",
    beatsRandomNull: "跑贏隨機進場零假設",
    statSigDsrOrNw: "DSR 或 NW t 值具統計顯著性",
    highConvictionDsr: "高信心 DSR ≥ 0.95",
    stockConcentrationOk: "單一股貢獻集中度合規",
    yearConcentrationOk: "單一年份貢獻集中度合規",
  };

  const ANOMALY_LABELS = {
    extreme_dividend: "極端高派息修正",
    residual_jump_gt_35pct: "復權後殘餘跳價 >35%",
    shifted_zero_vol_exdiv: "停牌／零量偏移除息",
    shifted_zero_vol_split: "停牌／零量偏移拆合股",
    unexplained_jump_gt_35pct: "未解釋單日跳價 >35%",
    unparsed_corp_action: "未能解析企業行動文字",
  };

  const COMPARE_COLORS = ["#0f4c81", "#0d9488", "#d97706", "#7c3aed"];
  const COMPARE_DASHES = [[], [6, 3], [2, 2], [8, 3, 2, 3]];

  const collator = new Intl.Collator("zh-Hant-HK", { numeric: true, sensitivity: "base" });

  const state = {
    activeTab: "quant", // "quant" | "lab" | "legacy"
    summary: null,
    daily: null,
    stocks: [],
    regime: null,
    strategyById: new Map(),
    familyRep: new Map(), // family -> representative strategy object
    // Tab 1 filters
    selectedFamily: "ALL", // "ALL" | "ANY_TRIG" | "F1".."F7"
    selectedStrategyId: "ALL",
    priceTier: "ALL",
    search: "",
    staleMode: "all", // "all" | "hide" | "only"
    liqTier: "ALL",
    maxLotCost: 0,
    tickPctMode: "ALL",
    shortMode: "ALL",
    mcapTier: "ALL",
    sbMode: "ALL",
    divMode: "ALL",
    ruleSet: null,
    sortKey: "triggeredCount",
    sortDir: "desc",
    viewMode: "table", // "table" | "grid"
    pageSize: 50,
    page: 1,
    filtered: [],
    compareCodes: [],
    activeDrawerCode: null,
    miniBtHandle: null,
    compareHoverIdx: -1,
    compareLayout: null,
    southbound: null,
    // Tab 2 Lab state
    costBps: 50,
    labFamily: "ALL",
    labTier: "ALL",
    labSortKey: "netExpectancy",
    labSortDir: "desc",
    selectedLabStrategyId: null,
    portfolioTape: null,
    portfolioLoading: false,
    portfolioSimHandle: null,
    delistedArchive: null,
    delistedLoading: false,
    searchDebounceTimer: null,
  };

  const els = {
    mainTitle: document.getElementById("wb-main-title"),
    hkexBadge: document.getElementById("hkex-universe-badge"),
    legacyBadge: document.getElementById("universe-badge"),
    btnExportCsv: document.getElementById("btn-export-csv"),
    btnRefreshLive: document.getElementById("btn-refresh-live"),
    wbTablist: document.getElementById("wb-tablist"),
    wbCntQuant: document.getElementById("wb-cnt-quant"),
    wbCntLab: document.getElementById("wb-cnt-lab"),
    wbCntLegacy: document.getElementById("wb-cnt-legacy"),
    liveRegion: document.getElementById("hkex-live-region"),
    panelQuant: document.getElementById("panel-quant"),
    panelLab: document.getElementById("panel-lab"),
    panelLegacy: document.getElementById("panel-legacy"),
    // Tab 1
    regimeBar: document.getElementById("hkex-regime-bar"),
    southboundBar: document.getElementById("hkex-southbound-bar"),
    kpis: document.getElementById("hkex-kpis"),
    presetMeta: document.getElementById("hkex-preset-meta"),
    strategyChips: document.getElementById("hkex-strategy-chips"),
    subvariantRow: document.getElementById("hkex-subvariant-row"),
    pricePills: document.getElementById("hkex-price-pills"),
    qSearch: document.getElementById("q-search"),
    qStale: document.getElementById("q-stale"),
    qHideStaleChk: document.getElementById("q-hide-stale-chk"),
    qLiq: document.getElementById("q-liq"),
    qLotCost: document.getElementById("q-lot-cost"),
    qTickPct: document.getElementById("q-tick-pct"),
    qShort: document.getElementById("q-short"),
    qMcap: document.getElementById("q-mcap"),
    qSb: document.getElementById("q-sb"),
    qDiv: document.getElementById("q-div"),
    qReset: document.getElementById("q-reset-filters"),
    rbDetails: document.getElementById("hkex-rb-details"),
    rbBadge: document.getElementById("hkex-rb-badge"),
    rbMount: document.getElementById("hkex-rule-builder-mount"),
    qMatchSummary: document.getElementById("q-match-summary"),
    qSub1Summary: document.getElementById("q-sub1-summary"),
    qSortSelect: document.getElementById("q-sort-select"),
    qPageSize: document.getElementById("q-page-size"),
    btnViewTable: document.getElementById("btn-view-table"),
    btnViewGrid: document.getElementById("btn-view-grid"),
    qTableView: document.getElementById("q-table-view"),
    qTable: document.getElementById("q-table"),
    qTbody: document.getElementById("q-tbody"),
    qGridView: document.getElementById("q-grid-view"),
    qEmptyState: document.getElementById("q-empty-state"),
    qPagination: document.getElementById("q-pagination"),
    qFootnote: document.getElementById("hkex-quant-footnote"),
    // Compare dock & modal
    compareDock: document.getElementById("hkex-compare-dock"),
    compareDockItems: document.getElementById("hkex-compare-dock-items"),
    compareDockCnt: document.getElementById("hkex-compare-dock-cnt"),
    btnClearCompare: document.getElementById("btn-clear-compare"),
    btnOpenCompare: document.getElementById("btn-open-compare"),
    compareDialog: document.getElementById("hkex-compare-dialog"),
    compareLegend: document.getElementById("hkex-compare-legend"),
    compareHud: document.getElementById("hkex-compare-hud"),
    compareCanvas: document.getElementById("hkex-compare-canvas"),
    compareTbody: document.getElementById("hkex-compare-tbody"),
    // Drawer modal
    drawerDialog: document.getElementById("hkex-drawer-dialog"),
    drawerTitle: document.getElementById("drawer-title"),
    drawerSub: document.getElementById("drawer-sub"),
    drawerBtnCompare: document.getElementById("drawer-btn-compare"),
    drawerBadges: document.getElementById("drawer-shield-badges"),
    drawerTradeMount: document.getElementById("drawer-trade-card-mount"),
    drawerBtMount: document.getElementById("drawer-mini-backtest-mount"),
    // Tab 2 Lab
    labMetaSub: document.getElementById("lab-meta-sub"),
    labSurvivorship: document.getElementById("lab-survivorship-banner"),
    labBaselines: document.getElementById("lab-baselines"),
    labRiskSignals: document.getElementById("lab-risk-signals"),
    labPortfolioPanel: document.getElementById("lab-portfolio-panel"),
    labCostIndicator: document.getElementById("lab-cost-indicator"),
    labFamilyPills: document.getElementById("lab-family-pills"),
    labTierFilter: document.getElementById("lab-tier-filter"),
    labTable: document.getElementById("lab-table"),
    labTbody: document.getElementById("lab-tbody"),
    labDetailPanel: document.getElementById("lab-detail-panel"),
    labAnomalyPanel: document.getElementById("lab-anomaly-panel"),
    labDelistedPanel: document.getElementById("lab-delisted-panel"),
  };

  /* ===== Formatting & Safety Helpers (ZERO literal dollar signs!) ===== */
  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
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

  function isFiniteNum(v) {
    return typeof v === "number" && Number.isFinite(v);
  }

  function fmtHkdPrice(price) {
    if (!isFiniteNum(price)) return "—";
    if (window.HKEXTradeCard && typeof window.HKEXTradeCard.formatHkdPrice === "function") {
      return String(window.HKEXTradeCard.formatHkdPrice(price));
    }
    const absP = Math.abs(price);
    const dec = absP < 1 ? 4 : (absP <= 10 ? 3 : 2);
    return `${price.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec })} 港元`;
  }

  function fmtHkdRawNum(price) {
    if (!isFiniteNum(price)) return "—";
    const absP = Math.abs(price);
    const dec = absP < 1 ? 4 : (absP <= 10 ? 3 : 2);
    return price.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  }

  function fmtNum(val, dec = 2, suffix = "") {
    if (!isFiniteNum(val)) return "—";
    return `${val.toFixed(dec)}${suffix}`;
  }

  function fmtPctFromRatio(ratio, dec = 2, signed = true) {
    if (!isFiniteNum(ratio)) return "—";
    const pct = ratio * 100;
    const prefix = signed && pct > 0 ? "+" : "";
    return `${prefix}${pct.toFixed(dec)}%`;
  }

  function fmtPctDirect(pctVal, dec = 2, signed = true) {
    if (!isFiniteNum(pctVal)) return "—";
    const prefix = signed && pctVal > 0 ? "+" : "";
    return `${prefix}${pctVal.toFixed(dec)}%`;
  }

  function fmtInt(val) {
    if (!isFiniteNum(val)) return "—";
    return Math.round(val).toLocaleString("en-US");
  }

  function fmtTurnoverM(avgTo20M, avgTurnover20dHkd) {
    const m = isFiniteNum(avgTo20M)
      ? avgTo20M
      : isFiniteNum(avgTurnover20dHkd)
        ? avgTurnover20dHkd / 1e6
        : null;
    if (!isFiniteNum(m)) return "—";
    if (m >= 1000) return `${(m / 100).toFixed(2)} 億`;
    if (m >= 100) return `${m.toFixed(0)}M`;
    if (m >= 10) return `${m.toFixed(1)}M`;
    return `${m.toFixed(2)}M`;
  }

  function fmtLotCost(cost) {
    if (!isFiniteNum(cost)) return "—";
    if (cost >= 10000) return `${Math.round(cost).toLocaleString("en-US")} 港元`;
    return `${cost.toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 0 })} 港元`;
  }

  function announce(msg) {
    if (!els.liveRegion) return;
    els.liveRegion.textContent = "";
    requestAnimationFrame(() => {
      els.liveRegion.textContent = msg;
    });
  }

  function cleanCsvNum(v, dec = 4) {
    if (!isFiniteNum(v)) return "";
    return Number(v.toFixed(dec));
  }

  function csvCell(val) {
    if (val === null || val === undefined) return "";
    const str = String(val);
    if (str === "NaN" || str === "undefined" || str === "Infinity" || str === "-Infinity") return "";
    if (/[",\n\r]/.test(str)) return `"${str.replace(/"/g, '""')}"`;
    return str;
  }

  function triggerDownload(filename, csvText) {
    const bom = "\uFEFF";
    const blob = new Blob([bom + csvText], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function promoIcon(status) {
    if (status === "verified") return "✓";
    if (status === "watch") return "◔";
    return "✕";
  }

  function renderPromoBadge(status, labelOverride) {
    const st = status === "verified" || status === "watch" ? status : "ineffective";
    const lbl = labelOverride || PROMO_LABELS[st] || st;
    return `<span class="q-tier-badge ${st}">${promoIcon(st)} ${esc(lbl)}</span>`;
  }

  function getStockByCode(code) {
    return state.stocks.find((s) => s.code === code) || null;
  }

  function getMetricsForCost(metricsObj, bps) {
    if (!metricsObj) return {};
    const byBps = metricsObj.byCostBps;
    if (byBps && byBps[String(bps)]) {
      return byBps[String(bps)];
    }
    return metricsObj;
  }

  function getRuleCount(ruleSet) {
    if (!ruleSet) return 0;
    function walk(node) {
      if (!node || typeof node !== "object") return 0;
      if (Array.isArray(node.rules)) {
        return node.rules.reduce((acc, item) => acc + walk(item), 0);
      }
      if (Array.isArray(node.conditions)) {
        return node.conditions.reduce((acc, item) => acc + walk(item), 0);
      }
      if (Array.isArray(node.children)) {
        return node.children.reduce((acc, item) => acc + walk(item), 0);
      }
      if (node.field) return 1;
      return 0;
    }
    return walk(ruleSet);
  }

  function normalizeStockArrays(s) {
    return {
      trigStrats: Array.isArray(s.triggeredStrategies) ? s.triggeredStrategies : [],
      trigFams: Array.isArray(s.triggeredFamilies) ? s.triggeredFamilies : [],
      spark: Array.isArray(s.sparkline60d) ? s.sparkline60d.filter(isFiniteNum) : [],
    };
  }

  function formatRsiDivSignal(sig) {
    if (!sig) return "";
    if (typeof sig === "string") return sig;
    if (typeof sig !== "object") return String(sig);
    const tfMap = { day: "日線", week: "週線", month: "月線" };
    const patMap = {
      double_bottom: "雙底",
      triple_bottom: "三底",
      double_top: "雙頂",
      triple_top: "三頂",
      bottom: "底背馳",
      top: "頂背馳",
    };
    const stMap = { confirmed: "確認", forming: "醞釀", invalidated: "失效" };
    const tf = tfMap[sig.tf] || sig.tf || "";
    const pat = patMap[sig.pattern] || sig.pattern || (sig.direction === "bearish" ? "頂背馳" : sig.direction === "bullish" ? "底背馳" : "");
    const st = stMap[sig.status] || sig.status || "";
    const gr = sig.grade ? `(${sig.grade})` : "";
    const sc = isFiniteNum(sig.divScore) ? ` ${Math.round(sig.divScore)}分` : "";
    return `${tf}${pat}${st ? `·${st}` : ""}${gr}${sc}`.trim();
  }

  /* ===== Inline SVG 60D Sparkline ===== */
  function buildSparklineSvg(values, large = false) {
    const arr = Array.isArray(values) ? values.filter(isFiniteNum) : [];
    const w = large ? 240 : 96;
    const h = large ? 56 : 28;
    const pad = large ? 4 : 2;
    if (arr.length < 2) {
      return `<svg class="${large ? "q-card-spark-svg" : "q-spark-svg"}" viewBox="0 0 ${w} ${h}" role="img" aria-label="60日走勢數據不足"><line x1="2" y1="${h / 2}" x2="${w - 2}" y2="${h / 2}" stroke="#cbd5e1" stroke-width="1.5" stroke-dasharray="3,3"/></svg>`;
    }
    const minV = Math.min(...arr);
    const maxV = Math.max(...arr);
    const span = maxV - minV || Math.max(Math.abs(maxV) * 0.01, 0.0001);
    const first = arr[0];
    const last = arr[arr.length - 1];
    const isUp = last >= first;
    const stroke = isUp ? "#15803d" : "#b91c1c";
    const fill = isUp ? "rgba(21,128,61,0.12)" : "rgba(185,28,28,0.12)";
    const pts = arr.map((v, idx) => {
      const x = pad + (idx / Math.max(arr.length - 1, 1)) * (w - pad * 2);
      const y = pad + (h - pad * 2) - ((v - minV) / span) * (h - pad * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    const chgPct = first > 0 ? ((last - first) / first) * 100 : 0;
    const areaPts = `${pad},${h - pad} ${pts.join(" ")} ${w - pad},${h - pad}`;
    const lastPair = pts[pts.length - 1].split(",");
    return `<svg class="${large ? "q-card-spark-svg" : "q-spark-svg"}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="60日走勢 ${chgPct >= 0 ? "上升" : "下跌"} ${Math.abs(chgPct).toFixed(1)}%">
      <polygon points="${areaPts}" fill="${fill}" />
      <polyline points="${pts.join(" ")}" fill="none" stroke="${stroke}" stroke-width="${large ? 1.8 : 1.5}" stroke-linejoin="round" stroke-linecap="round" />
      <circle cx="${lastPair[0]}" cy="${lastPair[1]}" r="${large ? 2.6 : 2}" fill="${stroke}" />
    </svg>`;
  }

  /* ===== 6-Layer Trap Shield Badges Builder ===== */
  function buildTrapBadges(s, limit = 6) {
    const badges = [];
    const { trigStrats } = normalizeStockArrays(s);
    if (s.isStale) {
      const d = isFiniteNum(s.staleDays) ? ` ${s.staleDays}日` : "";
      badges.push(`<span class="stag stale" title="最後成交落後大市或長期零成交">停牌/陳舊${esc(d)}</span>`);
    }
    if (trigStrats.length > 0 && s.backtestVerifiedLiquidity === false) {
      badges.push(`<span class="stag unverified" title="今日有策略觸發，但滯後20日均額低於1,000萬港元回測實證門檻（僅供探索參考）">低流動未驗證</span>`);
    }
    if (s.priceTier === "lt_1_hkd" || (isFiniteNum(s.rawClose) && s.rawClose < 1)) {
      badges.push(`<span class="stag sub1" title="2A 修訂全量保留低於 1 港元股份">低於1元</span>`);
    }
    if (s.liquidityTier === "low_liq") {
      badges.push(`<span class="stag lowliq" title="20日均成交額低於 200 萬港元">低流動</span>`);
    }
    if (isFiniteNum(s.tickSizePct) && s.tickSizePct >= 1.5) {
      badges.push(`<span class="stag hightick" title="單格價差佔比高於 1.5%，留意滑價">價差${s.tickSizePct.toFixed(1)}%</span>`);
    }
    if (s.shortSell) {
      badges.push(`<span class="stag short" title="港交所指定可賣空證券">可賣空</span>`);
    }
    if (s.sbEligible) {
      badges.push(`<span class="stag sb" title="港股通（南向）合資格名單">港股通</span>`);
    }
    if (s.topDivWarning) {
      const gr = s.rsiDivGrade ? `(${s.rsiDivGrade})` : "";
      badges.push(`<span class="stag topdiv" title="rsi-divergence v2 頂背馳避雷警報">頂背馳警告${esc(gr)}</span>`);
    } else if (s.bottomDivSignal) {
      const gr = s.rsiDivGrade ? `(${s.rsiDivGrade})` : "";
      badges.push(`<span class="stag botdiv" title="rsi-divergence v2 底背馳訊號">底背馳${esc(gr)}</span>`);
    }
    if (s.antiChaseFlag) {
      badges.push(`<span class="stag warn" title="現價偏離觸發點逾 1.5×ATR，防追高警戒">勿追高</span>`);
    }
    if (safeModelHref(s.modelLink)) {
      badges.push(`<span class="stag model" title="站內已有專屬 DCF 估值模型">估值模型</span>`);
    }
    return badges.slice(0, limit).join("");
  }

  /* ===== Workbench 3-Tab Switcher (MWG tabs pattern) ===== */
  function switchTab(tabKey, shouldFocus = false) {
    const valid = tabKey === "lab" || tabKey === "legacy" ? tabKey : "quant";
    state.activeTab = valid;

    const tabs = Array.from(els.wbTablist.querySelectorAll('[role="tab"]'));
    for (const btn of tabs) {
      const active = btn.dataset.wbTab === valid;
      btn.setAttribute("aria-selected", active ? "true" : "false");
      btn.tabIndex = active ? 0 : -1;
      if (active) {
        if (shouldFocus) btn.focus();
        btn.scrollIntoView({ block: "nearest", inline: "nearest" });
      }
    }

    els.panelQuant.hidden = valid !== "quant";
    els.panelLab.hidden = valid !== "lab";
    els.panelLegacy.hidden = valid !== "legacy";

    // Toggle topbar contextual controls without touching legacy DOM nodes
    els.hkexBadge.hidden = valid === "legacy";
    els.legacyBadge.hidden = valid !== "legacy";
    els.btnRefreshLive.hidden = valid !== "legacy";

    if (valid === "quant") {
      els.mainTitle.textContent = "港股實證量化篩選工作台";
      els.btnExportCsv.textContent = "匯出港股篩選 CSV";
      document.title = "港股實證量化篩選工作台｜策略回測實驗室・多市場技術篩選";
      updateCompareDock();
    } else if (valid === "lab") {
      els.mainTitle.textContent = "港股策略回測實驗室";
      els.btnExportCsv.textContent = "匯出回測排行 CSV";
      document.title = "策略回測實驗室｜港股 8 年 F1–F7 實證統計";
      els.compareDock.hidden = true;
      loadLabExtras();
      if (state.portfolioSimHandle && typeof state.portfolioSimHandle.redraw === "function") {
        requestAnimationFrame(() => state.portfolioSimHandle.redraw());
      }
    } else {
      els.mainTitle.textContent = "多市場股票技術分析篩選器";
      els.btnExportCsv.textContent = "匯出篩選 CSV";
      document.title = "多市場股票技術分析篩選器｜6 大市場 184 股估值池";
      els.compareDock.hidden = true;
    }

    announce(`已切換至「${valid === "quant" ? "港股實證量化篩選" : valid === "lab" ? "策略回測實驗室" : "6 大市場 184 股估值池"}」`);
  }

  function bindWorkbenchTabs() {
    els.wbTablist.addEventListener("click", (e) => {
      const btn = e.target.closest('[role="tab"]');
      if (btn && btn.dataset.wbTab) {
        switchTab(btn.dataset.wbTab, false);
      }
    });

    els.wbTablist.addEventListener("keydown", (e) => {
      const tabs = Array.from(els.wbTablist.querySelectorAll('[role="tab"]'));
      const cur = tabs.indexOf(document.activeElement);
      if (cur < 0) return;
      let next = -1;
      if (e.key === "ArrowRight") next = (cur + 1) % tabs.length;
      else if (e.key === "ArrowLeft") next = (cur - 1 + tabs.length) % tabs.length;
      else if (e.key === "Home") next = 0;
      else if (e.key === "End") next = tabs.length - 1;
      if (next >= 0) {
        e.preventDefault();
        switchTab(tabs[next].dataset.wbTab, true);
      }
    });
  }

  /* ===== Capture-Phase CSV Export Interceptor ===== */
  function exportQuantCsv() {
    const headers = [
      "代號", "名稱", "分類", "資料日", "收市價_HKD", "1日升跌%", "20日升跌%",
      "價格分層", "20日均額_百萬港元", "流動性分層", "每手股數", "一手成本_HKD",
      "最小價差_HKD", "價差%", "可賣空", "港股通", "南向持股%", "南向1D淨流入_百萬港元",
      "南向5D淨流入_百萬港元", "十大活躍淨買賣_百萬港元", "市值_億港元", "規模分層",
      "PE", "PB", "股息率%", "停牌陳舊", "陳舊日數",
      "RSI6", "RSI14", "週線RSI14", "EMA10", "EMA20", "SMA50", "SMA200", "ATR14",
      "60D相對恒指%", "量比20日", "觸發策略", "背馳訊號", "頂背馳警告", "底背馳訊號",
      "建議入場_HKD", "ATR止損_HKD", "目標1R", "目標2R", "目標3R", "防追高警示",
    ];
    const rows = state.filtered.map((s) => {
      const { trigStrats } = normalizeStockArrays(s);
      const t = Array.isArray(s.targets1to3R) ? s.targets1to3R : [];
      const priceDec = isFiniteNum(s.rawClose) ? (s.rawClose < 1 ? 4 : (s.rawClose <= 10 ? 3 : 2)) : 2;
      return [
        s.code,
        s.name,
        s.category,
        s.asOfDate,
        cleanCsvNum(s.rawClose, priceDec),
        cleanCsvNum(s.chg1dPct, 2),
        cleanCsvNum(s.chg20dPct, 2),
        PRICE_TIER_LABELS[s.priceTier] || s.priceTier || "",
        cleanCsvNum(s.avgTo20M, 3),
        LIQ_TIER_LABELS[s.liquidityTier] || s.liquidityTier || "",
        isFiniteNum(s.lot) ? Math.round(s.lot) : "",
        cleanCsvNum(s.lotEntryCostHkd, 2),
        cleanCsvNum(s.tickSize, 4),
        cleanCsvNum(s.tickSizePct, 3),
        s.shortSell ? "是" : "否",
        s.sbEligible ? "是" : "否",
        cleanCsvNum(s.sbHoldingPct, 2),
        cleanCsvNum(s.sbNetInflow1dM, 2),
        cleanCsvNum(s.sbNetInflow5dM, 2),
        cleanCsvNum(s.sbTopActiveNetM, 2),
        cleanCsvNum(s.mcapYi, 2),
        MCAP_TIER_LABELS[s.mcapTier] || s.mcapTier || "",
        cleanCsvNum(s.pe, 2),
        cleanCsvNum(s.pb, 2),
        cleanCsvNum(s.divYield, 2),
        s.isStale ? "是" : "否",
        isFiniteNum(s.staleDays) ? Math.round(s.staleDays) : "",
        cleanCsvNum(s.rsi6, 1),
        cleanCsvNum(s.rsi14, 1),
        cleanCsvNum(s.weeklyRsi14, 1),
        cleanCsvNum(s.ema10, 4),
        cleanCsvNum(s.ema20, 4),
        cleanCsvNum(s.sma50, 4),
        cleanCsvNum(s.sma200, 4),
        cleanCsvNum(s.atr14, 4),
        cleanCsvNum(s.rs60dVsHsi, 2),
        cleanCsvNum(s.volRatio20, 2),
        trigStrats.join("|"),
        formatRsiDivSignal(s.rsiDivSignal),
        s.topDivWarning ? "是" : "否",
        s.bottomDivSignal ? "是" : "否",
        cleanCsvNum(s.suggestedEntry, priceDec),
        cleanCsvNum(s.atrStop, priceDec),
        cleanCsvNum(t[0], priceDec),
        cleanCsvNum(t[1], priceDec),
        cleanCsvNum(t[2], priceDec),
        s.antiChaseFlag ? "是" : "否",
      ].map(csvCell).join(",");
    });
    const dateTag = (state.daily && state.daily.meta && state.daily.meta.asOfDate) || new Date().toISOString().slice(0, 10);
    triggerDownload(`hkex-quant-${state.selectedFamily}-${dateTag}.csv`, [headers.join(","), ...rows].join("\n"));
    announce(`已匯出 ${rows.length} 隻港股篩選結果 CSV`);
  }

  function exportLabCsv() {
    const strats = (state.summary && Array.isArray(state.summary.strategies)) ? state.summary.strategies : [];
    const bps = state.costBps;
    const headers = [
      "策略ID", "家族", "名稱", "持倉週期", "熊市防守", "實證等級",
      `成本測試_${bps}bps_OOS筆數`, "OOS淨期望%", "OOS毛期望%", "OOS勝率%",
      "OOS盈虧比PF", "OOS總回報%", "OOS夏普", "OOS最大回撤%",
      "DSR", "NW_t值", "獨立股數", "單股集中度%", "最集中股份", "單年集中度%", "最集中年份",
      "IS淨期望%", "低於1港元_淨期望%", "低於1港元_筆數",
    ];
    const rows = strats.map((st) => {
      const oo = getMetricsForCost(st.oosMetrics, bps);
      const isM = getMetricsForCost(st.isMetrics, bps);
      const ca = st.concentrationAudit || {};
      const lt1 = (st.priceTierBreakdown && st.priceTierBreakdown.lt_1_hkd) || {};
      return [
        st.id,
        st.family,
        st.nameZh,
        st.horizon,
        st.regimeGated ? "是" : "否",
        st.promotionLabelZh || PROMO_LABELS[st.promotionStatus] || "",
        isFiniteNum(oo.nTrades) ? Math.round(oo.nTrades) : "",
        isFiniteNum(oo.netExpectancy) ? cleanCsvNum(oo.netExpectancy * 100, 3) : "",
        isFiniteNum(oo.grossExpectancy) ? cleanCsvNum(oo.grossExpectancy * 100, 3) : "",
        isFiniteNum(oo.winRate) ? cleanCsvNum(oo.winRate * 100, 2) : "",
        cleanCsvNum(oo.profitFactor, 3),
        isFiniteNum(oo.totalReturn) ? cleanCsvNum(oo.totalReturn * 100, 2) : "",
        cleanCsvNum(oo.sharpe, 3),
        isFiniteNum(oo.maxDrawdown) ? cleanCsvNum(oo.maxDrawdown * 100, 2) : "",
        cleanCsvNum(st.dsr, 4),
        cleanCsvNum(st.neweyWestTstat, 3),
        isFiniteNum(ca.distinctStocks) ? Math.round(ca.distinctStocks) : "",
        isFiniteNum(ca.maxSingleStockPnlShare) ? cleanCsvNum(ca.maxSingleStockPnlShare * 100, 2) : "",
        ca.topStockCode || "",
        isFiniteNum(ca.maxSingleYearPnlShare) ? cleanCsvNum(ca.maxSingleYearPnlShare * 100, 2) : "",
        ca.topYear || "",
        isFiniteNum(isM.netExpectancy) ? cleanCsvNum(isM.netExpectancy * 100, 3) : "",
        isFiniteNum(lt1.netExpectancy) ? cleanCsvNum(lt1.netExpectancy * 100, 3) : "",
        isFiniteNum(lt1.nTrades) ? Math.round(lt1.nTrades) : "",
      ].map(csvCell).join(",");
    });
    const dateTag = new Date().toISOString().slice(0, 10);
    triggerDownload(`hkex-backtest-${bps}bps-${dateTag}.csv`, [headers.join(","), ...rows].join("\n"));
    announce(`已匯出 24 個策略（${bps} bps）回測排行 CSV`);
  }

  function bindCsvInterceptor() {
    els.btnExportCsv.addEventListener(
      "click",
      (e) => {
        if (state.activeTab === "quant") {
          e.preventDefault();
          e.stopImmediatePropagation();
          exportQuantCsv();
        } else if (state.activeTab === "lab") {
          e.preventDefault();
          e.stopImmediatePropagation();
          exportLabCsv();
        }
        // When activeTab === "legacy", fall through cleanly to screener.js
      },
      true
    );
  }

  /* ===== Tab 1: Regime Radar & KPIs ===== */
  function renderIndexBox(title, idxObj) {
    if (!idxObj) return "";
    const vs50 = isFiniteNum(idxObj.close) && isFiniteNum(idxObj.sma50) && idxObj.sma50 > 0
      ? ((idxObj.close - idxObj.sma50) / idxObj.sma50) * 100
      : null;
    const vs200 = isFiniteNum(idxObj.close) && isFiniteNum(idxObj.sma200) && idxObj.sma200 > 0
      ? ((idxObj.close - idxObj.sma200) / idxObj.sma200) * 100
      : null;
    const r60 = isFiniteNum(idxObj.ret60d) ? idxObj.ret60d * 100 : null;
    const rCls = (v) => (v == null ? "" : v >= 0 ? "pos" : "neg");
    return `<div class="q-idx-box">
      <div class="q-idx-head">
        <span class="q-idx-name">${esc(title)} <span style="font-weight:500;color:#94a3b8;">(${esc(idxObj.latestDate || "—")})</span></span>
        <span class="q-idx-close">${isFiniteNum(idxObj.close) ? idxObj.close.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—"}</span>
      </div>
      <div class="q-idx-stats">
        <span>相對 SMA50：<span class="${rCls(vs50)}">${vs50 == null ? "—" : `${vs50 >= 0 ? "高於 +" : "低於 "}${vs50.toFixed(2)}%`}</span></span>
        <span>相對 SMA200：<span class="${rCls(vs200)}">${vs200 == null ? "—" : `${vs200 >= 0 ? "高於 +" : "低於 "}${vs200.toFixed(2)}%`}</span></span>
        <span>近 60 日：<span class="${rCls(r60)}">${fmtPctDirect(r60, 2, true)}</span></span>
      </div>
    </div>`;
  }

  function renderRegimeBar() {
    const reg = state.regime || (state.summary && state.summary.currentRegime) || null;
    const metaDaily = (state.daily && state.daily.meta) || {};
    const metaSum = (state.summary && state.summary.meta) || {};
    if (!reg) {
      els.regimeBar.innerHTML = `<div class="q-regime-loading">大市體制雷達數據暫不可用，仍可瀏覽篩選或切換分頁。</div>`;
      return;
    }

    const rKey = reg.regime === "bull" || reg.regime === "bear" ? reg.regime : "sideways";
    const rLabel = REGIME_LABELS[rKey];
    const rIcon = rKey === "bull" ? "▲" : rKey === "bear" ? "▼" : "◆";
    const bearSig = state.summary && state.summary.riskSignals && state.summary.riskSignals.hsiBearRegimeFwd20d;
    const recList = Array.isArray(reg.recommendedActiveStrategies) ? reg.recommendedActiveStrategies : [];

    const sub1Count = isFiniteNum(metaDaily.sub1HkdCount)
      ? metaDaily.sub1HkdCount
      : state.stocks.filter((s) => s.priceTier === "lt_1_hkd" || (isFiniteNum(s.rawClose) && s.rawClose < 1)).length;

    const bearBannerHtml = rKey === "bear"
      ? `<div class="q-bear-banner" role="alert">
          <div>
            <strong>熊市現金防守警報：</strong>恒生指數低於均線趨勢防守位，所有「熊市防守型」策略自動切換現金防守狀態。
            ${bearSig ? `歷史恒指熊市體制下全市場前瞻 20 日平均回報為 <strong>${fmtPctFromRatio(bearSig.avgReturn, 2)}</strong>（下跌機率 <strong>${fmtPctFromRatio(bearSig.negRate, 1, false)}</strong>，樣本 ${fmtInt(bearSig.count)} 股日）。` : ""}
          </div>
          ${recList.length ? `<div class="q-rec-row">
            <span style="font-weight:700;">目前建議關注策略（點擊篩選）：</span>
            ${recList.map((id) => {
              const st = state.strategyById.get(id);
              const lbl = st ? `${id.split("_")[0]} ${st.nameZh.replace(/（.*?）/, "")}` : id;
              return `<button type="button" class="q-rec-chip" data-q-rec-strat="${esc(id)}">${esc(lbl)}</button>`;
            }).join("")}
          </div>` : ""}
        </div>`
      : recList.length
        ? `<div class="q-rec-row" style="font-size:12px;color:#e2e8f0;">
            <span>當前體制建議啟用：</span>
            ${recList.map((id) => `<button type="button" class="q-rec-chip" data-q-rec-strat="${esc(id)}">${esc(id)}</button>`).join("")}
          </div>`
        : "";

    els.regimeBar.innerHTML = `
      <div class="q-regime-top">
        <div class="q-regime-title-group">
          <h2>恒指／科指大市體制雷達</h2>
          <span class="q-regime-pill ${rKey}">${rIcon} ${esc(rLabel)} (${esc(rKey.toUpperCase())})</span>
        </div>
        <div class="q-regime-meta">
          <span class="q-2a-badge">2A 修訂：無 1 港元股價下限（含 ${fmtInt(sub1Count)} 隻 &lt;1 港元股）</span>
          <span>收市基準：${esc(metaDaily.asOfDate || (reg.hsi && reg.hsi.latestDate) || "—")}</span>
          <span>更新：${esc(metaDaily.generatedAtHkt || metaSum.generatedAtHkt || "—")}</span>
        </div>
      </div>
      <div class="q-indices-grid">
        ${renderIndexBox("恒生指數 (HSI)", reg.hsi)}
        ${renderIndexBox("恒生科技指數 (HSTECH)", reg.hstech)}
      </div>
      ${bearBannerHtml}
    `;
  }

  function fmtSbM(val, signed = true) {
    if (!isFiniteNum(val)) return "—";
    const absV = Math.abs(val);
    const prefix = signed && val > 0 ? "+" : (val < 0 ? "-" : "");
    if (absV >= 100) return `${prefix}${(absV / 100).toFixed(2)} 億`;
    return `${prefix}${absV.toFixed(1)}M`;
  }

  function renderSouthboundBar() {
    if (!els.southboundBar) return;
    const sb = state.southbound;
    if (!sb || (sb.status !== "ok" && sb.status !== "ccass_only")) {
      els.southboundBar.hidden = true;
      return;
    }
    els.southboundBar.hidden = false;
    const netCls = (v) => (!isFiniteNum(v) ? "" : v >= 0 ? "up" : "down");
    const hist = Array.isArray(sb.dailyHistory) ? sb.dailyHistory.slice(-20) : [];
    let sparkSvg = "";
    if (hist.length >= 2) {
      const w = 180;
      const h = 38;
      const maxAbs = Math.max(...hist.map((d) => Math.abs(Number(d.totalNetM) || 0)), 1);
      const midY = h / 2;
      const barW = Math.max(3, Math.floor((w - 8) / hist.length) - 2);
      const bars = hist.map((d, idx) => {
        const v = Number(d.totalNetM) || 0;
        const bh = Math.max(1.5, (Math.abs(v) / maxAbs) * (midY - 3));
        const x = 4 + idx * ((w - 8) / hist.length);
        const y = v >= 0 ? midY - bh : midY;
        const fill = v >= 0 ? "#15803d" : "#b91c1c";
        return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW}" height="${bh.toFixed(1)}" rx="1" fill="${fill}"><title>${esc(d.date)}: ${esc(fmtSbM(v, true))} 港元</title></rect>`;
      }).join("");
      sparkSvg = `<svg class="q-sb-spark" viewBox="0 0 ${w} ${h}" role="img" aria-label="近 ${hist.length} 日南向港股通每日淨流入柱狀圖"><line x1="2" y1="${midY}" x2="${w - 2}" y2="${midY}" stroke="#cbd5e1" stroke-width="1"/>${bars}</svg>`;
    }

    const mkChips = (arr, cls) =>
      (Array.isArray(arr) ? arr.slice(0, 5) : [])
        .map((x) => `<button type="button" class="q-sb-chip ${cls}" data-q-sb-code="${esc(x.code)}" title="點擊搜尋 ${esc(x.code)}">${esc(x.code)} ${esc(fmtSbM(x.netM, true))}</button>`)
        .join("");

    const buyChips = mkChips(sb.topNetBuy, "buy");
    const sellChips = mkChips(sb.topNetSell, "sell");

    els.southboundBar.innerHTML = `
      <div class="q-sb-top">
        <div class="q-sb-title-wrap">
          <h2 class="q-sb-title">南向港股通資金流雷達</h2>
          <span class="q-sb-date">市場 T+0：${esc(sb.latestDate || "—")} · 個股 CCASS T+2：${esc(sb.ccassDate || "—")}（覆蓋 ${fmtInt(sb.eligibleCount)} 隻）</span>
        </div>
        ${sparkSvg}
      </div>
      <div class="q-sb-kpis">
        <div class="q-sb-kpi"><span>當日總淨流入</span><strong class="${netCls(sb.totalNetInflowM)}">${esc(fmtSbM(sb.totalNetInflowM, true))}</strong></div>
        <div class="q-sb-kpi"><span>滬市港股通</span><strong class="${netCls(sb.sseNetInflowM)}">${esc(fmtSbM(sb.sseNetInflowM, true))}</strong></div>
        <div class="q-sb-kpi"><span>深市港股通</span><strong class="${netCls(sb.szseNetInflowM)}">${esc(fmtSbM(sb.szseNetInflowM, true))}</strong></div>
        <div class="q-sb-kpi"><span>近 5 日累計</span><strong class="${netCls(sb.cum5dNetInflowM)}">${esc(fmtSbM(sb.cum5dNetInflowM, true))}</strong></div>
        <div class="q-sb-kpi"><span>近 20 日累計</span><strong class="${netCls(sb.cum20dNetInflowM)}">${esc(fmtSbM(sb.cum20dNetInflowM, true))}</strong></div>
        <div class="q-sb-kpi"><span>當日南向成交額</span><strong>${esc(fmtSbM(sb.totalTurnoverM, false))}</strong></div>
      </div>
      ${(buyChips || sellChips) ? `<div class="q-sb-tops">
        ${buyChips ? `<div class="q-sb-chip-row"><span class="q-sb-row-lbl">十大淨買入：</span>${buyChips}</div>` : ""}
        ${sellChips ? `<div class="q-sb-chip-row"><span class="q-sb-row-lbl">十大淨賣出：</span>${sellChips}</div>` : ""}
      </div>` : ""}
    `;
  }

  function renderQuantKpis() {
    const meta = (state.daily && state.daily.meta) || {};
    const total = isFiniteNum(meta.totalMainBoard) ? meta.totalMainBoard : state.stocks.length;
    const active = isFiniteNum(meta.totalMainboardActive)
      ? meta.totalMainboardActive
      : state.stocks.filter((s) => !s.isStale).length;
    const stale = isFiniteNum(meta.staleCount) ? meta.staleCount : total - active;
    const sub1 = isFiniteNum(meta.sub1HkdCount)
      ? meta.sub1HkdCount
      : state.stocks.filter((s) => s.priceTier === "lt_1_hkd" || (isFiniteNum(s.rawClose) && s.rawClose < 1)).length;
    const liq10m = isFiniteNum(meta.liquid10mCount)
      ? meta.liquid10mCount
      : state.stocks.filter((s) => s.liquidityTier === "core_10m").length;
    const trigCount = state.stocks.filter((s) => normalizeStockArrays(s).trigStrats.length > 0).length;
    const topDivCount = state.stocks.filter((s) => s.topDivWarning).length;

    els.hkexBadge.textContent = `港股全主板 · ${fmtInt(total)} 股`;
    els.wbCntQuant.textContent = fmtInt(total);

    els.kpis.innerHTML = `
      <div class="kpi-box">
        <div class="kpi-title">全主板覆蓋總數</div>
        <div class="kpi-num">${fmtInt(total)} <span style="font-size:12px;color:var(--text-muted);">隻</span></div>
        <div class="kpi-foot">含 HKD 股本及房託 REIT</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">活躍可交易股</div>
        <div class="kpi-num" style="color:var(--up);">${fmtInt(active)}</div>
        <div class="kpi-foot">停牌／陳舊標記：${fmtInt(stale)} 隻</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">低於 1 港元股份</div>
        <div class="kpi-num" style="color:#6b21a8;">${fmtInt(sub1)}</div>
        <div class="kpi-foot">2A 修訂：預設全量保留</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">核心流動 ≥1,000萬港元</div>
        <div class="kpi-num">${fmtInt(liq10m)}</div>
        <div class="kpi-foot">滯後 20 日均成交額</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">今日觸發 F1–F7 訊號</div>
        <div class="kpi-num" style="color:var(--primary);">${fmtInt(trigCount)}</div>
        <div class="kpi-foot">點擊下方家族快篩</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-title">頂背馳避雷警報</div>
        <div class="kpi-num" style="color:var(--down);">${fmtInt(topDivCount)}</div>
        <div class="kpi-foot">同步 rsi-divergence v2</div>
      </div>
    `;
  }

  /* ===== Tab 1: F1–F7 Strategy Preset Chips ===== */
  function buildStrategyIndex() {
    state.strategyById.clear();
    state.familyRep.clear();
    const list = (state.summary && Array.isArray(state.summary.strategies)) ? state.summary.strategies : [];
    const byFam = {};
    for (const s of list) {
      state.strategyById.set(s.id, s);
      if (!byFam[s.family]) byFam[s.family] = [];
      byFam[s.family].push(s);
    }
    for (const fam of Object.keys(FAMILY_NAMES)) {
      const group = byFam[fam] || [];
      if (!group.length) continue;
      group.sort((a, b) => {
        const ra = PROMO_RANK[a.promotionStatus] || 0;
        const rb = PROMO_RANK[b.promotionStatus] || 0;
        if (ra !== rb) return rb - ra;
        const da = isFiniteNum(a.dsr) ? a.dsr : -1;
        const db = isFiniteNum(b.dsr) ? b.dsr : -1;
        if (Math.abs(db - da) > 1e-6) return db - da;
        const ea = (a.oosMetrics && isFiniteNum(a.oosMetrics.expectancy_50bps)) ? a.oosMetrics.expectancy_50bps : -99;
        const eb = (b.oosMetrics && isFiniteNum(b.oosMetrics.expectancy_50bps)) ? b.oosMetrics.expectancy_50bps : -99;
        return eb - ea;
      });
      state.familyRep.set(fam, group[0]);
    }

    const totalTrials = state.summary && state.summary.meta && state.summary.meta.totalTrialsN;
    els.wbCntLab.textContent = String(list.length || 24);
    els.presetMeta.textContent = list.length
      ? `共檢驗 ${totalTrials || list.length} 個變體 · DSR 多重檢定校正 · 徽章：實證推薦 / 觀察級 / 已驗證無效`
      : "策略回測摘要尚未載入";
  }

  function renderStrategyChips() {
    const famCounts = { ALL: state.stocks.length, ANY_TRIG: 0 };
    for (const fam of Object.keys(FAMILY_NAMES)) famCounts[fam] = 0;
    const stratCounts = {};

    for (const s of state.stocks) {
      const { trigStrats, trigFams } = normalizeStockArrays(s);
      if (trigStrats.length > 0) famCounts.ANY_TRIG += 1;
      for (const f of new Set(trigFams)) {
        if (famCounts[f] !== undefined) famCounts[f] += 1;
      }
      for (const sid of new Set(trigStrats)) {
        stratCounts[sid] = (stratCounts[sid] || 0) + 1;
      }
    }

    const chipsHtml = [
      `<button type="button" class="q-strat-chip ${state.selectedFamily === "ALL" ? "active" : ""}" data-q-family="ALL" aria-pressed="${state.selectedFamily === "ALL"}">
        <div class="q-sc-top"><span class="q-sc-code">全部股份</span><span class="q-sc-cnt">${fmtInt(famCounts.ALL)}</span></div>
        <div class="q-sc-name">涵蓋全主板及低於 1 港元活躍股</div>
        <div class="q-sc-stats"><span class="q-muted-note">2A 無股價下限預設</span></div>
      </button>`,
      `<button type="button" class="q-strat-chip ${state.selectedFamily === "ANY_TRIG" ? "active" : ""}" data-q-family="ANY_TRIG" aria-pressed="${state.selectedFamily === "ANY_TRIG"}">
        <div class="q-sc-top"><span class="q-sc-code">有觸發訊號</span><span class="q-sc-cnt">${fmtInt(famCounts.ANY_TRIG)}</span></div>
        <div class="q-sc-name">今日觸發任一 F1–F7 策略</div>
        <div class="q-sc-stats"><span class="q-muted-note">快速瀏覽機會池</span></div>
      </button>`,
    ];

    for (const fam of Object.keys(FAMILY_NAMES)) {
      const rep = state.familyRep.get(fam);
      const oo = rep && rep.oosMetrics;
      const exp50 = oo && isFiniteNum(oo.expectancy_50bps)
        ? oo.expectancy_50bps
        : (oo && isFiniteNum(oo.netExpectancy) ? oo.netExpectancy : null);
      const dsr = rep && isFiniteNum(rep.dsr) ? rep.dsr : null;
      const expCls = exp50 == null ? "" : exp50 >= 0 ? "up" : "down";
      const active = state.selectedFamily === fam;
      chipsHtml.push(`<button type="button" class="q-strat-chip ${active ? "active" : ""}" data-q-family="${fam}" aria-pressed="${active}">
        <div class="q-sc-top">
          <span class="q-sc-code">${fam}</span>
          <span class="q-sc-cnt">${fmtInt(famCounts[fam])}</span>
        </div>
        <div class="q-sc-name">${esc(FAMILY_NAMES[fam])}</div>
        <div class="q-sc-stats">
          ${rep ? renderPromoBadge(rep.promotionStatus, rep.promotionLabelZh) : ""}
          <span class="${expCls}">${exp50 == null ? "—" : `OOS ${fmtPctFromRatio(exp50, 2)}`}</span>
          <span>DSR ${dsr == null ? "—" : dsr.toFixed(2)}</span>
        </div>
      </button>`);
    }

    const dMeta = (state.daily && state.daily.meta) || {};
    if (dMeta.backtestVerifiedTriggerCount != null && els.presetMeta) {
      const btVer = Number(dMeta.backtestVerifiedTriggerCount) || 0;
      const btExp = dMeta.exploratoryIlliquidTriggerCount != null
        ? Number(dMeta.exploratoryIlliquidTriggerCount) || 0
        : Math.max(0, famCounts.ANY_TRIG - btVer);
      const list = (state.summary && Array.isArray(state.summary.strategies)) ? state.summary.strategies : [];
      const totalTrials = state.summary && state.summary.meta && state.summary.meta.totalTrialsN;
      const baseMeta = list.length
        ? `共檢驗 ${totalTrials || list.length} 個變體 · DSR 多重檢定校正 · 徽章：實證推薦 / 觀察級 / 已驗證無效`
        : "策略回測摘要尚未載入";
      els.presetMeta.textContent = `${baseMeta} · 今日觸發：實證池 ${fmtInt(btVer)} 隻 / 低流動未驗證 ${fmtInt(btExp)} 隻`;
    }

    els.strategyChips.innerHTML = chipsHtml.join("");

    // Render sub-variants row when a specific family F1-F7 is selected
    if (FAMILY_NAMES[state.selectedFamily]) {
      const variants = ((state.summary && state.summary.strategies) || []).filter((st) => st.family === state.selectedFamily);
      if (variants.length) {
        els.subvariantRow.hidden = false;
        els.subvariantRow.innerHTML =
          `<span class="q-inline-label">${esc(state.selectedFamily)} 細分變體：</span>` +
          `<button type="button" class="q-sub-chip ${state.selectedStrategyId === "ALL" ? "active" : ""}" data-q-strat="ALL">全部 ${esc(state.selectedFamily)} (${fmtInt(famCounts[state.selectedFamily])})</button>` +
          variants.map((v) => {
            const cnt = stratCounts[v.id] || 0;
            const exp50 = v.oosMetrics && isFiniteNum(v.oosMetrics.expectancy_50bps) ? v.oosMetrics.expectancy_50bps : null;
            return `<button type="button" class="q-sub-chip ${state.selectedStrategyId === v.id ? "active" : ""}" data-q-strat="${esc(v.id)}">
              <span>${esc(v.id)}</span>
              <span>${exp50 == null ? "" : fmtPctFromRatio(exp50, 2)}</span>
              <span>(${fmtInt(cnt)})</span>
            </button>`;
          }).join("");
      } else {
        els.subvariantRow.hidden = true;
      }
    } else if (state.selectedStrategyId !== "ALL") {
      const st = state.strategyById.get(state.selectedStrategyId);
      els.subvariantRow.hidden = false;
      els.subvariantRow.innerHTML = `
        <span class="q-inline-label">目前指定單一策略：</span>
        <button type="button" class="q-sub-chip active" data-q-strat="${esc(state.selectedStrategyId)}">${esc(state.selectedStrategyId)} ${st ? esc(st.nameZh) : ""} (${fmtInt(stratCounts[state.selectedStrategyId] || 0)})</button>
        <button type="button" class="q-sub-chip" data-q-strat="ALL">清除策略指定</button>
      `;
    } else {
      els.subvariantRow.hidden = true;
    }
  }

  /* ===== Tab 1: Filtering, Sorting, Pagination & Views ===== */
  function getStockSortVal(s, key) {
    const { trigStrats } = normalizeStockArrays(s);
    switch (key) {
      case "code": return s.code || "";
      case "triggeredCount": return trigStrats.length;
      case "avgTo20M":
        return isFiniteNum(s.avgTo20M)
          ? s.avgTo20M
          : (isFiniteNum(s.avgTurnover20dHkd) ? s.avgTurnover20dHkd / 1e6 : null);
      default: {
        const v = s[key];
        return isFiniteNum(v) ? v : null;
      }
    }
  }

  function applyQuantFilters(resetPage = true) {
    if (resetPage) state.page = 1;
    const q = state.search.trim().toLowerCase();
    const rbApi = window.HKEXRuleBuilder;
    const activeRuleCount = getRuleCount(state.ruleSet);
    const hasCustomRules = activeRuleCount > 0 && rbApi && typeof rbApi.evaluateStock === "function";

    els.rbBadge.textContent = activeRuleCount > 0 ? `已啟用 ${activeRuleCount} 條自訂條件` : "未啟用自訂規則";
    els.rbBadge.classList.toggle("active", activeRuleCount > 0);

    const out = state.stocks.filter((s) => {
      const { trigStrats, trigFams } = normalizeStockArrays(s);

      // Family / strategy chip filter
      if (state.selectedStrategyId !== "ALL") {
        if (!trigStrats.includes(state.selectedStrategyId)) return false;
      } else if (state.selectedFamily === "ANY_TRIG") {
        if (trigStrats.length === 0) return false;
      } else if (state.selectedFamily !== "ALL") {
        if (!trigFams.includes(state.selectedFamily)) return false;
      }

      // Optional 2A price tier filter (default ALL includes <1 HKD!)
      if (state.priceTier !== "ALL") {
        const pt = s.priceTier || (isFiniteNum(s.rawClose)
          ? (s.rawClose < 1 ? "lt_1_hkd" : s.rawClose < 5 ? "1_to_5_hkd" : s.rawClose < 20 ? "5_to_20_hkd" : "gte_20_hkd")
          : "");
        if (pt !== state.priceTier) return false;
      }

      // Text search
      if (q) {
        const hay = `${s.code || ""} ${s.name || ""} ${s.category || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }

      // Layer 1: Stale/suspended
      if (state.staleMode === "hide" && s.isStale) return false;
      if (state.staleMode === "only" && !s.isStale) return false;

      // Layer 2: Liquidity
      if (state.liqTier === "bt_verified_10m") {
        if (!Boolean(s.backtestVerifiedLiquidity)) return false;
      } else if (state.liqTier !== "ALL" && s.liquidityTier !== state.liqTier) {
        return false;
      }

      // Layer 3: Lot cost & Tick size %
      if (state.maxLotCost > 0) {
        if (!isFiniteNum(s.lotEntryCostHkd) || s.lotEntryCostHkd > state.maxLotCost) return false;
      }
      if (state.tickPctMode !== "ALL") {
        if (!isFiniteNum(s.tickSizePct)) return false;
        if (state.tickPctMode === "le_0_5" && s.tickSizePct > 0.5) return false;
        if (state.tickPctMode === "le_1_0" && s.tickSizePct > 1.0) return false;
        if (state.tickPctMode === "le_2_0" && s.tickSizePct > 2.0) return false;
        if (state.tickPctMode === "gt_2_0" && s.tickSizePct <= 2.0) return false;
      }

      // Layer 4: Short-sell
      if (state.shortMode === "yes" && !s.shortSell) return false;
      if (state.shortMode === "no" && s.shortSell) return false;

      // Layer 5: Cap tier & Southbound Stock Connect
      if (state.mcapTier !== "ALL" && s.mcapTier !== state.mcapTier) return false;
      if (state.sbMode === "eligible" && !s.sbEligible) return false;
      if (state.sbMode === "inflow_1d" && !(isFiniteNum(s.sbNetInflow1dM) && s.sbNetInflow1dM > 0)) return false;
      if (state.sbMode === "inflow_5d" && !(isFiniteNum(s.sbNetInflow5dM) && s.sbNetInflow5dM > 0)) return false;
      if (state.sbMode === "outflow_1d" && !(isFiniteNum(s.sbNetInflow1dM) && s.sbNetInflow1dM < 0)) return false;
      if (state.sbMode === "top_active" && !isFiniteNum(s.sbTopActiveNetM)) return false;

      // Layer 6: Divergence & Model
      if (state.divMode === "bottom_div" && !s.bottomDivSignal) return false;
      if (state.divMode === "no_top_div" && s.topDivWarning) return false;
      if (state.divMode === "top_div" && !s.topDivWarning) return false;
      if (state.divMode === "model_only" && !safeModelHref(s.modelLink)) return false;

      // Custom Visual AND/OR Rules
      if (hasCustomRules) {
        try {
          if (!rbApi.evaluateStock(s, state.ruleSet)) return false;
        } catch (_) {
          // Graceful safety if rule node is incomplete while user edits
        }
      }

      return true;
    });

    const factor = state.sortDir === "asc" ? 1 : -1;
    out.sort((a, b) => {
      if (state.sortKey === "code") {
        return factor * collator.compare(a.code || "", b.code || "");
      }
      const va = getStockSortVal(a, state.sortKey);
      const vb = getStockSortVal(b, state.sortKey);
      if (va === null && vb === null) {
        return collator.compare(a.code || "", b.code || "");
      }
      if (va === null) return 1; // push nulls to bottom regardless of sort direction
      if (vb === null) return -1;
      if (va === vb) {
        // Tie-break active before stale, then turnover desc, then code asc
        if (Boolean(a.isStale) !== Boolean(b.isStale)) return a.isStale ? 1 : -1;
        const ta = isFiniteNum(a.avgTurnover20dHkd) ? a.avgTurnover20dHkd : -1;
        const tb = isFiniteNum(b.avgTurnover20dHkd) ? b.avgTurnover20dHkd : -1;
        if (ta !== tb) return tb - ta;
        return collator.compare(a.code || "", b.code || "");
      }
      return factor * (va - vb);
    });

    state.filtered = out;
    renderQuantResults();
    syncSortHeaders();
  }

  function syncSortHeaders() {
    const dirAttr = state.sortDir === "asc" ? "ascending" : "descending";
    for (const th of els.qTable.querySelectorAll("thead th[data-q-sort]")) {
      if (th.dataset.qSort === state.sortKey) th.setAttribute("aria-sort", dirAttr);
      else th.removeAttribute("aria-sort");
    }
    const selVal = `${state.sortKey}:${state.sortDir}`;
    if (Array.from(els.qSortSelect.options).some((o) => o.value === selVal)) {
      els.qSortSelect.value = selVal;
    }
  }

  function renderTriggerChips(trigStrats) {
    if (!trigStrats.length) return `<span class="q-muted-note">—</span>`;
    const chips = trigStrats.slice(0, 3).map((sid) => {
      const st = state.strategyById.get(sid);
      const cls = st ? st.promotionStatus : "";
      const shortCode = sid.split("_")[0];
      return `<span class="q-trig-chip ${esc(cls)}" title="${esc(st ? `${sid}：${st.nameZh}` : sid)}">${esc(shortCode)}</span>`;
    });
    if (trigStrats.length > 3) {
      chips.push(`<span class="q-trig-chip">+${trigStrats.length - 3}</span>`);
    }
    return `<div class="q-trig-list">${chips.join("")}</div>`;
  }

  function renderQuantResults() {
    const total = state.filtered.length;
    const totalPages = Math.max(1, Math.ceil(total / state.pageSize));
    if (state.page > totalPages) state.page = totalPages;
    const startIdx = (state.page - 1) * state.pageSize;
    const pageItems = state.filtered.slice(startIdx, startIdx + state.pageSize);

    const sub1Match = state.filtered.filter((s) => s.priceTier === "lt_1_hkd" || (isFiniteNum(s.rawClose) && s.rawClose < 1)).length;
    const staleMatch = state.filtered.filter((s) => s.isStale).length;

    els.qMatchSummary.textContent = total
      ? `顯示第 ${fmtInt(startIdx + 1)}–${fmtInt(Math.min(startIdx + state.pageSize, total))} 筆，共 ${fmtInt(total)} 隻港股`
      : "目前沒有符合條件的港股";
    els.qSub1Summary.textContent = `命中池內低於 1 港元：${fmtInt(sub1Match)} 隻 · 停牌／陳舊：${fmtInt(staleMatch)} 隻 · 全庫 ${fmtInt(state.stocks.length)} 隻`;

    els.qEmptyState.hidden = total > 0;
    els.qTableView.hidden = total === 0 || state.viewMode !== "table";
    els.qGridView.hidden = total === 0 || state.viewMode !== "grid";

    // Table rows
    if (state.viewMode === "table" && pageItems.length) {
      els.qTbody.innerHTML = pageItems
        .map((s) => {
          const { trigStrats, spark } = normalizeStockArrays(s);
          const isCmp = state.compareCodes.includes(s.code);
          const rowCls = `${s.isStale ? "q-row-stale " : ""}${isCmp ? "q-row-selected" : ""}`;
          const c1Cls = isFiniteNum(s.chg1dPct) ? (s.chg1dPct > 0 ? "up" : s.chg1dPct < 0 ? "down" : "") : "";
          const c20Cls = isFiniteNum(s.chg20dPct) ? (s.chg20dPct > 0 ? "up" : s.chg20dPct < 0 ? "down" : "") : "";
          const rsCls = isFiniteNum(s.rs60dVsHsi) ? (s.rs60dVsHsi > 0 ? "up" : s.rs60dVsHsi < 0 ? "down" : "") : "";
          const sbCls = isFiniteNum(s.sbNetInflow1dM) ? (s.sbNetInflow1dM > 0 ? "up" : s.sbNetInflow1dM < 0 ? "down" : "") : "";
          const tickCls = isFiniteNum(s.tickSizePct) && s.tickSizePct >= 1.5 ? "warn" : "";
          const rsiVal = isFiniteNum(s.rsi14) ? s.rsi14 : null;
          const rsiColor = rsiVal == null ? "#94a3b8" : rsiVal >= 70 ? "#b91c1c" : rsiVal <= 35 ? "#15803d" : "#0f4c81";
          const rsiW = rsiVal != null ? Math.max(0, Math.min(100, rsiVal)) : 0;

          return `<tr class="${rowCls}" data-q-open="${esc(s.code)}">
            <th scope="row">
              <div class="q-cell-head">
                <input type="checkbox" class="q-cmp-chk" data-q-cmp="${esc(s.code)}" aria-label="選取 ${esc(s.code)} ${esc(s.name)} 加入並排對比" ${isCmp ? "checked" : ""} />
                <div class="q-cell-meta">
                  <div class="row-head-top">
                    <span class="row-code">${esc(s.code)}</span>
                    <span class="row-name" title="${esc(s.name)}">${esc(s.name)}</span>
                  </div>
                  <div class="signal-tags">${buildTrapBadges(s, 4)}</div>
                </div>
              </div>
            </th>
            <td>
              <strong>${fmtHkdRawNum(s.rawClose)}</strong>
              <span class="q-sub-val ${c1Cls}">${fmtPctDirect(s.chg1dPct, 2, true)}</span>
            </td>
            <td class="${c20Cls}">${fmtPctDirect(s.chg20dPct, 1, true)}</td>
            <td>${renderTriggerChips(trigStrats)}</td>
            <td>
              <strong>${fmtTurnoverM(s.avgTo20M, s.avgTurnover20dHkd)}</strong>
              <span class="q-sub-val">${esc(s.liquidityTier === "core_10m" ? "核心" : s.liquidityTier === "mid_2m" ? "中等" : "低流動")}</span>
            </td>
            <td>
              <strong>${fmtLotCost(s.lotEntryCostHkd)}</strong>
              <span class="q-sub-val">${isFiniteNum(s.lot) ? `${fmtInt(s.lot)} 股/手` : "—"}</span>
            </td>
            <td class="${tickCls}">
              <strong>${isFiniteNum(s.tickSizePct) ? `${s.tickSizePct.toFixed(2)}%` : "—"}</strong>
              <span class="q-sub-val">${isFiniteNum(s.tickSize) ? `${s.tickSize}` : "—"}</span>
            </td>
            <td>
              <div class="rsi-bar-cell">
                <span>${fmtNum(rsiVal, 1)}</span>
                <span class="rsi-track"><span class="rsi-fill" style="width:${rsiW}%;background:${rsiColor};"></span></span>
              </div>
            </td>
            <td class="${rsCls}">${fmtPctDirect(s.rs60dVsHsi, 1, true)}</td>
            <td>
              ${s.sbEligible ? `<strong>${isFiniteNum(s.sbHoldingPct) ? `${s.sbHoldingPct.toFixed(2)}%` : "通"}</strong><span class="q-sub-val ${sbCls}">${isFiniteNum(s.sbNetInflow1dM) ? fmtSbM(s.sbNetInflow1dM, true) : (isFiniteNum(s.sbTopActiveNetM) ? `活${fmtSbM(s.sbTopActiveNetM, true)}` : "—")}</span>` : `<span class="q-muted-note">—</span>`}
            </td>
            <td>
              <strong>${isFiniteNum(s.mcapYi) ? `${s.mcapYi.toFixed(1)} 億` : "—"}</strong>
              <span class="q-sub-val">${esc(MCAP_TIER_LABELS[s.mcapTier] || "—")}</span>
            </td>
            <td class="q-th-center">${buildSparklineSvg(spark, false)}</td>
            <td class="q-th-center">
              <div class="row-actions">
                <button type="button" class="btn-row" data-q-open="${esc(s.code)}">執行/回測</button>
                ${safeModelHref(s.modelLink) ? `<a class="btn-row model" href="${esc(safeModelHref(s.modelLink))}" aria-label="${esc(s.code)} 估值模型">模型</a>` : ""}
              </div>
            </td>
          </tr>`;
        })
        .join("");
    }

    // Mini-chart grid cards
    if (state.viewMode === "grid" && pageItems.length) {
      els.qGridView.innerHTML = pageItems
        .map((s) => {
          const { trigStrats, spark } = normalizeStockArrays(s);
          const isCmp = state.compareCodes.includes(s.code);
          const c1Cls = isFiniteNum(s.chg1dPct) ? (s.chg1dPct > 0 ? "up" : s.chg1dPct < 0 ? "down" : "") : "";
          const tickCls = isFiniteNum(s.tickSizePct) && s.tickSizePct >= 1.5 ? "warn" : "";
          const cardCls = `q-stock-card${s.isStale ? " q-row-stale" : ""}${isCmp ? " q-row-selected" : ""}`;
          return `<article class="${cardCls}" data-q-open="${esc(s.code)}">
            <div class="q-card-head">
              <div class="q-cell-head" style="flex:1;">
                <input type="checkbox" class="q-cmp-chk" data-q-cmp="${esc(s.code)}" aria-label="選取 ${esc(s.code)} ${esc(s.name)} 加入並排對比" ${isCmp ? "checked" : ""} />
                <div class="q-cell-meta">
                  <div class="row-head-top">
                    <span class="row-code">${esc(s.code)}</span>
                    <span class="row-name" title="${esc(s.name)}">${esc(s.name)}</span>
                  </div>
                  <div class="signal-tags">${buildTrapBadges(s, 5)}</div>
                </div>
              </div>
              <div class="q-card-price">
                <strong>${fmtHkdRawNum(s.rawClose)} HKD</strong>
                <span class="q-sub-val ${c1Cls}">${fmtPctDirect(s.chg1dPct, 2, true)}</span>
              </div>
            </div>
            <div class="q-card-spark-wrap">
              ${buildSparklineSvg(spark, true)}
            </div>
            <div style="min-height:20px;">${renderTriggerChips(trigStrats)}</div>
            <div class="q-card-metrics">
              <div>20日均額：<strong>${fmtTurnoverM(s.avgTo20M, s.avgTurnover20dHkd)}</strong></div>
              <div>一手成本：<strong>${fmtLotCost(s.lotEntryCostHkd)}</strong></div>
              <div>最小價差：<strong class="${tickCls}">${isFiniteNum(s.tickSizePct) ? `${s.tickSizePct.toFixed(2)}%` : "—"}</strong></div>
              <div>RSI(14)：<strong>${fmtNum(s.rsi14, 1)}</strong></div>
              <div>60D vs 恒指：<strong>${fmtPctDirect(s.rs60dVsHsi, 1, true)}</strong></div>
              <div>南向持股：<strong>${s.sbEligible && isFiniteNum(s.sbHoldingPct) ? `${s.sbHoldingPct.toFixed(2)}%` : "—"}</strong></div>
            </div>
            <div class="q-card-footer">
              <button type="button" class="btn-row" data-q-open="${esc(s.code)}">執行卡與 2,000 日回測</button>
              ${safeModelHref(s.modelLink) ? `<a class="btn-row model" href="${esc(safeModelHref(s.modelLink))}">模型 →</a>` : ""}
            </div>
          </article>`;
        })
        .join("");
    }

    // Pagination controls
    if (totalPages <= 1) {
      els.qPagination.innerHTML = total ? `<span class="q-page-info">共 ${fmtInt(total)} 隻（第 1 / 1 頁）</span>` : "";
    } else {
      els.qPagination.innerHTML = `
        <button type="button" class="btn-act" data-q-page="1" ${state.page <= 1 ? "disabled" : ""}>« 首頁</button>
        <button type="button" class="btn-act" data-q-page="${state.page - 1}" ${state.page <= 1 ? "disabled" : ""}>‹ 上一頁</button>
        <span class="q-page-info">第 ${state.page} / ${totalPages} 頁（共 ${fmtInt(total)} 隻）</span>
        <button type="button" class="btn-act" data-q-page="${state.page + 1}" ${state.page >= totalPages ? "disabled" : ""}>下一頁 ›</button>
        <button type="button" class="btn-act" data-q-page="${totalPages}" ${state.page >= totalPages ? "disabled" : ""}>末頁 »</button>
      `;
    }
  }

  /* ===== 4-Stock Compare Dock & Modal ===== */
  function toggleCompareCode(code) {
    const idx = state.compareCodes.indexOf(code);
    if (idx >= 0) {
      state.compareCodes.splice(idx, 1);
      announce(`已從對比清單移除 ${code}`);
    } else {
      if (state.compareCodes.length >= 4) {
        announce("並排對比最多可選取 4 隻港股，請先移除一隻。");
        return false;
      }
      state.compareCodes.push(code);
      announce(`已加入 ${code} 至對比清單（${state.compareCodes.length}/4）`);
    }
    updateCompareDock();
    const hadFocus = document.activeElement && document.activeElement.dataset && document.activeElement.dataset.qCmp === code;
    renderQuantResults();
    if (hadFocus) {
      const scope = state.viewMode === "grid" ? els.qGridView : els.qTbody;
      const nextChk = scope.querySelector(`input[data-q-cmp="${CSS.escape(code)}"]`);
      if (nextChk) nextChk.focus();
    }
    if (state.activeDrawerCode === code) {
      syncDrawerCompareButton();
    }
    return true;
  }

  function updateCompareDock() {
    const n = state.compareCodes.length;
    if (n === 0 || state.activeTab !== "quant") {
      els.compareDock.hidden = true;
      return;
    }
    els.compareDock.hidden = false;
    els.compareDockCnt.textContent = `已選 ${n} / 4`;
    els.compareDockItems.innerHTML = state.compareCodes
      .map((code, i) => {
        const s = getStockByCode(code);
        return `<span class="q-cmp-chip">
          <span class="q-legend-dot" style="background:${COMPARE_COLORS[i % 4]};"></span>
          <span>${esc(code)} ${s ? esc(s.name.slice(0, 6)) : ""}</span>
          <button type="button" data-q-cmp-rm="${esc(code)}" aria-label="移除 ${esc(code)}">×</button>
        </span>`;
      })
      .join("");
  }

  function buildNormalizedSeries(stocks) {
    return stocks.map((s, idx) => {
      const raw = normalizeStockArrays(s).spark;
      const base = raw.find((v) => v > 0) || 1;
      const norm = raw.map((v) => (v / base) * 100);
      return {
        code: s.code,
        name: s.name,
        color: COMPARE_COLORS[idx % 4],
        dash: COMPARE_DASHES[idx % 4],
        values: norm,
        rawValues: raw,
      };
    });
  }

  function drawCompareChart() {
    const canvas = els.compareCanvas;
    const stocks = state.compareCodes.map(getStockByCode).filter(Boolean);
    if (!stocks.length || !canvas) return;
    const series = buildNormalizedSeries(stocks);
    const maxLen = Math.max(...series.map((x) => x.values.length), 2);

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const rect = canvas.getBoundingClientRect();
    const cssW = Math.max(280, Math.round(rect.width));
    const cssH = Math.max(200, Math.round(rect.height));
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, cssW, cssH);

    const padL = 44;
    const padR = 14;
    const padT = 16;
    const padB = 26;
    const plotW = cssW - padL - padR;
    const plotH = cssH - padT - padB;

    let minY = 100;
    let maxY = 100;
    for (const s of series) {
      for (const v of s.values) {
        if (v < minY) minY = v;
        if (v > maxY) maxY = v;
      }
    }
    const padY = Math.max((maxY - minY) * 0.1, 2);
    minY -= padY;
    maxY += padY;

    const toX = (i) => padL + (i / Math.max(maxLen - 1, 1)) * plotW;
    const toY = (v) => padT + plotH - ((v - minY) / (maxY - minY)) * plotH;

    state.compareLayout = { padL, plotW, padT, plotH, maxLen, series };

    // Grid & Y labels
    ctx.strokeStyle = "#e2e8f0";
    ctx.lineWidth = 1;
    ctx.font = "11px -apple-system, BlinkMacSystemFont, sans-serif";
    ctx.fillStyle = "#64748b";
    ctx.textAlign = "right";
    for (let g = 0; g <= 4; g += 1) {
      const y = padT + (plotH * g) / 4;
      const val = maxY - ((maxY - minY) * g) / 4;
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(cssW - padR, y);
      ctx.stroke();
      ctx.fillText(val.toFixed(1), padL - 6, y + 4);
    }

    // Baseline 100
    const y100 = toY(100);
    ctx.save();
    ctx.strokeStyle = "#94a3b8";
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(padL, y100);
    ctx.lineTo(cssW - padR, y100);
    ctx.stroke();
    ctx.restore();

    // Series curves (right-aligned to latest trading bar)
    for (const s of series) {
      if (s.values.length < 2) continue;
      const offset = maxLen - s.values.length;
      ctx.save();
      ctx.strokeStyle = s.color;
      ctx.lineWidth = 2.1;
      ctx.setLineDash(s.dash);
      ctx.beginPath();
      s.values.forEach((v, idx) => {
        const x = toX(offset + idx);
        const y = toY(v);
        if (idx === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
      ctx.restore();
    }

    // X ticks
    ctx.textAlign = "center";
    ctx.fillStyle = "#64748b";
    ctx.fillText(`T-${maxLen - 1}`, padL + 12, cssH - 8);
    ctx.fillText(`T-${Math.round(maxLen / 2)}`, padL + plotW / 2, cssH - 8);
    ctx.fillText("最新收市", cssW - padR - 24, cssH - 8);

    // Crosshair
    if (state.compareHoverIdx >= 0 && state.compareHoverIdx < maxLen) {
      const hx = toX(state.compareHoverIdx);
      ctx.save();
      ctx.strokeStyle = "rgba(15,23,42,0.4)";
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(hx, padT);
      ctx.lineTo(hx, padT + plotH);
      ctx.stroke();
      ctx.restore();
    }
  }

  function updateCompareHud(idx) {
    const lay = state.compareLayout;
    if (!lay || !lay.series.length) return;
    const target = idx >= 0 && idx < lay.maxLen ? idx : lay.maxLen - 1;
    const barLabel = target === lay.maxLen - 1 ? "最新收市" : `T-${lay.maxLen - 1 - target}`;
    const items = lay.series.map((s) => {
      const offset = lay.maxLen - s.values.length;
      const localIdx = target - offset;
      const val = localIdx >= 0 && localIdx < s.values.length ? s.values[localIdx] : null;
      const ret = val != null ? val - 100 : null;
      return `<span style="color:${s.color};font-weight:700;">${esc(s.code)} ${val == null ? "—" : `${val.toFixed(1)} (${fmtPctDirect(ret, 1, true)})`}</span>`;
    });
    els.compareHud.innerHTML = `<span><strong>${barLabel}</strong></span>${items.join("")}`;
  }

  function openCompareModal() {
    const stocks = state.compareCodes.map(getStockByCode).filter(Boolean);
    if (!stocks.length) return;

    els.compareLegend.innerHTML = stocks
      .map((s, i) => `<span class="q-legend-item"><span class="q-legend-dot" style="background:${COMPARE_COLORS[i % 4]};"></span>${esc(s.code)} ${esc(s.name)}</span>`)
      .join("");

    const rowsDef = [
      ["現價 (HKD)", (s) => `<strong>${fmtHkdPrice(s.rawClose)}</strong>`],
      ["1 日 / 20 日升跌", (s) => `${fmtPctDirect(s.chg1dPct, 2, true)} / ${fmtPctDirect(s.chg20dPct, 1, true)}`],
      ["60D 相對恒指", (s) => fmtPctDirect(s.rs60dVsHsi, 1, true)],
      ["20 日均成交額", (s) => `${fmtTurnoverM(s.avgTo20M, s.avgTurnover20dHkd)} (${LIQ_TIER_LABELS[s.liquidityTier] || "—"})`],
      ["每手股數 / 一手成本", (s) => `${isFiniteNum(s.lot) ? fmtInt(s.lot) : "—"} 股 · ${fmtLotCost(s.lotEntryCostHkd)}`],
      ["最小價差 %", (s) => (isFiniteNum(s.tickSizePct) ? `${s.tickSizePct.toFixed(2)}%` : "—")],
      ["市值 / 規模分層", (s) => `${isFiniteNum(s.mcapYi) ? `${s.mcapYi.toFixed(1)} 億港元` : "—"} · ${MCAP_TIER_LABELS[s.mcapTier] || "—"}`],
      ["PE / PB / 股息率", (s) => `${fmtNum(s.pe, 1)} / ${fmtNum(s.pb, 2)} / ${isFiniteNum(s.divYield) ? `${s.divYield.toFixed(2)}%` : "—"}`],
      ["可賣空資格", (s) => (s.shortSell ? "指定可賣空" : "否")],
      ["南向港股通 / 1D", (s) => {
        if (!s.sbEligible) return "非港股通";
        const hold = isFiniteNum(s.sbHoldingPct) ? `${s.sbHoldingPct.toFixed(2)}%` : "合資格";
        const d1 = isFiniteNum(s.sbNetInflow1dM) ? ` · ${fmtSbM(s.sbNetInflow1dM, true)}` : "";
        return `${hold}${d1}`;
      }],
      ["RSI(14) / 週線 RSI", (s) => `${fmtNum(s.rsi14, 1)} / ${fmtNum(s.weeklyRsi14, 1)}`],
      ["背馳 v2 狀態", (s) => {
        const txt = formatRsiDivSignal(s.rsiDivSignal);
        if (s.topDivWarning) return `<span class="stag topdiv">${esc(txt || "頂背馳警告")}</span>`;
        if (s.bottomDivSignal) return `<span class="stag botdiv">${esc(txt || "底背馳訊號")}</span>`;
        return esc(txt || "—");
      }],
      ["觸發策略", (s) => renderTriggerChips(normalizeStockArrays(s).trigStrats)],
      ["建議入場 / 止損", (s) => `${fmtHkdRawNum(s.suggestedEntry)} / ${fmtHkdRawNum(s.atrStop)}`],
      ["操作", (s) => `<div class="row-actions" style="justify-content:center;"><button type="button" class="btn-row" data-q-cmp-open="${esc(s.code)}">執行卡</button><button type="button" class="btn-act" data-q-cmp-modal-rm="${esc(s.code)}" style="padding:4px 8px;font-size:11.5px;">移除</button></div>`],
    ];

    const headerCells = `<th scope="col">比較項目</th>` + stocks.map((s) => `<th scope="col" class="q-th-center">${esc(s.code)}<br/><span style="font-weight:500;font-size:11px;">${esc(s.name)}</span></th>`).join("");
    const bodyRows = rowsDef.map(([lbl, fn]) => `<tr><th scope="row">${esc(lbl)}</th>${stocks.map((s) => `<td>${fn(s)}</td>`).join("")}</tr>`).join("");

    els.compareTbody.innerHTML = `<tr style="background:var(--surface-alt);">${headerCells}</tr>${bodyRows}`;
    state.compareHoverIdx = -1;
    if (!els.compareDialog.open) els.compareDialog.showModal();
    requestAnimationFrame(() => {
      drawCompareChart();
      updateCompareHud(-1);
    });
  }

  /* ===== Trade Execution & 2,000-Bar Mini-Backtest Drawer ===== */
  function syncDrawerCompareButton() {
    if (!state.activeDrawerCode) return;
    const inList = state.compareCodes.includes(state.activeDrawerCode);
    els.drawerBtnCompare.textContent = inList ? "移出對比清單" : "加入對比";
  }

  function openStockDrawer(code) {
    const stock = getStockByCode(code);
    if (!stock) return;
    state.activeDrawerCode = code;

    const c1Cls = isFiniteNum(stock.chg1dPct) ? (stock.chg1dPct > 0 ? "up" : stock.chg1dPct < 0 ? "down" : "") : "";
    const sbNote = stock.sbEligible
      ? `<span>港股通${isFiniteNum(stock.sbHoldingPct) ? ` ${stock.sbHoldingPct.toFixed(2)}%` : ""}${isFiniteNum(stock.sbNetInflow1dM) ? `（1D ${fmtSbM(stock.sbNetInflow1dM, true)}）` : ""}</span>`
      : "";
    els.drawerTitle.textContent = `${stock.code} ${stock.name}`;
    els.drawerSub.innerHTML = `
      <span>現價 <strong>${fmtHkdPrice(stock.rawClose)}</strong></span>
      <span class="${c1Cls}" style="color:${c1Cls === "up" ? "#86efac" : c1Cls === "down" ? "#fca5a5" : "#e2e8f0"};">${fmtPctDirect(stock.chg1dPct, 2, true)}</span>
      <span>${esc(stock.category || "港股主板")}</span>
      <span>資料日 ${esc(stock.asOfDate || "—")}</span>
      ${sbNote}
    `;
    els.drawerBadges.innerHTML =
      buildTrapBadges(stock, 8) +
      renderTriggerChips(normalizeStockArrays(stock).trigStrats);

    syncDrawerCompareButton();

    // Mount Trade Card module
    els.drawerTradeMount.innerHTML = "";
    if (window.HKEXTradeCard && typeof window.HKEXTradeCard.renderTradeCard === "function") {
      try {
        window.HKEXTradeCard.renderTradeCard(els.drawerTradeMount, stock, {});
      } catch (err) {
        els.drawerTradeMount.innerHTML = `<p class="q-muted-note">交易執行卡渲染失敗：${esc(err.message || err)}</p>`;
      }
    } else {
      els.drawerTradeMount.innerHTML = `<p class="q-muted-note">交易執行卡模組尚未載入。</p>`;
    }

    // Mount 2,000-bar Mini-Backtest module
    if (state.miniBtHandle && typeof state.miniBtHandle.destroy === "function") {
      try { state.miniBtHandle.destroy(); } catch (_) {}
      state.miniBtHandle = null;
    }
    els.drawerBtMount.innerHTML = "";
    if (window.HKEXMiniBacktest && typeof window.HKEXMiniBacktest.renderMiniBacktest === "function") {
      try {
        state.miniBtHandle = window.HKEXMiniBacktest.renderMiniBacktest(els.drawerBtMount, stock, state.summary) || null;
      } catch (err) {
        els.drawerBtMount.innerHTML = `<p class="q-muted-note">迷你回測模組啟動失敗：${esc(err.message || err)}</p>`;
      }
    } else {
      els.drawerBtMount.innerHTML = `<p class="q-muted-note">2,000 日迷你回測模組尚未載入。</p>`;
    }

    if (!els.drawerDialog.open) els.drawerDialog.showModal();
  }

  /* ===== Tab 2: Strategy Backtest Lab ===== */
  function renderLabMetaAndDisclosure() {
    const meta = (state.summary && state.summary.meta) || {};
    const sp = meta.splits || {};
    els.labMetaSub.textContent =
      `樣本內 IS：${sp.isStart || "—"} 至 ${sp.isEnd || "—"} · 淨化隔離：${sp.purgeDays ?? 60} 日 · 樣本外 OOS：${sp.oosStart || "—"} 至 ${sp.oosEnd || "—"} · 多重檢定試驗數 N=${meta.totalTrialsN ?? 24} · 法定雙邊費率：${isFiniteNum(meta.statutoryRoundTripRate2026) ? (meta.statutoryRoundTripRate2026 * 100).toFixed(4) : "0.2254"}% · 2A 無 1 港元股價下限（含 ${fmtInt(meta.sub1HkdStocksInUniverse)} 隻低於 1 港元股）`;

    els.labSurvivorship.innerHTML =
      `<strong>倖存者偏差與研究限制聲明：</strong>${esc(meta.survivorshipDisclosureZh || "本回測僅涵蓋現行港交所主板名單，未包含歷史除牌或私有化股份，判讀時應著重樣本外相對基準表現與成本壓力測試。")}`;

    // Anomaly summary
    const anom = meta.anomalySummary || {};
    const byType = anom.byType || {};
    const items = Object.keys(byType)
      .map((k) => `<div class="q-anomaly-item"><span>${esc(ANOMALY_LABELS[k] || k)}</span><strong>${fmtInt(byType[k])}</strong></div>`)
      .join("");
    els.labAnomalyPanel.innerHTML = `
      <div class="q-section-head">
        <h2>企業行動乘法復權異常稽核摘要</h2>
        <span class="q-muted-note">總標記異常：${fmtInt(anom.total)} 筆（復權方法：${esc(meta.adjustmentMethod || "multiplicative_total_return")}）</span>
      </div>
      <div class="q-anomaly-grid">${items || `<p class="q-muted-note">無異常摘要資料。</p>`}</div>
    `;
  }

  /* ===== Tab 2 v2 Extras: Portfolio Simulator & Delisted Archive ===== */
  function mountPortfolioSimulator() {
    if (!els.labPortfolioPanel || !state.portfolioTape || !state.summary) return;
    if (state.portfolioSimHandle && typeof state.portfolioSimHandle.destroy === "function") {
      try { state.portfolioSimHandle.destroy(); } catch (_) {}
      state.portfolioSimHandle = null;
    }
    if (!window.HKEXPortfolioSim || typeof window.HKEXPortfolioSim.renderPortfolioSimulator !== "function") {
      els.labPortfolioPanel.innerHTML = `<p class="q-muted-note">組合層模擬器模組（./portfolio-sim.js）尚未載入。</p>`;
      return;
    }
    try {
      state.portfolioSimHandle = window.HKEXPortfolioSim.renderPortfolioSimulator(
        els.labPortfolioPanel,
        state.portfolioTape,
        state.summary,
        { costBps: state.costBps }
      ) || null;
    } catch (err) {
      els.labPortfolioPanel.innerHTML = `<p class="q-muted-note">組合層模擬器初始化失敗：${esc(err.message || err)}</p>`;
    }
  }

  function renderDelistedRows() {
    if (!els.labDelistedPanel || !state.delistedArchive) return;
    const arch = state.delistedArchive;
    const searchEl = els.labDelistedPanel.querySelector("#q-delisted-search");
    const winEl = els.labDelistedPanel.querySelector("#q-delisted-window");
    const tbody = els.labDelistedPanel.querySelector("#q-delisted-tbody");
    const cntEl = els.labDelistedPanel.querySelector("#q-delisted-match-cnt");
    if (!tbody) return;

    const q = searchEl ? searchEl.value.trim().toLowerCase() : "";
    const win = winEl ? winEl.value : "2024_2026";
    const list = Array.isArray(arch.delisted) ? arch.delisted : [];

    const filtered = list.filter((r) => {
      if (win === "2024_2026") {
        if (!r.lastTradingDate || r.lastTradingDate < "2024-01-01") return false;
      } else if (win === "2018_2026") {
        if (!r.inBacktestWindow) return false;
      } else if (win === "with_hist") {
        if (!r.hasTencentHistory) return false;
      }
      if (q) {
        const hay = `${r.code || ""} ${r.nameZh || ""} ${r.nameEn || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    filtered.sort((a, b) => {
      const da = a.lastTradingDate || "";
      const db = b.lastTradingDate || "";
      if (da !== db) return db.localeCompare(da);
      return collator.compare(a.code || "", b.code || "");
    });

    const shown = filtered.slice(0, 120);
    if (cntEl) {
      cntEl.textContent = filtered.length > shown.length
        ? `顯示最近 ${shown.length} / ${fmtInt(filtered.length)} 隻退市股（請輸入代號或名稱縮小範圍）`
        : `符合條件：${fmtInt(filtered.length)} 隻退市股`;
    }

    tbody.innerHTML = shown.length
      ? shown.map((r) => {
          const histLbl = r.hasTencentHistory === true ? "有" : (r.hasTencentHistory === false ? "無" : "待探測");
          const closeTxt = isFiniteNum(r.lastClose) ? fmtHkdRawNum(r.lastClose) : "—";
          return `<tr>
            <th scope="row">${esc(r.code)}</th>
            <td>${esc(r.nameZh || r.nameEn || r.code)}</td>
            <td>${esc(r.lastTradingDate || "—")}</td>
            <td>${closeTxt}</td>
            <td>${esc(histLbl)}</td>
          </tr>`;
        }).join("")
      : `<tr><td colspan="5" style="text-align:center;">目前篩選條件下無對應退市股紀錄</td></tr>`;
  }

  function renderDelistedArchive() {
    if (!els.labDelistedPanel) return;
    const arch = state.delistedArchive;
    if (!arch) {
      els.labDelistedPanel.innerHTML = `<p class="q-muted-note">退市股歸檔數據暫不可用。</p>`;
      return;
    }
    const meta = arch.meta || {};
    const reused = Array.isArray(arch.reusedCodes) ? arch.reusedCodes : [];
    const longSusp = Array.isArray(arch.longSuspendedWatch) ? arch.longSuspendedWatch : [];
    const dailyRm = Array.isArray(arch.dailyRemoved) ? arch.dailyRemoved : [];

    const reusedHtml = reused.length
      ? `<div class="q-delisted-note"><strong>代碼重用碰撞防護：</strong>已偵測並排除 ${fmtInt(reused.length)} 個重用代號（${esc(reused.slice(0, 12).join("、"))}${reused.length > 12 ? "…" : ""}），避免誤將現行活躍公司當作退市股納入歷史回測。</div>`
      : "";

    const longSuspRows = longSusp.slice(0, 60).map((s) => `<tr>
      <th scope="row">${esc(s.code)}</th>
      <td>${esc(s.name || s.code)}</td>
      <td>${esc(s.lastTradingDate || "—")}</td>
      <td>${fmtInt(s.staleDays)} 日</td>
      <td>${isFiniteNum(s.lastClose) ? fmtHkdRawNum(s.lastClose) : "—"}</td>
    </tr>`).join("");

    const dailyRmRows = dailyRm.slice(0, 60).map((s) => `<tr>
      <th scope="row">${esc(s.code)}</th>
      <td>${esc(s.lastKnownName || s.code)}</td>
      <td>${esc(s.firstMissingDate || "—")}</td>
      <td>${esc(s.lastAsOfDate || "—")}</td>
      <td>${isFiniteNum(s.lastKnownClose) ? fmtHkdRawNum(s.lastKnownClose) : "—"}</td>
    </tr>`).join("");

    const survAudit = state.summary && state.summary.survivorshipAudit ? state.summary.survivorshipAudit : null;
    let survHtml = "";
    if (survAudit) {
      const deltas = Array.isArray(survAudit.strategyDeltas) ? survAudit.strategyDeltas : [];
      const top4Ids = ["F7b_RS_NEW_HIGH", "F1b_MINERVINI_S2_RG", "F7a_XS_RS_MOM", "F6b_MTF_WK_RSI50_SQZ"];
      const picked = top4Ids.map((id) => deltas.find((d) => d.id === id)).filter(Boolean);
      const rows = (picked.length ? picked : deltas.slice(0, 4)).map((d) => {
        const baseStr = isFiniteNum(d.activeOosE50) ? `${(d.activeOosE50 * 100 >= 0 ? "+" : "")}${(d.activeOosE50 * 100).toFixed(2)}%` : "—";
        const curStr = isFiniteNum(d.withDelistedOosE50) ? `${(d.withDelistedOosE50 * 100 >= 0 ? "+" : "")}${(d.withDelistedOosE50 * 100).toFixed(2)}%` : "—";
        const deltaStr = isFiniteNum(d.deltaBps) ? `${d.deltaBps > 0 ? "+" : ""}${d.deltaBps.toFixed(1)} bps` : "—";
        const dCls = isFiniteNum(d.deltaBps) ? (d.deltaBps >= 0 ? "up" : "down") : "";
        return `<tr>
          <th scope="row">${esc(d.id)}</th>
          <td>${esc(baseStr)}</td>
          <td>${esc(curStr)}</td>
          <td class="${dCls}"><strong>${esc(deltaStr)}</strong></td>
          <td>${fmtInt(d.delistedOosTrades)} / ${fmtInt(d.delistedLastBarOos)}</td>
        </tr>`;
      }).join("");

      survHtml = `
        <div class="q-surv-audit-box" id="q-surv-audit-box">
          <div class="q-surv-audit-head">
            <h3>倖存者偏差實證對照（僅現役 vs 含已除牌主板股）</h3>
            <span class="q-muted-note">已納入非重用除牌股 ${fmtInt(survAudit.delistedLoadedCount)} 隻 · 合格流動性 ${fmtInt(survAudit.delistedEligibleCount)} 隻 · OOS 退市股交易 ${fmtInt(survAudit.totalDelistedTradesOos)} 筆（delisted_last_bar 強制平倉 ${fmtInt(survAudit.totalDelistedLastBarOos)} 筆）</span>
          </div>
          ${rows ? `<div class="table-wrap q-delisted-table-wrap" tabindex="0" role="region" aria-label="倖存者偏差實證對照表">
            <table class="screener-table q-mini-table q-delisted-table q-surv-audit-table">
              <thead>
                <tr>
                  <th scope="col">核心策略</th>
                  <th scope="col">僅現役 E50</th>
                  <th scope="col">含退市股 E50</th>
                  <th scope="col">差額 (bps)</th>
                  <th scope="col">OOS 退市 / 強平</th>
                </tr>
              </thead>
              <tbody>${rows}</tbody>
            </table>
          </div>` : ""}
        </div>
      `;
    }

    els.labDelistedPanel.innerHTML = `
      <div class="q-section-head">
        <div>
          <h2>退市股與長期停牌歸檔追蹤（倖存者偏差緩解）</h2>
          <span class="q-muted-note">官方來源：HKEXnews 除牌及不活躍證券名單（inactivestock_sehk_c.json）· 更新：${esc(meta.updatedAtHkt || "—")}</span>
        </div>
        <span class="q-muted-note">防呆機制：排除重用代碼 · 每日增量差異歸檔</span>
      </div>
      <div class="q-delisted-stats">
        <div class="q-anomaly-item"><span>官方除牌名單</span><strong>${fmtInt(meta.totalRegistryDelisted)}</strong></div>
        <div class="q-anomaly-item"><span>保留歷史 K 線</span><strong>${fmtInt(meta.withTencentHistoryCount)}</strong></div>
        <div class="q-anomaly-item"><span>落入回測窗口 (2018+)</span><strong>${fmtInt(meta.inBacktestWindowCount)}</strong></div>
        <div class="q-anomaly-item"><span>排除代碼重用</span><strong>${fmtInt(meta.reusedCodeCount)}</strong></div>
        <div class="q-anomaly-item"><span>每日新增除牌追蹤</span><strong>${fmtInt(meta.dailyRemovedCount)}</strong></div>
        <div class="q-anomaly-item"><span>長期停牌警示 (≥30日)</span><strong>${fmtInt(meta.longSuspendedCount)}</strong></div>
      </div>
      ${survHtml}
      ${reusedHtml}
      <div class="q-delisted-toolbar">
        <div class="q-delisted-search-wrap">
          <label for="q-delisted-search" class="sr-only">搜尋退市股代號或名稱</label>
          <input type="search" id="q-delisted-search" class="ctrl-input" placeholder="搜尋退市股代號或名稱（如 00011、03333）" autocomplete="off" />
        </div>
        <div class="q-delisted-win-wrap">
          <label for="q-delisted-window" class="sr-only">退市股時間窗口</label>
          <select id="q-delisted-window" class="ctrl-select q-compact-select">
            <option value="2024_2026" selected>近期退市（2024–2026）</option>
            <option value="2018_2026">回測窗口內（2018–2026）</option>
            <option value="with_hist">所有保留歷史 K 線</option>
            <option value="all">全部名單</option>
          </select>
        </div>
        <span class="q-muted-note" id="q-delisted-match-cnt"></span>
      </div>
      <div class="table-wrap q-delisted-table-wrap" tabindex="0" role="region" aria-labelledby="q-delisted-caption">
        <table class="screener-table q-mini-table q-delisted-table">
          <caption id="q-delisted-caption" class="sr-only">港股官方除牌及不活躍股份歸檔列表。</caption>
          <thead>
            <tr>
              <th scope="col">代號</th>
              <th scope="col">名稱</th>
              <th scope="col">最後交易日</th>
              <th scope="col">最後收市價 (HKD)</th>
              <th scope="col">歷史 K 線</th>
            </tr>
          </thead>
          <tbody id="q-delisted-tbody"></tbody>
        </table>
      </div>
      ${longSusp.length ? `<details class="q-delisted-sub">
        <summary>長期停牌／陳舊監察清單（≥30 日，共 ${fmtInt(longSusp.length)} 隻，顯示前 ${Math.min(60, longSusp.length)} 隻）</summary>
        <div class="table-wrap q-delisted-table-wrap" tabindex="0" role="region" aria-label="長期停牌監察表">
          <table class="screener-table q-mini-table q-delisted-table">
            <thead><tr><th scope="col">代號</th><th scope="col">名稱</th><th scope="col">最後成交日</th><th scope="col">停牌/陳舊</th><th scope="col">最後收市價</th></tr></thead>
            <tbody>${longSuspRows}</tbody>
          </table>
        </div>
      </details>` : ""}
      ${dailyRm.length ? `<details class="q-delisted-sub">
        <summary>每日增量除牌／移除差異紀錄（共 ${fmtInt(dailyRm.length)} 隻）</summary>
        <div class="table-wrap q-delisted-table-wrap" tabindex="0" role="region" aria-label="每日移除差異表">
          <table class="screener-table q-mini-table q-delisted-table">
            <thead><tr><th scope="col">代號</th><th scope="col">最後已知名稱</th><th scope="col">首次移除日</th><th scope="col">最後資料日</th><th scope="col">最後收市價</th></tr></thead>
            <tbody>${dailyRmRows}</tbody>
          </table>
        </div>
      </details>` : ""}
    `;
    renderDelistedRows();
  }

  async function loadLabExtras() {
    const needTape = !state.portfolioTape && !state.portfolioLoading && els.labPortfolioPanel;
    const needArch = !state.delistedArchive && !state.delistedLoading && els.labDelistedPanel;
    if (!needTape && !needArch) return;

    const tasks = [];
    if (needTape) {
      state.portfolioLoading = true;
      els.labPortfolioPanel.innerHTML = `<div class="q-muted-note">正在按需載入 OOS 組合交易磁帶…</div>`;
      tasks.push(
        fetch("../data/hkex-portfolio-oos-trades.json", { cache: "no-cache" })
          .then((res) => {
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            return res.json();
          })
          .then((data) => {
            state.portfolioTape = data;
            mountPortfolioSimulator();
          })
          .catch((err) => {
            if (els.labPortfolioPanel) {
              els.labPortfolioPanel.innerHTML = `<p class="q-muted-note">組合模擬交易磁帶尚未就緒或載入失敗（${esc(err.message || err)}）。</p>`;
            }
          })
          .finally(() => {
            state.portfolioLoading = false;
          })
      );
    }
    if (needArch) {
      state.delistedLoading = true;
      els.labDelistedPanel.innerHTML = `<div class="q-muted-note">正在載入退市股與長期停牌歸檔…</div>`;
      tasks.push(
        fetch("../data/hkex-delisted-archive.json", { cache: "no-cache" })
          .then((res) => {
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            return res.json();
          })
          .then((data) => {
            state.delistedArchive = data;
            renderDelistedArchive();
          })
          .catch((err) => {
            if (els.labDelistedPanel) {
              els.labDelistedPanel.innerHTML = `<p class="q-muted-note">退市股歸檔尚未就緒或載入失敗（${esc(err.message || err)}）。</p>`;
            }
          })
          .finally(() => {
            state.delistedLoading = false;
          })
      );
    }
    await Promise.allSettled(tasks);
  }

  function renderLabBaselines() {
    const base = (state.summary && state.summary.baselines) || {};
    const defs = [
      { key: "hsi", title: "恒生指數 (HSI)", note: "港股大市價格基準" },
      { key: "tracker_02800", title: "盈富基金 (02800)", note: "可交易恒指 ETF 基準" },
      { key: "equal_weight_liquid", title: "等權流動性池", note: "≥1,000萬港元池等權基準" },
      { key: "random_entry_null", title: "隨機進場零假設", note: "同成本結構隨機抽樣", isNull: true },
    ];
    els.labBaselines.innerHTML = defs
      .map((d) => {
        const obj = base[d.key];
        if (!obj) return "";
        const oo = obj.oos || obj.oosMetrics || obj;
        const isM = obj.is || obj.isMetrics || {};
        const bigVal = d.isNull ? oo.netExpectancy : oo.totalReturn;
        const bigCls = isFiniteNum(bigVal) ? (bigVal >= 0 ? "up" : "down") : "";
        return `<div class="q-base-card${d.isNull ? " null-model" : ""}">
          <div class="q-base-title">${esc(d.title)}</div>
          <div class="q-muted-note">${esc(d.note)}</div>
          <div class="q-base-big ${bigCls}">${d.isNull ? `OOS 淨期望 ${fmtPctFromRatio(bigVal, 2)}` : `OOS ${fmtPctFromRatio(bigVal, 1)}`}</div>
          <div class="q-base-meta">
            <span>CAGR：<strong>${fmtPctFromRatio(oo.cagr, 1)}</strong></span>
            <span>Sharpe：<strong>${fmtNum(oo.sharpe, 2)}</strong></span>
            <span>最大回撤：<strong>${fmtPctFromRatio(oo.maxDrawdown, 1, false)}</strong></span>
            <span>勝率：<strong>${fmtPctFromRatio(oo.winRate, 1, false)}</strong></span>
            <span>${d.isNull ? `樣本數：<strong>${fmtInt(oo.nTrades)}</strong>` : `交易日：<strong>${fmtInt(oo.tradingDays)}</strong>`}</span>
            <span>IS 對照：<strong>${d.isNull ? fmtPctFromRatio(isM.netExpectancy, 2) : fmtPctFromRatio(isM.totalReturn, 1)}</strong></span>
          </div>
        </div>`;
      })
      .join("");
  }

  function renderLabRiskSignals() {
    const rs = (state.summary && state.summary.riskSignals) || {};
    const bear = rs.hsiBearRegimeFwd20d || {};
    const bull = rs.hsiBullRegimeFwd20d || {};
    const topDiv = rs.rsiTopDivergenceOos || {};
    const t10 = topDiv.fwd10d || {};
    const t20 = topDiv.fwd20d || {};

    els.labRiskSignals.innerHTML = `
      <div class="q-risk-card bear">
        <div class="q-risk-title">恒指熊市體制前瞻 20 日</div>
        <div class="q-risk-val down">${fmtPctFromRatio(bear.avgReturn, 2)}</div>
        <div class="q-risk-foot">下跌比例 <strong>${fmtPctFromRatio(bear.negRate, 1, false)}</strong> · 樣本 ${fmtInt(bear.count)} 股日</div>
      </div>
      <div class="q-risk-card bull">
        <div class="q-risk-title">恒指牛市體制前瞻 20 日</div>
        <div class="q-risk-val up">${fmtPctFromRatio(bull.avgReturn, 2)}</div>
        <div class="q-risk-foot">下跌比例 <strong>${fmtPctFromRatio(bull.negRate, 1, false)}</strong> · 樣本 ${fmtInt(bull.count)} 股日</div>
      </div>
      <div class="q-risk-card warn">
        <div class="q-risk-title">RSI v2 頂背馳 OOS 前瞻 10 日</div>
        <div class="q-risk-val ${isFiniteNum(t10.avgReturn) && t10.avgReturn < 0 ? "down" : ""}">${fmtPctFromRatio(t10.avgReturn, 2)}</div>
        <div class="q-risk-foot">下跌比例 <strong>${fmtPctFromRatio(t10.negRate, 1, false)}</strong> · 樣本 ${fmtInt(t10.count)} 訊號</div>
      </div>
      <div class="q-risk-card warn">
        <div class="q-risk-title">RSI v2 頂背馳 OOS 前瞻 20 日</div>
        <div class="q-risk-val ${isFiniteNum(t20.avgReturn) && t20.avgReturn < 0 ? "down" : ""}">${fmtPctFromRatio(t20.avgReturn, 2)}</div>
        <div class="q-risk-foot">下跌比例 <strong>${fmtPctFromRatio(t20.negRate, 1, false)}</strong> · 樣本 ${fmtInt(t20.count)} 訊號</div>
      </div>
    `;
  }

  function getLabSortVal(st, key) {
    const oo = getMetricsForCost(st.oosMetrics, state.costBps);
    const isM = getMetricsForCost(st.isMetrics, state.costBps);
    const ca = st.concentrationAudit || {};
    switch (key) {
      case "id": return st.id || "";
      case "promotionRank": return PROMO_RANK[st.promotionStatus] || 0;
      case "nTrades": return isFiniteNum(oo.nTrades) ? oo.nTrades : null;
      case "netExpectancy": return isFiniteNum(oo.netExpectancy) ? oo.netExpectancy : null;
      case "dsr": return isFiniteNum(st.dsr) ? st.dsr : null;
      case "neweyWestTstat": return isFiniteNum(st.neweyWestTstat) ? st.neweyWestTstat : null;
      case "winRate": return isFiniteNum(oo.winRate) ? oo.winRate : null;
      case "profitFactor": return isFiniteNum(oo.profitFactor) ? oo.profitFactor : null;
      case "maxDrawdown": return isFiniteNum(oo.maxDrawdown) ? oo.maxDrawdown : null;
      case "distinctStocks": return isFiniteNum(ca.distinctStocks) ? ca.distinctStocks : null;
      case "stockConc": return isFiniteNum(ca.maxSingleStockPnlShare) ? ca.maxSingleStockPnlShare : null;
      case "yearConc": return isFiniteNum(ca.maxSingleYearPnlShare) ? ca.maxSingleYearPnlShare : null;
      case "isNetExp": return isFiniteNum(isM.netExpectancy) ? isM.netExpectancy : null;
      default: return null;
    }
  }

  function renderLabLeaderboard() {
    const all = (state.summary && Array.isArray(state.summary.strategies)) ? state.summary.strategies : [];
    const bps = state.costBps;
    els.labCostIndicator.textContent = `目前顯示雙邊交易成本：${(bps / 100).toFixed(2)}%（${bps} bps）· 點擊任一策略檢視 2A 價格分層、市值分層與體制明細`;

    const filtered = all.filter((st) => {
      if (state.labFamily !== "ALL" && st.family !== state.labFamily) return false;
      if (state.labTier !== "ALL" && st.promotionStatus !== state.labTier) return false;
      return true;
    });

    const factor = state.labSortDir === "asc" ? 1 : -1;
    filtered.sort((a, b) => {
      if (state.labSortKey === "id") return factor * collator.compare(a.id, b.id);
      const va = getLabSortVal(a, state.labSortKey);
      const vb = getLabSortVal(b, state.labSortKey);
      if (va === null && vb === null) return collator.compare(a.id, b.id);
      if (va === null) return 1;
      if (vb === null) return -1;
      if (va === vb) return collator.compare(a.id, b.id);
      return factor * (va - vb);
    });

    if (!state.selectedLabStrategyId && filtered.length) {
      state.selectedLabStrategyId = filtered[0].id;
    }

    const dirAttr = state.labSortDir === "asc" ? "ascending" : "descending";
    for (const th of els.labTable.querySelectorAll("thead th[data-lab-sort]")) {
      if (th.dataset.labSort === state.labSortKey) th.setAttribute("aria-sort", dirAttr);
      else th.removeAttribute("aria-sort");
    }

    els.labTbody.innerHTML = filtered
      .map((st) => {
        const oo = getMetricsForCost(st.oosMetrics, bps);
        const isM = getMetricsForCost(st.isMetrics, bps);
        const ca = st.concentrationAudit || {};
        const expCls = isFiniteNum(oo.netExpectancy) ? (oo.netExpectancy >= 0 ? "up" : "down") : "";
        const isCls = isFiniteNum(isM.netExpectancy) ? (isM.netExpectancy >= 0 ? "up" : "down") : "";
        const tCls = isFiniteNum(st.neweyWestTstat) ? (st.neweyWestTstat >= 1.96 ? "up" : st.neweyWestTstat < 0 ? "down" : "") : "";
        const sel = st.id === state.selectedLabStrategyId;
        const horizonLbl = st.horizon === "short_3_15d" ? "短線 3–15D" : "中線 15–60D";
        return `<tr class="${sel ? "q-row-selected" : ""}" data-lab-pick="${esc(st.id)}">
          <th scope="row">
            <div class="row-head-top">
              <span class="mkt-tag HK">${esc(st.family)}</span>
              <span class="row-code">${esc(st.id)}</span>
            </div>
            <div style="font-size:11.5px;color:var(--text-sec);margin-top:2px;">${esc(st.nameZh)}</div>
            <div class="signal-tags">
              <span class="stag">${esc(horizonLbl)}</span>
              ${st.regimeGated ? `<span class="stag info">熊市防守</span>` : `<span class="stag">無體制</span>`}
            </div>
          </th>
          <td>${renderPromoBadge(st.promotionStatus, st.promotionLabelZh)}</td>
          <td>${fmtInt(oo.nTrades)}</td>
          <td class="${expCls}"><strong>${fmtPctFromRatio(oo.netExpectancy, 2)}</strong></td>
          <td><strong>${fmtNum(st.dsr, 2)}</strong></td>
          <td class="${tCls}">${isFiniteNum(st.neweyWestTstat) ? `${st.neweyWestTstat >= 0 ? "+" : ""}${st.neweyWestTstat.toFixed(2)}` : "—"}</td>
          <td>${fmtPctFromRatio(oo.winRate, 1, false)}</td>
          <td>${fmtNum(oo.profitFactor, 2)}</td>
          <td class="down">${fmtPctFromRatio(oo.maxDrawdown, 1, false)}</td>
          <td>${fmtInt(ca.distinctStocks)}</td>
          <td>
            ${fmtPctFromRatio(ca.maxSingleStockPnlShare, 1, false)}
            <span class="q-sub-val">${esc(ca.topStockCode || "")}</span>
          </td>
          <td>
            ${fmtPctFromRatio(ca.maxSingleYearPnlShare, 1, false)}
            <span class="q-sub-val">${esc(ca.topYear || "")}</span>
          </td>
          <td class="${isCls}">${fmtPctFromRatio(isM.netExpectancy, 2)}</td>
          <td class="q-th-center"><button type="button" class="btn-row" data-lab-pick="${esc(st.id)}">查看明細</button></td>
        </tr>`;
      })
      .join("");

    renderLabDetail();
  }

  function renderBreakdownTable(title, breakdownObj, labelMap, keysOrder) {
    const rows = keysOrder
      .filter((k) => breakdownObj && breakdownObj[k])
      .map((k) => {
        const b = breakdownObj[k];
        const cls = isFiniteNum(b.netExpectancy) ? (b.nTrades > 0 ? (b.netExpectancy >= 0 ? "up" : "down") : "") : "";
        const barW = isFiniteNum(b.netExpectancy) ? Math.min(100, Math.abs(b.netExpectancy) * 100 * 14) : 0;
        const barCls = isFiniteNum(b.netExpectancy) && b.netExpectancy >= 0 ? "pos" : "neg";
        return `<tr>
          <td>${esc(labelMap[k] || k)}</td>
          <td>${fmtInt(b.nTrades)}</td>
          <td>${b.nTrades > 0 ? fmtPctFromRatio(b.winRate, 1, false) : "—"}</td>
          <td>${b.nTrades > 0 ? fmtNum(b.profitFactor, 2) : "—"}</td>
          <td class="${cls}">
            ${b.nTrades > 0 ? fmtPctFromRatio(b.netExpectancy, 2) : "—"}
            ${b.nTrades > 0 ? `<div class="q-bar-track"><div class="q-bar-fill ${barCls}" style="width:${barW.toFixed(1)}%;"></div></div>` : ""}
          </td>
          <td>${b.nTrades > 0 ? fmtNum(b.sharpe, 2) : "—"}</td>
        </tr>`;
      })
      .join("");

    return `<div class="q-detail-box">
      <h3>${esc(title)}</h3>
      <table class="q-mini-table">
        <thead><tr><th>分層</th><th>筆數</th><th>勝率</th><th>PF</th><th>淨期望 (50bps)</th><th>Sharpe</th></tr></thead>
        <tbody>${rows || `<tr><td colspan="6" style="text-align:center;">無分層數據</td></tr>`}</tbody>
      </table>
    </div>`;
  }

  function renderLabDetail() {
    const st = state.strategyById.get(state.selectedLabStrategyId);
    if (!st) {
      els.labDetailPanel.innerHTML = `<p class="q-muted-note">點擊上方排行榜任一策略以檢視分層與稽核明細。</p>`;
      return;
    }

    const ptb = st.priceTierBreakdown || {};
    const lt1 = ptb.lt_1_hkd || { nTrades: 0, netExpectancy: 0, winRate: 0 };
    const gte1Keys = ["1_to_5_hkd", "5_to_20_hkd", "gte_20_hkd"];
    let gte1Trades = 0;
    let gte1ExpSum = 0;
    let gte1WinSum = 0;
    for (const k of gte1Keys) {
      const b = ptb[k];
      if (b && isFiniteNum(b.nTrades) && b.nTrades > 0) {
        gte1Trades += b.nTrades;
        gte1ExpSum += (isFiniteNum(b.netExpectancy) ? b.netExpectancy : 0) * b.nTrades;
        gte1WinSum += (isFiniteNum(b.winRate) ? b.winRate : 0) * b.nTrades;
      }
    }
    const gte1Exp = gte1Trades > 0 ? gte1ExpSum / gte1Trades : null;
    const gte1Win = gte1Trades > 0 ? gte1WinSum / gte1Trades : null;

    const checks = st.promotionChecks || {};
    const gatesHtml = Object.keys(GATE_LABELS)
      .map((k) => {
        const pass = Boolean(checks[k]);
        return `<li><span>${esc(GATE_LABELS[k])}</span><span class="${pass ? "ck-pass" : "ck-fail"}">${pass ? "通過 ✓" : "未達 ✕"}</span></li>`;
      })
      .join("");

    const dsrD = st.dsrDetails || {};
    const oo = st.oosMetrics || {};
    const extraAuditRows = [
      isFiniteNum(st.neweyWestTstatVsHsi)
        ? `<div class="level-item"><span>NW t 值（vs ${esc(st.neweyWestBenchmark || "HSI")}）</span><span>${fmtNum(st.neweyWestTstatVsHsi, 3)}</span></div>`
        : (st.neweyWestBenchmark
          ? `<div class="level-item"><span>NW 超額基準</span><span>${esc(st.neweyWestBenchmark)}</span></div>`
          : ""),
      isFiniteNum(dsrD.effectiveSampleSize)
        ? `<div class="level-item"><span>有效樣本數 N_eff</span><span>${fmtNum(dsrD.effectiveSampleSize, 1)}</span></div>`
        : "",
      isFiniteNum(dsrD.dsrEffective)
        ? `<div class="level-item"><span>有效樣本 DSR（N_eff）</span><span>${fmtNum(dsrD.dsrEffective, 4)}</span></div>`
        : "",
      isFiniteNum(oo.netExpectancyMicroCost)
        ? `<div class="level-item"><span>真實價位成本淨期望值</span><span class="${oo.netExpectancyMicroCost >= 0 ? "up" : "down"}">${fmtPctFromRatio(oo.netExpectancyMicroCost, 2)}</span></div>`
        : "",
      isFiniteNum(oo.delistingHaircut50Expectancy)
        ? `<div class="level-item"><span>退市 50% 折價壓力期望值</span><span class="${oo.delistingHaircut50Expectancy >= 0 ? "up" : "down"}">${fmtPctFromRatio(oo.delistingHaircut50Expectancy, 2)}</span></div>`
        : "",
    ].join("");
    els.labDetailPanel.innerHTML = `
      <div class="q-section-head">
        <div>
          <h2>${esc(st.id)} · ${esc(st.nameZh)} ${renderPromoBadge(st.promotionStatus, st.promotionLabelZh)}</h2>
          <span class="q-muted-note">最多持倉 ${fmtInt(st.maxHoldDays)} 日 · 止損 ${fmtNum(st.stopAtrMult, 1)}×ATR · 目標 ${fmtNum(st.targetRMult, 1)}R · ${st.regimeGated ? "熊市自動現金防守" : "全體制皆交易"}</span>
        </div>
        <button type="button" class="btn-act primary" data-lab-jump-quant="${esc(st.id)}">在 Tab 1 篩選今日觸發股 →</button>
      </div>

      <div class="q-2a-compare-strip">
        <div class="q-2a-compare-box">
          <strong>2A 低於 1 港元股（lt_1_hkd）OOS 表現：</strong>
          <span class="${lt1.nTrades > 0 ? (lt1.netExpectancy >= 0 ? "up" : "down") : ""}">
            ${lt1.nTrades > 0 ? fmtPctFromRatio(lt1.netExpectancy, 2) : "—"}
          </span>
          · 勝率 <strong>${lt1.nTrades > 0 ? fmtPctFromRatio(lt1.winRate, 1, false) : "—"}</strong> · 樣本 <strong>${fmtInt(lt1.nTrades)}</strong> 筆
        </div>
        <div class="q-2a-compare-box">
          <strong>1 港元及以上股（≥1 HKD 加權）OOS 表現：</strong>
          <span class="${gte1Exp != null ? (gte1Exp >= 0 ? "up" : "down") : ""}">
            ${gte1Exp != null ? fmtPctFromRatio(gte1Exp, 2) : "—"}
          </span>
          · 勝率 <strong>${gte1Win != null ? fmtPctFromRatio(gte1Win, 1, false) : "—"}</strong> · 樣本 <strong>${fmtInt(gte1Trades)}</strong> 筆
        </div>
      </div>

      <div class="q-detail-grid">
        ${renderBreakdownTable("2A 價格分層表現（含 <1 港元）", ptb, PRICE_TIER_LABELS, ["lt_1_hkd", "1_to_5_hkd", "5_to_20_hkd", "gte_20_hkd"])}
        ${renderBreakdownTable("市值規模分層表現", st.mcapTierBreakdown, MCAP_TIER_LABELS, ["large_cap", "mid_cap", "small_cap", "unknown"])}
        ${renderBreakdownTable("恒指大市體制矩陣", st.regimeBreakdown, REGIME_LABELS, ["bull", "sideways", "bear"])}
      </div>

      <div class="q-detail-grid">
        <div class="q-detail-box">
          <h3>三級實證推廣門檻稽核（11 項檢核）</h3>
          <ul class="q-gate-list">${gatesHtml}</ul>
        </div>
        <div class="q-detail-box">
          <h3>Deflated Sharpe Ratio (DSR) 技術細節</h3>
          <div class="level-kv">
            <div class="level-item"><span>DSR 機率值</span><span>${fmtNum(st.dsr, 4)}</span></div>
            <div class="level-item"><span>NW HAC t 值</span><span>${fmtNum(st.neweyWestTstat, 3)}</span></div>
            <div class="level-item"><span>單期 Sharpe</span><span>${fmtNum(dsrD.srPerPeriod, 4)}</span></div>
            <div class="level-item"><span>零假設門檻 SR0</span><span>${fmtNum(dsrD.sr0Threshold, 4)}</span></div>
            <div class="level-item"><span>偏態 Skew</span><span>${fmtNum(dsrD.skew, 3)}</span></div>
            <div class="level-item"><span>峰態 Kurtosis</span><span>${fmtNum(dsrD.pearsonKurtosis, 3)}</span></div>
            <div class="level-item"><span>Z 分數</span><span>${fmtNum(dsrD.zScore, 3)}</span></div>
            <div class="level-item"><span>觀測期數</span><span>${fmtInt(dsrD.nObs)}</span></div>
            ${extraAuditRows}
          </div>
        </div>
      </div>
    `;
  }

  /* ===== Safari closedby="any" Fallback for New Dialogs ===== */
  function attachDialogClosedByFallback(dialogEl) {
    if (!dialogEl) return;
    dialogEl.addEventListener("close", () => {
      dialogEl.returnValue = "";
    });
    if (!("closedBy" in HTMLDialogElement.prototype)) {
      const outside = (e) => {
        const r = dialogEl.getBoundingClientRect();
        return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      };
      let pressedOutside = false;
      dialogEl.addEventListener("pointerdown", (e) => {
        pressedOutside = outside(e);
      });
      dialogEl.addEventListener("pointerup", (e) => {
        if (pressedOutside && outside(e)) dialogEl.close();
      });
    }
  }

  /* ===== Event Bindings ===== */
  function bindEvents() {
    bindWorkbenchTabs();
    bindCsvInterceptor();
    attachDialogClosedByFallback(els.drawerDialog);
    attachDialogClosedByFallback(els.compareDialog);
    els.drawerDialog.addEventListener("close", () => {
      if (state.miniBtHandle && typeof state.miniBtHandle.destroy === "function") {
        try { state.miniBtHandle.destroy(); } catch (_) {}
        state.miniBtHandle = null;
      }
    });

    // Regime recommended strategy chips
    els.regimeBar.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-q-rec-strat]");
      if (!btn) return;
      const sid = btn.dataset.qRecStrat;
      const st = state.strategyById.get(sid);
      state.selectedFamily = st ? st.family : "ALL";
      state.selectedStrategyId = sid;
      renderStrategyChips();
      applyQuantFilters(true);
      announce(`已篩選推薦策略 ${sid}`);
    });

    // Southbound Top 10 net buy/sell chips -> jump to search
    if (els.southboundBar) {
      els.southboundBar.addEventListener("click", (e) => {
        const chip = e.target.closest("[data-q-sb-code]");
        if (!chip) return;
        const code = chip.dataset.qSbCode;
        state.selectedFamily = "ALL";
        state.selectedStrategyId = "ALL";
        state.search = code;
        els.qSearch.value = code;
        renderStrategyChips();
        applyQuantFilters(true);
        const card = document.getElementById("panel-quant").querySelector(".q-results-card");
        if (card) card.scrollIntoView({ behavior: "smooth", block: "nearest" });
        announce(`已篩選南向資金活躍股份 ${code}`);
      });
    }

    // F1-F7 chips & sub-variants
    els.strategyChips.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-q-family]");
      if (!btn) return;
      state.selectedFamily = btn.dataset.qFamily;
      state.selectedStrategyId = "ALL";
      renderStrategyChips();
      applyQuantFilters(true);
    });

    els.subvariantRow.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-q-strat]");
      if (!btn) return;
      state.selectedStrategyId = btn.dataset.qStrat;
      renderStrategyChips();
      applyQuantFilters(true);
    });

    // Price tier pills
    els.pricePills.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-q-price]");
      if (!btn) return;
      state.priceTier = btn.dataset.qPrice;
      for (const p of els.pricePills.querySelectorAll("[data-q-price]")) {
        p.classList.toggle("active", p.dataset.qPrice === state.priceTier);
      }
      applyQuantFilters(true);
    });

    // Search input (debounced for 2,473 rows)
    els.qSearch.addEventListener("input", () => {
      state.search = els.qSearch.value;
      clearTimeout(state.searchDebounceTimer);
      state.searchDebounceTimer = setTimeout(() => {
        applyQuantFilters(true);
      }, 120);
    });

    // Layer 1-6 selects
    els.qStale.addEventListener("change", () => {
      state.staleMode = els.qStale.value;
      els.qHideStaleChk.checked = state.staleMode === "hide";
      applyQuantFilters(true);
    });
    els.qHideStaleChk.addEventListener("change", () => {
      state.staleMode = els.qHideStaleChk.checked ? "hide" : "all";
      els.qStale.value = state.staleMode;
      applyQuantFilters(true);
    });
    els.qLiq.addEventListener("change", () => {
      state.liqTier = els.qLiq.value;
      applyQuantFilters(true);
    });
    els.qLotCost.addEventListener("change", () => {
      state.maxLotCost = parseFloat(els.qLotCost.value) || 0;
      applyQuantFilters(true);
    });
    els.qTickPct.addEventListener("change", () => {
      state.tickPctMode = els.qTickPct.value;
      applyQuantFilters(true);
    });
    els.qShort.addEventListener("change", () => {
      state.shortMode = els.qShort.value;
      applyQuantFilters(true);
    });
    els.qMcap.addEventListener("change", () => {
      state.mcapTier = els.qMcap.value;
      applyQuantFilters(true);
    });
    if (els.qSb) {
      els.qSb.addEventListener("change", () => {
        state.sbMode = els.qSb.value;
        applyQuantFilters(true);
      });
    }
    els.qDiv.addEventListener("change", () => {
      state.divMode = els.qDiv.value;
      applyQuantFilters(true);
    });

    // Reset Tab 1 filters
    els.qReset.addEventListener("click", () => {
      state.selectedFamily = "ALL";
      state.selectedStrategyId = "ALL";
      state.priceTier = "ALL";
      state.search = "";
      state.staleMode = "all";
      state.liqTier = "ALL";
      state.maxLotCost = 0;
      state.tickPctMode = "ALL";
      state.shortMode = "ALL";
      state.mcapTier = "ALL";
      state.sbMode = "ALL";
      state.divMode = "ALL";
      els.qSearch.value = "";
      els.qStale.value = "all";
      els.qHideStaleChk.checked = false;
      els.qLiq.value = "ALL";
      els.qLotCost.value = "0";
      els.qTickPct.value = "ALL";
      els.qShort.value = "ALL";
      els.qMcap.value = "ALL";
      if (els.qSb) els.qSb.value = "ALL";
      els.qDiv.value = "ALL";
      for (const p of els.pricePills.querySelectorAll("[data-q-price]")) {
        p.classList.toggle("active", p.dataset.qPrice === "ALL");
      }
      if (window.HKEXRuleBuilder && typeof window.HKEXRuleBuilder.createDefaultRuleSet === "function") {
        state.ruleSet = window.HKEXRuleBuilder.createDefaultRuleSet();
        mountRuleBuilder();
      }
      renderStrategyChips();
      applyQuantFilters(true);
      announce("已重置全部篩選條件（恢復全量顯示含低於 1 港元股份）");
    });

    // Sort select & table header buttons
    els.qSortSelect.addEventListener("change", () => {
      const [key, dir] = els.qSortSelect.value.split(":");
      state.sortKey = key || "triggeredCount";
      state.sortDir = dir === "asc" ? "asc" : "desc";
      applyQuantFilters(true);
    });

    els.qTable.tHead.addEventListener("click", (e) => {
      const th = e.target.closest("th[data-q-sort]");
      if (!th) return;
      const key = th.dataset.qSort;
      if (state.sortKey === key) {
        state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
      } else {
        state.sortKey = key;
        state.sortDir = key === "code" || key === "lotEntryCostHkd" || key === "tickSizePct" ? "asc" : "desc";
      }
      applyQuantFilters(true);
    });

    // Page size & pagination
    els.qPageSize.addEventListener("change", () => {
      state.pageSize = parseInt(els.qPageSize.value, 10) || 50;
      state.page = 1;
      renderQuantResults();
    });

    els.qPagination.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-q-page]");
      if (!btn || btn.disabled) return;
      state.page = parseInt(btn.dataset.qPage, 10) || 1;
      renderQuantResults();
      const topEl = document.getElementById("panel-quant").querySelector(".q-results-card");
      if (topEl) topEl.scrollIntoView({ behavior: "smooth", block: "start" });
    });

    // View mode toggle
    const setView = (mode) => {
      state.viewMode = mode === "grid" ? "grid" : "table";
      els.btnViewTable.classList.toggle("active", state.viewMode === "table");
      els.btnViewTable.setAttribute("aria-pressed", state.viewMode === "table" ? "true" : "false");
      els.btnViewGrid.classList.toggle("active", state.viewMode === "grid");
      els.btnViewGrid.setAttribute("aria-pressed", state.viewMode === "grid" ? "true" : "false");
      renderQuantResults();
    };
    els.btnViewTable.addEventListener("click", () => setView("table"));
    els.btnViewGrid.addEventListener("click", () => setView("grid"));

    // Delegate checkbox & row/card clicks inside Tab 1 results
    const handleResultsClick = (e) => {
      const chk = e.target.closest("input[data-q-cmp]");
      if (chk) {
        e.stopPropagation();
        const ok = toggleCompareCode(chk.dataset.qCmp);
        if (!ok) chk.checked = false;
        return;
      }
      if (e.target.closest("a")) return;
      const opener = e.target.closest("[data-q-open]");
      if (opener && opener.dataset.qOpen) {
        openStockDrawer(opener.dataset.qOpen);
      }
    };
    els.qTbody.addEventListener("click", handleResultsClick);
    els.qGridView.addEventListener("click", handleResultsClick);

    // Compare dock & modal events
    els.compareDockItems.addEventListener("click", (e) => {
      const rm = e.target.closest("[data-q-cmp-rm]");
      if (rm) toggleCompareCode(rm.dataset.qCmpRm);
    });
    els.btnClearCompare.addEventListener("click", () => {
      state.compareCodes = [];
      updateCompareDock();
      renderQuantResults();
      syncDrawerCompareButton();
    });
    els.btnOpenCompare.addEventListener("click", openCompareModal);

    els.compareTbody.addEventListener("click", (e) => {
      const rm = e.target.closest("[data-q-cmp-modal-rm]");
      if (rm) {
        toggleCompareCode(rm.dataset.qCmpModalRm);
        if (state.compareCodes.length === 0) els.compareDialog.close();
        else openCompareModal();
        return;
      }
      const op = e.target.closest("[data-q-cmp-open]");
      if (op) {
        els.compareDialog.close();
        openStockDrawer(op.dataset.qCmpOpen);
      }
    });

    els.compareCanvas.addEventListener("pointermove", (e) => {
      const lay = state.compareLayout;
      if (!lay) return;
      const rect = els.compareCanvas.getBoundingClientRect();
      const relX = e.clientX - rect.left - lay.padL;
      const idx = Math.round((relX / Math.max(lay.plotW, 1)) * (lay.maxLen - 1));
      if (idx >= 0 && idx < lay.maxLen && idx !== state.compareHoverIdx) {
        state.compareHoverIdx = idx;
        drawCompareChart();
        updateCompareHud(idx);
      }
    });
    els.compareCanvas.addEventListener("pointerleave", () => {
      state.compareHoverIdx = -1;
      drawCompareChart();
      updateCompareHud(-1);
    });

    // Drawer compare toggle
    els.drawerBtnCompare.addEventListener("click", () => {
      if (state.activeDrawerCode) {
        toggleCompareCode(state.activeDrawerCode);
      }
    });

    // Tab 2 Cost stress switcher
    for (const btn of document.querySelectorAll("[data-q-cost]")) {
      btn.addEventListener("click", () => {
        state.costBps = parseInt(btn.dataset.qCost, 10) || 50;
        for (const b of document.querySelectorAll("[data-q-cost]")) {
          const active = parseInt(b.dataset.qCost, 10) === state.costBps;
          b.classList.toggle("active", active);
          b.setAttribute("aria-pressed", active ? "true" : "false");
        }
        renderLabLeaderboard();
        if (state.portfolioSimHandle && typeof state.portfolioSimHandle.setCostBps === "function") {
          state.portfolioSimHandle.setCostBps(state.costBps);
        }
        announce(`已切換雙邊成本壓力測試至 ${state.costBps} bps`);
      });
    }

    // Tab 2 Delisted Archive search & window filter (preserves input focus)
    if (els.labDelistedPanel) {
      els.labDelistedPanel.addEventListener("input", (e) => {
        if (e.target && e.target.id === "q-delisted-search") {
          renderDelistedRows();
        }
      });
      els.labDelistedPanel.addEventListener("change", (e) => {
        if (e.target && e.target.id === "q-delisted-window") {
          renderDelistedRows();
        }
      });
    }

    // Tab 2 family & tier filters
    els.labFamilyPills.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-lab-fam]");
      if (!btn) return;
      state.labFamily = btn.dataset.labFam;
      for (const p of els.labFamilyPills.querySelectorAll("[data-lab-fam]")) {
        p.classList.toggle("active", p.dataset.labFam === state.labFamily);
      }
      renderLabLeaderboard();
    });
    els.labTierFilter.addEventListener("change", () => {
      state.labTier = els.labTierFilter.value;
      renderLabLeaderboard();
    });

    // Tab 2 sortable header
    els.labTable.tHead.addEventListener("click", (e) => {
      const th = e.target.closest("th[data-lab-sort]");
      if (!th) return;
      const key = th.dataset.labSort;
      if (state.labSortKey === key) {
        state.labSortDir = state.labSortDir === "asc" ? "desc" : "asc";
      } else {
        state.labSortKey = key;
        state.labSortDir = key === "id" || key === "maxDrawdown" ? "asc" : "desc";
      }
      renderLabLeaderboard();
    });

    // Tab 2 pick strategy detail
    els.labTbody.addEventListener("click", (e) => {
      const picker = e.target.closest("[data-lab-pick]");
      if (!picker) return;
      state.selectedLabStrategyId = picker.dataset.labPick;
      renderLabLeaderboard();
      els.labDetailPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });

    // Tab 2 jump to Tab 1 filtered by strategy
    els.labDetailPanel.addEventListener("click", (e) => {
      const jmp = e.target.closest("[data-lab-jump-quant]");
      if (!jmp) return;
      const sid = jmp.dataset.labJumpQuant;
      const st = state.strategyById.get(sid);
      state.selectedFamily = st ? st.family : "ALL";
      state.selectedStrategyId = sid;
      switchTab("quant", false);
      renderStrategyChips();
      applyQuantFilters(true);
    });

    window.addEventListener("resize", () => {
      if (els.compareDialog.open) drawCompareChart();
    });
  }

  /* ===== Rule Builder Mounting ===== */
  function mountRuleBuilder() {
    const rbApi = window.HKEXRuleBuilder;
    if (!rbApi || typeof rbApi.renderRuleBuilder !== "function") {
      els.rbMount.innerHTML = `<p class="q-muted-note">規則組合器模組尚未載入，請確認 ./rule-builder.js。</p>`;
      return;
    }
    if (!state.ruleSet && typeof rbApi.createDefaultRuleSet === "function") {
      state.ruleSet = rbApi.createDefaultRuleSet();
    }
    try {
      rbApi.renderRuleBuilder(els.rbMount, state.ruleSet, (nextRuleSet) => {
        state.ruleSet = nextRuleSet;
        applyQuantFilters(true);
      });
    } catch (err) {
      els.rbMount.innerHTML = `<p class="q-muted-note">規則組合器初始化失敗：${esc(err.message || err)}</p>`;
    }
  }

  /* ===== Boot ===== */
  async function init() {
    bindEvents();

    // Support direct hash navigation (#lab or #legacy)
    const hash = window.location.hash.replace("#", "").toLowerCase();
    if (hash === "lab" || hash === "legacy") {
      switchTab(hash, false);
    } else {
      switchTab("quant", false);
    }

    const [sumRes, dailyRes] = await Promise.allSettled([
      fetch("../data/hkex-backtest-summary.json", { cache: "no-cache" }),
      fetch("../data/hkex-screener-daily.json", { cache: "no-cache" }),
    ]);

    let sumErr = null;
    if (sumRes.status === "fulfilled" && sumRes.value.ok) {
      state.summary = await sumRes.value.json();
    } else {
      sumErr = sumRes.status === "fulfilled" ? `HTTP ${sumRes.value.status}` : String(sumRes.reason);
    }

    let dailyErr = null;
    if (dailyRes.status === "fulfilled" && dailyRes.value.ok) {
      state.daily = await dailyRes.value.json();
      state.stocks = Array.isArray(state.daily.stocks) ? state.daily.stocks : [];
      state.regime = state.daily.regime || null;
      state.southbound = state.daily.southbound || null;
    } else {
      dailyErr = dailyRes.status === "fulfilled" ? `HTTP ${dailyRes.value.status}` : String(dailyRes.reason);
    }

    if (!state.regime && state.summary && state.summary.currentRegime) {
      state.regime = state.summary.currentRegime;
    }

    buildStrategyIndex();
    renderRegimeBar();
    renderSouthboundBar();
    renderQuantKpis();
    renderStrategyChips();
    mountRuleBuilder();

    if (state.stocks.length) {
      applyQuantFilters(true);
    } else {
      els.qMatchSummary.textContent = dailyErr
        ? `每日港股數據載入失敗（${dailyErr}）`
        : "目前無港股數據紀錄";
      els.qEmptyState.hidden = false;
      els.hkexBadge.textContent = "數據待載入";
    }

    if (state.summary) {
      renderLabMetaAndDisclosure();
      renderLabBaselines();
      renderLabRiskSignals();
      renderLabLeaderboard();
      if (state.portfolioTape) {
        mountPortfolioSimulator();
      }
      if (state.delistedArchive) {
        renderDelistedArchive();
      }
    } else {
      els.labMetaSub.textContent = sumErr ? `回測摘要載入失敗（${sumErr}）` : "無回測摘要數據";
    }

    if (state.activeTab === "lab") {
      loadLabExtras();
    }

    if (state.daily && state.daily.meta) {
      els.qFootnote.textContent =
        `數據基準：${state.daily.meta.asOfDate || "—"} · 生成時間：${state.daily.meta.generatedAtHkt || "—"} · 來源：${state.daily.meta.dataSource || "proxy.finance.qq.com"} · 2A 修訂：minPriceHkd = null（無 1 港元股價排除）。本工具僅供量化研究參考，不構成投資建議。`;
    }
  }

  init();
})();
