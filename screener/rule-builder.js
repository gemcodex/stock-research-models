/**
 * Visual Nested AND/OR Rule Builder & Preset Manager for HKEX Quant Screener.
 *
 * Vanilla ES2022 module (zero bundler, zero dependencies).
 * Strict 2A compliance:
 *   - Default ruleSet has ZERO rules and includes ALL stocks including < 1 HKD.
 *   - priceTier and rawClose are strictly optional user-selectable fields and NEVER
 *     default to >= 1 HKD.
 * Zero literal dollar-sign characters in displayed text (uses 港元 / HKD).
 */
(function () {
  "use strict";

  const STORAGE_KEY = "gemcodex_hkex_quant_rules_v1";

  const PRICE_TIER_OPTIONS = [
    { value: "lt_1_hkd", label: "低於 1 港元（細價／仙毫股）" },
    { value: "1_to_5_hkd", label: "1 至 5 港元" },
    { value: "5_to_20_hkd", label: "5 至 20 港元" },
    { value: "gte_20_hkd", label: "20 港元以上" },
  ];

  const FAMILY_OPTIONS = [
    { value: "F1", label: "F1 趨勢均線／Minervini" },
    { value: "F2", label: "F2 布林擠壓／通道突破" },
    { value: "F3", label: "F3 超賣均值回歸" },
    { value: "F4", label: "F4 RSI／MACD 背馳" },
    { value: "F5", label: "F5 口袋支點／OBV 量能" },
    { value: "F6", label: "F6 週線／日線多週期共振" },
    { value: "F7", label: "F7 相對恒指強弱動能" },
  ];

  const FIELDS = [
    { key: "priceTier", label: "價格分層（可選，絕不預設排除低於 1 港元）", type: "enum", group: "價格與流動性", options: PRICE_TIER_OPTIONS, defaultOp: "eq", defaultValue: "lt_1_hkd" },
    { key: "rawClose", label: "原始收市價（港元）", type: "number", group: "價格與流動性", unit: "港元", step: 0.01, defaultOp: "gte", defaultValue: 1 },
    { key: "avgTo20M", label: "20 日平均日成交額（百萬港元）", type: "number", group: "價格與流動性", unit: "百萬港元", step: 1, defaultOp: "gte", defaultValue: 10 },
    { key: "rsi6", label: "日線 RSI(6)", type: "number", group: "動能與指標", step: 1, defaultOp: "lt", defaultValue: 25 },
    { key: "rsi14", label: "日線 RSI(14)", type: "number", group: "動能與指標", step: 1, defaultOp: "between", defaultValue: [40, 70] },
    { key: "weeklyRsi14", label: "週線 RSI(14)", type: "number", group: "動能與指標", step: 1, defaultOp: "gt", defaultValue: 50 },
    { key: "trendAligned", label: "均線多頭排列（EMA20>EMA50>SMA200）", type: "boolean", group: "趨勢與突破", defaultOp: "is_true", defaultValue: true },
    { key: "bbSqueeze", label: "布林擠壓狀態", type: "boolean", group: "趨勢與突破", defaultOp: "is_true", defaultValue: true },
    { key: "bbWidthPctile", label: "布林寬度百分位（%）", type: "number", group: "趨勢與突破", unit: "%", step: 1, defaultOp: "lte", defaultValue: 20 },
    { key: "donchian55High", label: "創 55 日 Donchian 新高", type: "boolean", group: "趨勢與突破", defaultOp: "is_true", defaultValue: true },
    { key: "pocketPivot", label: "口袋支點放量訊號", type: "boolean", group: "量價與多週期", defaultOp: "is_true", defaultValue: true },
    { key: "obv60dHigh", label: "OBV 創 60 日新高", type: "boolean", group: "量價與多週期", defaultOp: "is_true", defaultValue: true },
    { key: "weeklyBull", label: "週線趨勢向上", type: "boolean", group: "量價與多週期", defaultOp: "is_true", defaultValue: true },
    { key: "rs60dVsHsi", label: "相對恒指 60 日超額強弱（%）", type: "number", group: "動能與指標", unit: "%", step: 1, defaultOp: "gt", defaultValue: 5 },
    { key: "volRatio20", label: "成交量／20 日均量（倍）", type: "number", group: "量價與多週期", unit: "倍", step: 0.1, defaultOp: "gte", defaultValue: 1.5 },
    { key: "topDivWarning", label: "頂背馳避雷警示（RSI v2）", type: "boolean", group: "風險盾與資格", defaultOp: "is_false", defaultValue: false },
    { key: "bottomDivSignal", label: "底背馳訊號（RSI v2）", type: "boolean", group: "風險盾與資格", defaultOp: "is_true", defaultValue: true },
    { key: "shortSell", label: "官方指定可賣空證券", type: "boolean", group: "風險盾與資格", defaultOp: "is_true", defaultValue: true },
    { key: "mcapYi", label: "總市值（億港元）", type: "number", group: "估值與規模", unit: "億港元", step: 10, defaultOp: "gte", defaultValue: 100 },
    { key: "pe", label: "市盈率 PE（倍）", type: "number", group: "估值與規模", unit: "倍", step: 1, defaultOp: "between", defaultValue: [0, 20] },
    { key: "pb", label: "市帳率 PB（倍）", type: "number", group: "估值與規模", unit: "倍", step: 0.1, defaultOp: "lte", defaultValue: 1.5 },
    { key: "divYield", label: "股息率（%）", type: "number", group: "估值與規模", unit: "%", step: 0.5, defaultOp: "gte", defaultValue: 4 },
    { key: "isStale", label: "停牌／數據陳舊", type: "boolean", group: "風險盾與資格", defaultOp: "is_false", defaultValue: false },
    { key: "sbEligible", label: "港股通（南向）名單資格", type: "boolean", group: "南向資金流", defaultOp: "is_true", defaultValue: true },
    { key: "sbHoldingPct", label: "南向 CCASS 持股佔比（%）", type: "number", group: "南向資金流", unit: "%", step: 0.5, defaultOp: "gte", defaultValue: 5 },
    { key: "sbNetInflow1dM", label: "南向 1 日淨流入估算（百萬港元）", type: "number", group: "南向資金流", unit: "百萬港元", step: 10, defaultOp: "gt", defaultValue: 0 },
    { key: "sbNetInflow5dM", label: "南向 5 日淨流入估算（百萬港元）", type: "number", group: "南向資金流", unit: "百萬港元", step: 50, defaultOp: "gt", defaultValue: 0 },
    { key: "triggeredFamilies", label: "觸發策略家族（F1–F7）", type: "array", group: "策略訊號", options: FAMILY_OPTIONS, defaultOp: "contains_any", defaultValue: ["F1", "F7"] },
    { key: "backtestVerifiedLiquidity", label: "符合回測流動門檻（滯後20日均額 ≥ 1,000萬港元）", type: "boolean", group: "價格與流動性", defaultOp: "is_true", defaultValue: true },
    { key: "estRoundTripBps", label: "預估雙邊真實摩擦成本（bps）", type: "number", group: "價格與流動性", unit: "bps", step: 10, defaultOp: "lte", defaultValue: 75 },
  ];

  const FIELD_MAP = new Map(FIELDS.map((f) => [f.key, f]));

  const OPS_BY_TYPE = {
    number: [
      { value: "gt", label: "大於 (>)" },
      { value: "gte", label: "大於等於 (≥)" },
      { value: "lt", label: "小於 (<)" },
      { value: "lte", label: "小於等於 (≤)" },
      { value: "eq", label: "等於 (=)" },
      { value: "neq", label: "不等於 (≠)" },
      { value: "between", label: "介乎區間" },
      { value: "not_null", label: "有數據" },
      { value: "is_null", label: "缺漏／空值" },
    ],
    boolean: [
      { value: "is_true", label: "為是 (true)" },
      { value: "is_false", label: "為否 (false)" },
      { value: "eq", label: "等於" },
    ],
    enum: [
      { value: "eq", label: "等於" },
      { value: "neq", label: "不等於" },
      { value: "in", label: "屬於其中之一" },
      { value: "not_in", label: "不屬於" },
    ],
    array: [
      { value: "contains", label: "包含" },
      { value: "not_contains", label: "不包含" },
      { value: "contains_any", label: "包含任一" },
      { value: "contains_all", label: "包含全部" },
      { value: "not_empty", label: "至少觸發一項" },
      { value: "is_empty", label: "無任何觸發" },
    ],
  };

  function deepClone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function createDefaultRuleSet() {
    // Strict 2A amendment: empty rules list includes ALL stocks, including < 1 HKD.
    return {
      version: 1,
      name: "全部港股（無股價門檻）",
      logic: "AND",
      rules: [],
    };
  }

  function isGroupNode(node) {
    return Boolean(node && typeof node === "object" && Array.isArray(node.rules));
  }

  function evaluateCondition(stock, rule) {
    if (!rule || rule.disabled) return true;
    const fieldDef = FIELD_MAP.get(rule.field);
    const val = stock ? stock[rule.field] : undefined;
    const op = String(rule.op || "eq");

    if (op === "is_null") return val === null || val === undefined || (typeof val === "number" && !Number.isFinite(val));
    if (op === "not_null") return val !== null && val !== undefined && !(typeof val === "number" && !Number.isFinite(val));

    if (!fieldDef) {
      // Unknown field fallback: permissive exact match or false
      return val === rule.value;
    }

    if (fieldDef.type === "boolean") {
      if (op === "is_true") return val === true;
      if (op === "is_false") return val === false;
      const target = rule.value === true || rule.value === "true";
      return Boolean(val) === target;
    }

    if (fieldDef.type === "number") {
      const num = val == null || val === "" ? NaN : Number(val);
      if (!Number.isFinite(num)) return false;
      if (op === "between") {
        if (!Array.isArray(rule.value) || rule.value.length < 2) return true;
        const lo = rule.value[0] === "" || rule.value[0] == null ? -Infinity : Number(rule.value[0]);
        const hi = rule.value[1] === "" || rule.value[1] == null ? Infinity : Number(rule.value[1]);
        if (!Number.isFinite(lo) && !Number.isFinite(hi)) return true;
        return num >= lo && num <= hi;
      }
      const target = Number(rule.value);
      if (!Number.isFinite(target)) return false;
      switch (op) {
        case "gt": return num > target;
        case "gte": return num >= target;
        case "lt": return num < target;
        case "lte": return num <= target;
        case "eq": return Math.abs(num - target) <= 1e-9;
        case "neq": return Math.abs(num - target) > 1e-9;
        default: return false;
      }
    }

    if (fieldDef.type === "enum") {
      if (op === "eq") return val === rule.value;
      if (op === "neq") return val !== rule.value;
      const list = Array.isArray(rule.value) ? rule.value : (rule.value != null ? [rule.value] : []);
      if (op === "in") return list.includes(val);
      if (op === "not_in") return !list.includes(val);
      return false;
    }

    if (fieldDef.type === "array") {
      const arr = Array.isArray(val) ? val : [];
      if (op === "is_empty") return arr.length === 0;
      if (op === "not_empty") return arr.length > 0;
      if (op === "contains") return arr.includes(rule.value);
      if (op === "not_contains") return !arr.includes(rule.value);
      const targets = Array.isArray(rule.value) ? rule.value : (rule.value != null ? [rule.value] : []);
      if (op === "contains_any") return targets.length === 0 ? true : targets.some((t) => arr.includes(t));
      if (op === "contains_all") return targets.every((t) => arr.includes(t));
      return false;
    }

    return val === rule.value;
  }

  function evaluateNode(stock, node) {
    if (!node || node.disabled) return true;
    if (!isGroupNode(node)) return evaluateCondition(stock, node);
    const activeRules = node.rules.filter((r) => r && !r.disabled);
    if (activeRules.length === 0) return true;
    const logic = String(node.logic || "AND").toUpperCase() === "OR" ? "OR" : "AND";
    if (logic === "OR") return activeRules.some((child) => evaluateNode(stock, child));
    return activeRules.every((child) => evaluateNode(stock, child));
  }

  function evaluateStock(stock, ruleSet) {
    if (!ruleSet || typeof ruleSet !== "object") return true;
    return evaluateNode(stock, ruleSet);
  }

  function normalizeRuleNode(node) {
    if (!node || typeof node !== "object") return null;
    if (isGroupNode(node)) {
      const logic = String(node.logic || "AND").toUpperCase() === "OR" ? "OR" : "AND";
      const rules = node.rules.map(normalizeRuleNode).filter(Boolean);
      return { type: "group", logic, rules, ...(node.disabled ? { disabled: true } : {}) };
    }
    if (typeof node.field !== "string" || !FIELD_MAP.has(node.field)) {
      return null;
    }
    const def = FIELD_MAP.get(node.field);
    const allowedOps = (OPS_BY_TYPE[def.type] || []).map((o) => o.value);
    const op = allowedOps.includes(node.op) ? node.op : def.defaultOp;
    let value = node.value !== undefined ? deepClone(node.value) : deepClone(def.defaultValue);
    if (op === "between" && (!Array.isArray(value) || value.length < 2)) {
      value = Array.isArray(def.defaultValue) ? def.defaultValue.slice(0, 2) : [0, 100];
    }
    if ((op === "in" || op === "not_in" || op === "contains_any" || op === "contains_all") && !Array.isArray(value)) {
      value = value != null ? [value] : [];
    }
    return { field: def.key, op, value, ...(node.disabled ? { disabled: true } : {}) };
  }

  function normalizeRuleSet(input) {
    if (!input || typeof input !== "object") return createDefaultRuleSet();
    const logic = String(input.logic || "AND").toUpperCase() === "OR" ? "OR" : "AND";
    const rules = Array.isArray(input.rules) ? input.rules.map(normalizeRuleNode).filter(Boolean) : [];
    return {
      version: 1,
      name: typeof input.name === "string" && input.name.trim() ? input.name.trim() : "自訂策略",
      logic,
      rules,
    };
  }

  // ---------------------------------------------------------------------------
  // Safe localStorage Persistence & JSON Import/Export
  // ---------------------------------------------------------------------------
  function getStorage() {
    try {
      if (typeof localStorage !== "undefined" && localStorage) return localStorage;
    } catch (_err) {
      return null;
    }
    return null;
  }

  function loadSavedRuleSets() {
    const store = getStorage();
    if (!store) return {};
    try {
      const raw = store.getItem(STORAGE_KEY);
      if (!raw) return {};
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
      const out = {};
      for (const [k, v] of Object.entries(parsed)) {
        if (k && typeof k === "string" && v && typeof v === "object") {
          out[k] = normalizeRuleSet({ ...v, name: k });
        }
      }
      return out;
    } catch (_err) {
      return {};
    }
  }

  function saveRuleSet(name, ruleSet) {
    const cleanName = String(name || "").trim();
    if (!cleanName) {
      return { ok: false, error: "請輸入策略名稱。" };
    }
    const store = getStorage();
    const normalized = normalizeRuleSet({ ...ruleSet, name: cleanName });
    if (!store) {
      return { ok: false, error: "目前環境不支援 localStorage。", ruleSet: normalized };
    }
    try {
      const all = loadSavedRuleSets();
      all[cleanName] = normalized;
      store.setItem(STORAGE_KEY, JSON.stringify(all));
      return { ok: true, name: cleanName, ruleSet: normalized, savedCount: Object.keys(all).length };
    } catch (err) {
      return { ok: false, error: err && err.message ? err.message : "儲存失敗（空間可能已滿）。" };
    }
  }

  function deleteRuleSet(name) {
    const cleanName = String(name || "").trim();
    const store = getStorage();
    if (!store || !cleanName) return false;
    try {
      const all = loadSavedRuleSets();
      if (!Object.prototype.hasOwnProperty.call(all, cleanName)) return false;
      delete all[cleanName];
      store.setItem(STORAGE_KEY, JSON.stringify(all));
      return true;
    } catch (_err) {
      return false;
    }
  }

  function exportRuleSetJson(ruleSet) {
    return JSON.stringify(normalizeRuleSet(ruleSet), null, 2);
  }

  function importRuleSetJson(jsonText) {
    try {
      const parsed = JSON.parse(String(jsonText || ""));
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        return { ok: false, error: "JSON 格式須為物件（含 logic 與 rules 陣列）。" };
      }
      if (!Array.isArray(parsed.rules)) {
        return { ok: false, error: "缺少 rules 陣列欄位。" };
      }
      return { ok: true, ruleSet: normalizeRuleSet(parsed) };
    } catch (err) {
      return { ok: false, error: `JSON 解析錯誤：${err && err.message ? err.message : "語法無效"}` };
    }
  }

  // ---------------------------------------------------------------------------
  // Accessible Visual AND/OR Editor Renderer
  // ---------------------------------------------------------------------------
  function escHtml(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function createEmptyCondition(fieldKey = "avgTo20M") {
    const def = FIELD_MAP.get(fieldKey) || FIELDS[2];
    return {
      field: def.key,
      op: def.defaultOp,
      value: deepClone(def.defaultValue),
    };
  }

  function createEmptyGroup(logic = "OR") {
    return {
      type: "group",
      logic,
      rules: [createEmptyCondition("rsi14")],
    };
  }

  function getByPath(rootSet, path) {
    let cur = rootSet;
    for (const idx of path) {
      if (!cur || !Array.isArray(cur.rules)) return null;
      cur = cur.rules[idx];
    }
    return cur;
  }

  function getParentAndIndex(rootSet, path) {
    if (!path.length) return { parent: null, idx: -1 };
    const parent = getByPath(rootSet, path.slice(0, -1));
    return { parent, idx: path[path.length - 1] };
  }

  function renderFieldOptionsHtml(selectedKey) {
    const groups = new Map();
    for (const f of FIELDS) {
      if (!groups.has(f.group)) groups.set(f.group, []);
      groups.get(f.group).push(f);
    }
    let html = "";
    for (const [grpName, items] of groups.entries()) {
      html += `<optgroup label="${escHtml(grpName)}">`;
      for (const f of items) {
        html += `<option value="${escHtml(f.key)}"${f.key === selectedKey ? " selected" : ""}>${escHtml(f.label)}</option>`;
      }
      html += `</optgroup>`;
    }
    return html;
  }

  function renderValueControlHtml(rule, pathStr) {
    const def = FIELD_MAP.get(rule.field);
    if (!def) return "";
    const op = rule.op;
    if (op === "is_null" || op === "not_null" || op === "is_true" || op === "is_false" || op === "is_empty" || op === "not_empty") {
      return `<span class="hkex-rb-noval">（無需數值）</span>`;
    }
    if (def.type === "boolean") {
      const bVal = rule.value === true || rule.value === "true";
      return `
        <select class="hkex-rb-val" data-rb-role="value" data-rb-path="${pathStr}" aria-label="布林值">
          <option value="true"${bVal ? " selected" : ""}>是（true）</option>
          <option value="false"${!bVal ? " selected" : ""}>否（false）</option>
        </select>
      `;
    }
    if (def.type === "number") {
      const step = def.step != null ? def.step : "any";
      if (op === "between") {
        const lo = Array.isArray(rule.value) && rule.value[0] != null ? rule.value[0] : "";
        const hi = Array.isArray(rule.value) && rule.value[1] != null ? rule.value[1] : "";
        return `
          <span class="hkex-rb-between">
            <input type="number" step="${escHtml(step)}" class="hkex-rb-val-num" data-rb-role="val-min" data-rb-path="${pathStr}" value="${escHtml(lo)}" aria-label="最小值" placeholder="最小" />
            <span>至</span>
            <input type="number" step="${escHtml(step)}" class="hkex-rb-val-num" data-rb-role="val-max" data-rb-path="${pathStr}" value="${escHtml(hi)}" aria-label="最大值" placeholder="最大" />
          </span>
        `;
      }
      return `
        <input type="number" step="${escHtml(step)}" class="hkex-rb-val-num" data-rb-role="value" data-rb-path="${pathStr}" value="${escHtml(rule.value ?? "")}" aria-label="數值" />
        ${def.unit ? `<span class="hkex-rb-unit">${escHtml(def.unit)}</span>` : ""}
      `;
    }
    if ((def.type === "enum" && (op === "in" || op === "not_in")) ||
        (def.type === "array" && (op === "contains_any" || op === "contains_all"))) {
      const selected = new Set(Array.isArray(rule.value) ? rule.value : (rule.value != null ? [rule.value] : []));
      return `
        <span class="hkex-rb-checks" role="group" aria-label="多選項目">
          ${(def.options || []).map((opt) => `
            <label class="hkex-rb-check">
              <input type="checkbox" data-rb-role="val-multi" data-rb-path="${pathStr}" value="${escHtml(opt.value)}"${selected.has(opt.value) ? " checked" : ""} />
              <span>${escHtml(opt.label)}</span>
            </label>
          `).join("")}
        </span>
      `;
    }
    // Single select enum / array contains
    return `
      <select class="hkex-rb-val" data-rb-role="value" data-rb-path="${pathStr}" aria-label="選項">
        ${(def.options || []).map((opt) => `
          <option value="${escHtml(opt.value)}"${rule.value === opt.value ? " selected" : ""}>${escHtml(opt.label)}</option>
        `).join("")}
      </select>
    `;
  }

  function renderGroupHtml(group, path, isRoot) {
    const pathStr = path.join(".");
    const logic = String(group.logic || "AND").toUpperCase() === "OR" ? "OR" : "AND";
    const childrenHtml = group.rules.length
      ? group.rules
          .map((child, idx) => {
            const cPath = path.concat(idx);
            const cPathStr = cPath.join(".");
            if (isGroupNode(child)) {
              return renderGroupHtml(child, cPath, false);
            }
            const def = FIELD_MAP.get(child.field) || FIELDS[0];
            const ops = OPS_BY_TYPE[def.type] || OPS_BY_TYPE.number;
            return `
              <div class="hkex-rb-row" data-rb-row="${cPathStr}">
                <select class="hkex-rb-field" data-rb-role="field" data-rb-path="${cPathStr}" aria-label="篩選欄位">
                  ${renderFieldOptionsHtml(def.key)}
                </select>
                <select class="hkex-rb-op" data-rb-role="op" data-rb-path="${cPathStr}" aria-label="比較運算子">
                  ${ops.map((o) => `<option value="${escHtml(o.value)}"${o.value === child.op ? " selected" : ""}>${escHtml(o.label)}</option>`).join("")}
                </select>
                <span class="hkex-rb-val-wrap">${renderValueControlHtml(child, cPathStr)}</span>
                <button type="button" class="hkex-rb-btn-del" data-rb-action="remove" data-rb-path="${cPathStr}" aria-label="移除條件">✕</button>
              </div>
            `;
          })
          .join("")
      : `<div class="hkex-rb-empty">目前無自訂條件 — 預設顯示<strong>全部股票（包括低於 1 港元股份）</strong>。點擊「+ 新增條件」開始組合。</div>`;

    return `
      <fieldset class="hkex-rb-group${isRoot ? " hkex-rb-root" : ""}" data-rb-group="${pathStr}">
        <legend class="sr-only">${isRoot ? "根篩選條件群組" : "巢狀篩選條件群組"}</legend>
        <div class="hkex-rb-group-bar">
          <div class="hkex-rb-logic" role="group" aria-label="群組邏輯運算">
            <button type="button" class="hkex-rb-logic-btn${logic === "AND" ? " is-active" : ""}" data-rb-action="logic" data-rb-logic="AND" data-rb-path="${pathStr}" aria-pressed="${logic === "AND"}">且（AND）</button>
            <button type="button" class="hkex-rb-logic-btn${logic === "OR" ? " is-active" : ""}" data-rb-action="logic" data-rb-logic="OR" data-rb-path="${pathStr}" aria-pressed="${logic === "OR"}">或（OR）</button>
          </div>
          <div class="hkex-rb-group-actions">
            <button type="button" class="hkex-rb-btn" data-rb-action="add-rule" data-rb-path="${pathStr}">+ 新增條件</button>
            <button type="button" class="hkex-rb-btn" data-rb-action="add-group" data-rb-path="${pathStr}">+ 新增群組</button>
            ${
              isRoot
                ? `<button type="button" class="hkex-rb-btn hkex-rb-btn-ghost" data-rb-action="clear">清除全部</button>`
                : `<button type="button" class="hkex-rb-btn-del" data-rb-action="remove" data-rb-path="${pathStr}" aria-label="刪除群組">刪除群組</button>`
            }
          </div>
        </div>
        <div class="hkex-rb-children">${childrenHtml}</div>
      </fieldset>
    `;
  }

  function renderRuleBuilder(containerEl, initialRuleSet, onChange) {
    if (!containerEl) return null;
    let current = normalizeRuleSet(initialRuleSet);
    let importOpen = false;
    let feedbackMsg = "";
    let feedbackType = "info";

    function notify() {
      if (typeof onChange === "function") onChange(deepClone(current));
    }

    function parsePath(str) {
      if (!str) return [];
      return str.split(".").map((x) => parseInt(x, 10)).filter((n) => Number.isInteger(n) && n >= 0);
    }

    function render() {
      const savedMap = loadSavedRuleSets();
      const savedNames = Object.keys(savedMap).sort();

      containerEl.innerHTML = `
        <section class="hkex-rb-wrap" aria-label="可視化 AND/OR 自訂條件組合器">
          <div class="hkex-rb-note-2a" role="note">
            <strong>2A 修訂說明：</strong>「價格分層」與「原始收市價」僅為可選條件，系統預設<strong>絕不</strong>限制「股價 1 港元以上」；低於 1 港元活躍港股均預設納入結果。
          </div>

          <div class="hkex-rb-preset-bar">
            <label class="hkex-rb-name-label">
              <span>策略名稱</span>
              <input type="text" class="hkex-rb-name-in" data-rb-in="preset-name" value="${escHtml(current.name)}" placeholder="例如：放量突破＋非頂背馳" maxlength="40" />
            </label>
            <button type="button" class="hkex-rb-btn hkex-rb-btn-primary" data-rb-action="save">儲存策略</button>
            <select class="hkex-rb-preset-sel" data-rb-in="saved-select" aria-label="已儲存策略清單">
              <option value="">選擇已儲存策略（${savedNames.length}）</option>
              ${savedNames.map((n) => `<option value="${escHtml(n)}">${escHtml(n)}</option>`).join("")}
            </select>
            <button type="button" class="hkex-rb-btn" data-rb-action="load"${savedNames.length ? "" : " disabled"}>載入</button>
            <button type="button" class="hkex-rb-btn hkex-rb-btn-danger" data-rb-action="delete"${savedNames.length ? "" : " disabled"}>刪除</button>
            <button type="button" class="hkex-rb-btn hkex-rb-btn-ghost" data-rb-action="export">匯出 JSON</button>
            <button type="button" class="hkex-rb-btn hkex-rb-btn-ghost" data-rb-action="toggle-import">匯入 JSON</button>
          </div>

          ${
            feedbackMsg
              ? `<div class="hkex-rb-msg hkex-rb-msg-${escHtml(feedbackType)}" role="status">${escHtml(feedbackMsg)}</div>`
              : ""
          }

          ${
            importOpen
              ? `
                <div class="hkex-rb-import-box">
                  <textarea class="hkex-rb-import-text" data-rb-in="import-json" rows="4" placeholder='貼上規則 JSON，例如 {"logic":"AND","rules":[{"field":"avgTo20M","op":"gte","value":10}]}'></textarea>
                  <div class="hkex-rb-import-actions">
                    <button type="button" class="hkex-rb-btn hkex-rb-btn-primary" data-rb-action="apply-import">套用匯入</button>
                    <button type="button" class="hkex-rb-btn hkex-rb-btn-ghost" data-rb-action="toggle-import">取消</button>
                  </div>
                </div>
              `
              : ""
          }

          ${renderGroupHtml(current, [], true)}
        </section>
      `;

      bindEvents();
    }

    function bindEvents() {
      const nameInput = containerEl.querySelector('[data-rb-in="preset-name"]');
      if (nameInput) {
        nameInput.addEventListener("input", () => {
          current.name = nameInput.value;
        });
      }

      containerEl.querySelectorAll("[data-rb-action]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const action = btn.dataset.rbAction;
          const path = parsePath(btn.dataset.rbPath);

          if (action === "logic") {
            const target = path.length ? getByPath(current, path) : current;
            if (isGroupNode(target)) {
              target.logic = btn.dataset.rbLogic === "OR" ? "OR" : "AND";
              notify();
              render();
            }
          } else if (action === "add-rule") {
            const target = path.length ? getByPath(current, path) : current;
            if (isGroupNode(target)) {
              target.rules.push(createEmptyCondition("avgTo20M"));
              notify();
              render();
            }
          } else if (action === "add-group") {
            const target = path.length ? getByPath(current, path) : current;
            if (isGroupNode(target)) {
              target.rules.push(createEmptyGroup(target.logic === "AND" ? "OR" : "AND"));
              notify();
              render();
            }
          } else if (action === "remove") {
            const { parent, idx } = getParentAndIndex(current, path);
            if (parent && Array.isArray(parent.rules) && idx >= 0) {
              parent.rules.splice(idx, 1);
              notify();
              render();
            }
          } else if (action === "clear") {
            current.rules = [];
            feedbackMsg = "已清除全部條件，目前顯示全部股票（包括低於 1 港元）。";
            feedbackType = "info";
            notify();
            render();
          } else if (action === "save") {
            const res = saveRuleSet(current.name, current);
            if (res.ok) {
              feedbackMsg = `已儲存策略「${res.name}」（共 ${res.savedCount} 套）。`;
              feedbackType = "ok";
            } else {
              feedbackMsg = res.error;
              feedbackType = "err";
            }
            render();
          } else if (action === "load") {
            const sel = containerEl.querySelector('[data-rb-in="saved-select"]');
            const key = sel ? sel.value : "";
            const all = loadSavedRuleSets();
            if (key && all[key]) {
              current = deepClone(all[key]);
              feedbackMsg = `已載入策略「${key}」。`;
              feedbackType = "ok";
              notify();
              render();
            }
          } else if (action === "delete") {
            const sel = containerEl.querySelector('[data-rb-in="saved-select"]');
            const key = sel ? sel.value : "";
            if (key && deleteRuleSet(key)) {
              feedbackMsg = `已刪除策略「${key}」。`;
              feedbackType = "info";
              render();
            }
          } else if (action === "export") {
            const text = exportRuleSetJson(current);
            try {
              const blob = new Blob([text], { type: "application/json;charset=utf-8" });
              const url = URL.createObjectURL(blob);
              const a = document.createElement("a");
              a.href = url;
              a.download = `hkex-rules-${(current.name || "custom").replace(/[^\w\u4e00-\u9fa5-]+/g, "_")}.json`;
              document.body.appendChild(a);
              a.click();
              a.remove();
              setTimeout(() => URL.revokeObjectURL(url), 1000);
              feedbackMsg = "已匯出 JSON 規則檔。";
              feedbackType = "ok";
            } catch (_err) {
              feedbackMsg = "已準備 JSON，請複製使用。";
              feedbackType = "info";
            }
            render();
          } else if (action === "toggle-import") {
            importOpen = !importOpen;
            render();
          } else if (action === "apply-import") {
            const ta = containerEl.querySelector('[data-rb-in="import-json"]');
            const res = importRuleSetJson(ta ? ta.value : "");
            if (res.ok) {
              current = res.ruleSet;
              importOpen = false;
              feedbackMsg = `已匯入策略「${current.name}」。`;
              feedbackType = "ok";
              notify();
            } else {
              feedbackMsg = res.error;
              feedbackType = "err";
            }
            render();
          }
        });
      });

      containerEl.querySelectorAll('[data-rb-role="field"]').forEach((sel) => {
        sel.addEventListener("change", () => {
          const path = parsePath(sel.dataset.rbPath);
          const rule = getByPath(current, path);
          const def = FIELD_MAP.get(sel.value);
          if (rule && def) {
            rule.field = def.key;
            rule.op = def.defaultOp;
            rule.value = deepClone(def.defaultValue);
            notify();
            render();
          }
        });
      });

      containerEl.querySelectorAll('[data-rb-role="op"]').forEach((sel) => {
        sel.addEventListener("change", () => {
          const path = parsePath(sel.dataset.rbPath);
          const rule = getByPath(current, path);
          if (!rule) return;
          const def = FIELD_MAP.get(rule.field);
          rule.op = sel.value;
          if (def && def.type === "number" && rule.op === "between") {
            rule.value = Array.isArray(rule.value) ? rule.value : [0, Number(rule.value) || 100];
          } else if (rule.op === "in" || rule.op === "not_in" || rule.op === "contains_any" || rule.op === "contains_all") {
            rule.value = Array.isArray(rule.value) ? rule.value : (rule.value != null ? [rule.value] : []);
          } else if (def && def.type === "number" && Array.isArray(rule.value)) {
            rule.value = rule.value[0] ?? 0;
          } else if ((def && (def.type === "enum" || def.type === "array")) && Array.isArray(rule.value)) {
            rule.value = rule.value[0] ?? (def.options && def.options[0] ? def.options[0].value : "");
          } else if (def && def.type === "boolean") {
            if (rule.op === "is_true") rule.value = true;
            else if (rule.op === "is_false") rule.value = false;
          }
          notify();
          render();
        });
      });

      containerEl.querySelectorAll('[data-rb-role="value"]').forEach((el) => {
        const evtName = el.tagName === "INPUT" ? "input" : "change";
        el.addEventListener(evtName, () => {
          const path = parsePath(el.dataset.rbPath);
          const rule = getByPath(current, path);
          if (!rule) return;
          const def = FIELD_MAP.get(rule.field);
          if (def && def.type === "number") {
            rule.value = el.value === "" ? null : Number(el.value);
          } else if (def && def.type === "boolean") {
            rule.value = el.value === "true";
          } else {
            rule.value = el.value;
          }
          notify();
        });
      });

      containerEl.querySelectorAll('[data-rb-role="val-min"], [data-rb-role="val-max"]').forEach((el) => {
        el.addEventListener("input", () => {
          const path = parsePath(el.dataset.rbPath);
          const rule = getByPath(current, path);
          if (!rule) return;
          if (!Array.isArray(rule.value)) rule.value = ["", ""];
          const idx = el.dataset.rbRole === "val-min" ? 0 : 1;
          rule.value[idx] = el.value === "" ? null : Number(el.value);
          notify();
        });
      });

      containerEl.querySelectorAll('[data-rb-role="val-multi"]').forEach((cb) => {
        cb.addEventListener("change", () => {
          const path = parsePath(cb.dataset.rbPath);
          const rule = getByPath(current, path);
          if (!rule) return;
          const set = new Set(Array.isArray(rule.value) ? rule.value : []);
          if (cb.checked) set.add(cb.value);
          else set.delete(cb.value);
          rule.value = Array.from(set);
          notify();
        });
      });
    }

    render();

    return {
      getRuleSet: () => deepClone(current),
      setRuleSet: (next) => {
        current = normalizeRuleSet(next);
        render();
      },
    };
  }

  const api = {
    STORAGE_KEY,
    FIELDS,
    OPS_BY_TYPE,
    createDefaultRuleSet,
    evaluateStock,
    loadSavedRuleSets,
    saveRuleSet,
    deleteRuleSet,
    exportRuleSetJson,
    importRuleSetJson,
    renderRuleBuilder,
  };

  if (typeof window !== "undefined") {
    window.HKEXRuleBuilder = api;
  } else if (typeof globalThis !== "undefined") {
    globalThis.HKEXRuleBuilder = api;
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})();
