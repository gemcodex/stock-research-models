/**
 * Universal Live Stock Price, Market Cap, Commodity & FX Engine
 * Zero-proxy browser CORS integration via qt.gtimg.cn + open.er-api.com + market-snapshot.json fallback
 */
(function () {
  const state = {
    fx: { USD_HKD: 7.78, USD_CNY: 7.14, CNY_HKD: 1.09, USD_KRW: 1395.0, AUD_USD: 0.665, USD_TWD: 32.4 },
    equities: {},
    commodities: {},
    intl: {},
    snapshotLoaded: false,
    liveOk: false,
    updatedAtHkt: null,
  };

  function resolveSnapshotUrl(customPath) {
    if (customPath) return customPath;
    const scripts = document.querySelectorAll("script[src*='live-quotes.js']");
    if (scripts.length > 0) {
      const src = scripts[scripts.length - 1].getAttribute("src");
      return src.replace(/assets\/live-quotes\.js.*$/, "data/market-snapshot.json");
    }
    return "./data/market-snapshot.json";
  }

  async function loadSnapshot(snapshotUrl) {
    if (state.snapshotLoaded) return;
    try {
      const res = await fetch(resolveSnapshotUrl(snapshotUrl), { cache: "no-store" });
      if (!res.ok) return;
      const d = await res.json();
      if (d.fx) Object.assign(state.fx, d.fx);
      if (d.equities) Object.assign(state.equities, d.equities);
      if (d.commodities) Object.assign(state.commodities, d.commodities);
      if (d.intl) Object.assign(state.intl, d.intl);
      if (d.updatedAtHkt && !state.updatedAtHkt) state.updatedAtHkt = d.updatedAtHkt;
      state.snapshotLoaded = true;
    } catch (_) {}
  }

  async function fetchLiveFx() {
    const urls = [
      "https://open.er-api.com/v6/latest/USD",
      "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json",
    ];
    for (const url of urls) {
      try {
        const ctrl = new AbortController();
        const t = setTimeout(() => ctrl.abort(), 5500);
        const res = await fetch(url, { signal: ctrl.signal, cache: "no-store" });
        clearTimeout(t);
        if (!res.ok) continue;
        const d = await res.json();
        const r = d.rates || d.usd || {};
        const hkd = r.HKD || r.hkd;
        const cny = r.CNY || r.cny;
        const krw = r.KRW || r.krw;
        const aud = r.AUD || r.aud;
        const twd = r.TWD || r.twd;
        if (hkd) state.fx.USD_HKD = Number(hkd);
        if (cny) state.fx.USD_CNY = Number(cny);
        if (hkd && cny) state.fx.CNY_HKD = Number(hkd) / Number(cny);
        if (krw) state.fx.USD_KRW = Number(krw);
        if (aud) state.fx.AUD_USD = 1 / Number(aud);
        if (twd) state.fx.USD_TWD = Number(twd);
        return true;
      } catch (_) {}
    }
    return false;
  }

  async function fetchQtBatch(symbols) {
    const uniq = [...new Set((symbols || []).filter(Boolean))];
    if (!uniq.length) return 0;
    let count = 0;
    const chunkSize = 38;
    for (let i = 0; i < uniq.length; i += chunkSize) {
      const q = uniq.slice(i, i + chunkSize).join(",");
      try {
        const ctrl = new AbortController();
        const t = setTimeout(() => ctrl.abort(), 7000);
        const res = await fetch(`https://qt.gtimg.cn/q=${q}`, { signal: ctrl.signal, cache: "no-store" });
        clearTimeout(t);
        if (!res.ok) continue;
        const buf = await res.arrayBuffer();
        let txt = "";
        try {
          txt = new TextDecoder("gbk").decode(buf);
        } catch (_) {
          txt = new TextDecoder("utf-8").decode(buf);
        }
        for (const line of txt.split("\n")) {
          const eq = line.indexOf("=");
          if (eq < 0) continue;
          const sym = line.slice(0, eq).trim().replace(/^v_/, "");
          const body = line.slice(eq + 1).trim().replace(/^"|";?$/g, "");
          if (!body) continue;
          if (sym.startsWith("hf_")) {
            const p = body.split(",");
            const price = parseFloat(p[0]);
            const prev = parseFloat(p[7]) || price;
            if (Number.isFinite(price) && price > 0) {
              state.commodities[sym] = {
                price,
                prevClose: prev,
                changePct: prev ? ((price - prev) / prev) * 100 : 0,
                time: `${p[12] || ""} ${p[6] || ""}`.trim(),
                name: p[13] || sym,
              };
              count += 1;
            }
          } else {
            const p = body.split("~");
            if (p.length < 46) continue;
            const price = parseFloat(p[3]);
            if (!Number.isFinite(price) || price <= 0) continue;
            const prev = parseFloat(p[4]) || price;
            const chgPct = parseFloat(p[32]) || 0;
            const floatYi = parseFloat(p[44]);
            const totalYi = parseFloat(p[45]);
            const curr =
              sym.startsWith("sh") || sym.startsWith("sz")
                ? "CNY"
                : sym.startsWith("us")
                ? "USD"
                : p[p.length - 3] === "CNY"
                ? "CNY"
                : "HKD";
            state.equities[sym] = {
              name: p[1],
              code: p[2],
              price,
              prevClose: prev,
              changePct: chgPct,
              floatMktCapYi: Number.isFinite(floatYi) ? floatYi : null,
              totalMktCapYi: Number.isFinite(totalYi) ? totalYi : Number.isFinite(floatYi) ? floatYi : null,
              currency: curr,
              time: p[30] || "",
            };
            count += 1;
          }
        }
      } catch (_) {}
    }
    return count;
  }

  function nowHktString() {
    return (
      new Intl.DateTimeFormat("zh-HK", {
        timeZone: "Asia/Hong_Kong",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
      }).format(new Date()) + " HKT"
    );
  }

  function getStock(spec) {
    // spec: { qt: 'hk00883', aShare: 'sh600938', intl: '005930.KS', sharesB: 47.53 }
    if (typeof spec === "string") {
      spec = spec.includes(".") && !spec.startsWith("hk") && !spec.startsWith("us") ? { intl: spec } : { qt: spec };
    }
    if (spec.intl && state.intl[spec.intl]) {
      const it = state.intl[spec.intl];
      const curr = it.currency;
      let mktCapUsdB = null;
      let mktCapHkdYi = null;
      let mktCapDisplay = "—";
      if (curr === "KRW") {
        const tril = it.combinedMktCapTrilKrw || it.mktCapLocal / 1e12;
        mktCapUsdB = (tril * 1000) / state.fx.USD_KRW;
        mktCapHkdYi = mktCapUsdB * state.fx.USD_HKD * 10;
        mktCapDisplay = `₩${tril.toFixed(1)}萬億 (US$${mktCapUsdB.toFixed(1)}B)`;
      } else if (curr === "AUD") {
        const audB = it.mktCapLocal / 1e9;
        mktCapUsdB = audB * state.fx.AUD_USD;
        mktCapHkdYi = mktCapUsdB * state.fx.USD_HKD * 10;
        mktCapDisplay = `A$${audB.toFixed(2)}B (US$${mktCapUsdB.toFixed(2)}B)`;
      } else if (curr === "TWD") {
        const twdB = it.mktCapLocal / 1e9;
        mktCapUsdB = twdB / state.fx.USD_TWD;
        mktCapHkdYi = mktCapUsdB * state.fx.USD_HKD * 10;
        mktCapDisplay = `NT$${(it.mktCapLocal / 1e8).toFixed(0)}億 (US$${mktCapUsdB.toFixed(1)}B)`;
      }
      return {
        price: it.price,
        prevClose: it.prevClose,
        changePct: it.changePct || 0,
        currency: curr,
        mktCapUsdB,
        mktCapHkdYi,
        mktCapDisplay,
        isLive: it.source === "yahoo_live",
      };
    }

    const q = state.equities[spec.qt];
    if (!q) return null;
    const aq = spec.aShare ? state.equities[spec.aShare] : null;
    let totalHkdYi = null;
    let ahActualHkdYi = null;
    let mktCapUsdB = null;
    let mktCapDisplay = "—";

    if (q.currency === "USD") {
      mktCapUsdB = q.totalMktCapYi != null ? q.totalMktCapYi / 10 : spec.sharesB ? q.price * spec.sharesB : null;
      totalHkdYi = mktCapUsdB != null ? mktCapUsdB * state.fx.USD_HKD * 10 : null;
      mktCapDisplay = mktCapUsdB != null ? `US$${mktCapUsdB.toFixed(2)}B` : "—";
    } else if (q.currency === "HKD") {
      totalHkdYi = q.totalMktCapYi != null ? q.totalMktCapYi : spec.sharesB ? q.price * spec.sharesB * 10 : null;
      if (aq && aq.floatMktCapYi != null && q.floatMktCapYi != null) {
        ahActualHkdYi = q.floatMktCapYi + aq.floatMktCapYi * state.fx.CNY_HKD;
      }
      const primaryYi = ahActualHkdYi != null ? ahActualHkdYi : totalHkdYi;
      mktCapUsdB = primaryYi != null ? primaryYi / 10 / state.fx.USD_HKD : null;
      if (ahActualHkdYi != null && totalHkdYi != null) {
        mktCapDisplay = `A+H ${formatYi(ahActualHkdYi)}港元 · H口徑 ${formatYi(totalHkdYi)}`;
      } else if (totalHkdYi != null) {
        mktCapDisplay = `${formatYi(totalHkdYi)}港元`;
      }
    } else if (q.currency === "CNY") {
      const cnyYi = q.totalMktCapYi;
      totalHkdYi = cnyYi != null ? cnyYi * state.fx.CNY_HKD : null;
      mktCapUsdB = cnyYi != null ? cnyYi / 10 / state.fx.USD_CNY : null;
      mktCapDisplay = cnyYi != null ? `¥${formatYi(cnyYi)}` : "—";
    }

    return {
      price: q.price,
      prevClose: q.prevClose,
      changePct: q.changePct || 0,
      currency: q.currency,
      hkFloatYi: q.floatMktCapYi,
      totalHkdYi,
      ahActualHkdYi,
      mktCapUsdB,
      mktCapDisplay,
      aSharePrice: aq ? aq.price : null,
      aShareChangePct: aq ? aq.changePct : null,
      time: q.time,
      isLive: state.liveOk,
    };
  }

  function formatYi(yi) {
    if (yi == null || !Number.isFinite(yi)) return "—";
    if (yi >= 10000) return `${(yi / 10000).toFixed(2)}萬億`;
    if (yi >= 100) return `${yi.toFixed(1)}億`;
    return `${yi.toFixed(2)}億`;
  }

  function formatPrice(val, curr) {
    if (val == null || !Number.isFinite(val)) return "—";
    if (curr === "KRW") return `₩${Math.round(val).toLocaleString("en-US")}`;
    const sym = curr === "USD" ? "US$" : curr === "CNY" ? "¥" : curr === "AUD" ? "A$" : curr === "TWD" ? "NT$" : "HK$";
    const dec = val < 1 ? 3 : 2;
    return `${sym}${val.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec })}`;
  }

  async function refresh(symbols = [], snapshotUrl = null) {
    await loadSnapshot(snapshotUrl);
    const [, qtCount] = await Promise.all([fetchLiveFx(), fetchQtBatch(symbols)]);
    if (qtCount > 0) {
      state.liveOk = true;
      state.updatedAtHkt = nowHktString();
    }
    const api = {
      state,
      fx: state.fx,
      equities: state.equities,
      commodities: state.commodities,
      intl: state.intl,
      getStock,
      formatYi,
      formatPrice,
    };
    window.dispatchEvent(new CustomEvent("livemarket:update", { detail: api }));
    return api;
  }

  function mountBar(cfg) {
    // cfg: { title, backHref, stocks: [{label, qt, aShare, intl}], commodities: [{label, code, unit}], snapshotUrl, onUpdate }
    const bar = document.createElement("div");
    bar.className = "lm-bar";
    bar.innerHTML = `
      <div class="lm-bar-inner">
        <div class="lm-top-row">
          <div class="lm-nav-left">
            <a class="lm-back-link" href="${cfg.backHref || "../index.html"}">← 股票模型總庫</a>
            <span class="lm-title">${cfg.title || "即時股價與市值監察"}</span>
          </div>
          <div class="lm-status-right">
            <span class="lm-dot" id="lm-dot"></span>
            <span id="lm-status">正在連線即時行情…</span>
            <button type="button" class="lm-btn" id="lm-refresh-btn">刷新股價</button>
          </div>
        </div>
        <div class="lm-tickers" id="lm-tickers"></div>
      </div>
    `;
    document.body.insertBefore(bar, document.body.firstChild);

    const allQt = [];
    (cfg.stocks || []).forEach((s) => {
      if (s.qt) allQt.push(s.qt);
      if (s.aShare) allQt.push(s.aShare);
    });
    (cfg.commodities || []).forEach((c) => {
      if (c.code) allQt.push(c.code);
    });

    function renderBar() {
      const dot = bar.querySelector("#lm-dot");
      const st = bar.querySelector("#lm-status");
      const wrap = bar.querySelector("#lm-tickers");
      dot.className = `lm-dot ${state.liveOk ? "ok" : ""}`;
      st.textContent = state.liveOk
        ? `即時行情・市值已更新 (${state.updatedAtHkt})`
        : `基準快照 (${state.updatedAtHkt || "離線備援"})`;

      const cards = [];
      (cfg.stocks || []).forEach((s) => {
        const info = getStock(s);
        if (!info) return;
        const chg = info.changePct || 0;
        const cls = chg > 0 ? "lm-up" : chg < 0 ? "lm-down" : "lm-flat";
        const sign = chg > 0 ? "+" : "";
        cards.push(`
          <div class="lm-chip">
            <div class="lm-chip-head"><span>${s.label}</span><span>即時市值</span></div>
            <div class="lm-chip-price">
              <span>${formatPrice(info.price, info.currency)}</span>
              <span class="${cls}">${sign}${chg.toFixed(2)}%</span>
            </div>
            <div class="lm-chip-mcap">${info.mktCapDisplay}</div>
          </div>
        `);
      });

      (cfg.commodities || []).forEach((c) => {
        const cm = state.commodities[c.code];
        if (!cm) return;
        const chg = cm.changePct || 0;
        const cls = chg > 0 ? "lm-up" : chg < 0 ? "lm-down" : "lm-flat";
        const sign = chg > 0 ? "+" : "";
        const disp = c.code === "hf_HG" ? `US$${(cm.price / 100).toFixed(2)}/lb` : `US$${cm.price.toFixed(2)}${c.unit || ""}`;
        cards.push(`
          <div class="lm-chip">
            <div class="lm-chip-head"><span>${c.label}</span><span>商品期貨</span></div>
            <div class="lm-chip-price">
              <span>${disp}</span>
              <span class="${cls}">${sign}${chg.toFixed(2)}%</span>
            </div>
            <div class="lm-chip-mcap">${c.code === "hf_HG" ? `約 US$${Math.round(cm.price * 22.0462).toLocaleString()}/t` : "即時指標"}</div>
          </div>
        `);
      });

      wrap.innerHTML = cards.join("");
    }

    async function runRefresh() {
      const api = await refresh(allQt, cfg.snapshotUrl);
      renderBar();
      if (typeof cfg.onUpdate === "function") {
        try {
          cfg.onUpdate(api);
        } catch (e) {
          console.error(e);
        }
      }
    }

    bar.querySelector("#lm-refresh-btn").addEventListener("click", runRefresh);
    runRefresh();
    setInterval(() => {
      if (document.visibilityState === "visible") runRefresh();
    }, 90000);
  }

  window.LiveMarket = {
    state,
    refresh,
    getStock,
    formatYi,
    formatPrice,
    mountBar,
  };
})();
