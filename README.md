# 股票研究模型與即時估值總庫 (Stock Research Models · Live Quotes & Market Cap)

- **線上總控台（全板塊 27 隻覆蓋股票即時股價與市值矩陣）**：<https://gemcodex.github.io/stock-research-models/>
- **港股回購監察 App & PWA（即時股價與市值版）**：<https://gemcodex.github.io/hkex-buyback-monitor/>

---

## 一、線上互動模型直達連結（全數支援即時股價與即時市值更新）

### 1. 石油與天然氣
- **中海油 CNOOC Research v34 (`00883.HK`)**：<https://gemcodex.github.io/stock-research-models/oil/index.html>
- **六大油企盈利預測引擎 (`00883` · `XOM` · `CVX` · `COP` · `OXY` · `PBR`)**：<https://gemcodex.github.io/stock-research-models/oil/earnings-lab.html>
- **中國石油油價敏感度模型 (`00857.HK`)**：<https://gemcodex.github.io/stock-research-models/oil/petrochina/index.html>
- **全球上游油企 Brent $85 估值研究**：<https://gemcodex.github.io/stock-research-models/oil/brent85.html>
- **Occidental (`OXY`) 頁岩油四季業績與經濟性**：<https://gemcodex.github.io/stock-research-models/oil/oxy-2025.html>

### 2. 黃金與礦業
- **金礦股研究室 v2（`02259.HK` 逐礦橋接 · US$2,000–5,000 壓力測試 · 18 家港股／國際金礦即時市值對比）**：<https://gemcodex.github.io/stock-research-models/gold/index.html>
- **紫金礦業 2026 業績預測與五年分析框架 (`02899.HK` A+H 實算即時市值)**：<https://gemcodex.github.io/stock-research-models/mining/zijin-2899.html>

### 3. 煤炭
- **香港煤炭股 IFRS 18 季互動與分部敏感度模型 (`01088` · `01171` · `01898`)**：<https://gemcodex.github.io/stock-research-models/coal/index.html>

### 4. 集運與油運
- **航運盈利研究室｜中遠海控 (`01919.HK`) 與國際集運同業敏感度**：<https://gemcodex.github.io/stock-research-models/shipping/index.html>
- **中遠海能 (`01138.HK`) 18 季財務回測與 VLCC 運價敏感度**：<https://gemcodex.github.io/stock-research-models/shipping/cosco-energy-1138.html>

### 5. 半導體與記憶體
- **三星電子 (`005930.KS`) & SK 海力士 (`000660.KS`) 五年 K-IFRS 與 2027 HBM 情景估值**：<https://gemcodex.github.io/stock-research-models/value/semiconductor.html>

### 6. 港股高息、嚴格淨現金與事件驅動
- **港股主板嚴格淨現金核心實時監察 (16隻) · PB<1 價值池 (17隻) · `00655` 穿透 NAV · `03818` Level 3 核對**：<https://gemcodex.github.io/stock-research-models/value/net-cash-pb.html>
- **高息低估值核心三股 (`00941` · `00883` · `00288`)**：<https://gemcodex.github.io/stock-research-models/value/hsi-core-three.html>
- **恆指低估值高派息及環球估值折讓**：<https://gemcodex.github.io/stock-research-models/value/hsi-high-dividend.html>
- **萬洲國際 (`00288.HK`) 完整投資分析**：<https://gemcodex.github.io/stock-research-models/value/wh-group-0288.html>

---

## 二、即時股價與市值更新架構

1. **瀏覽器直連即時行情 (`assets/live-quotes.js`)**：透過支援跨網域 (`Access-Control-Allow-Origin: *`) 之騰訊財經批次行情接口 (`qt.gtimg.cn`) 及即時匯率接口 (`open.er-api.com`)，於頁面開啟時即時拉取港股、滬深 A 股、美股及六大商品期貨（Brent、WTI、Henry Hub、COMEX 黃金、白銀、美銅），並每 60–90 秒自動刷新。
2. **雙重上市市值精算**：針對 A+H 雙重上市標的（如 `00883`、`00857`、`01088`、`01171`、`01898`、`01919`、`01138`、`02899`、`01787`、`00941`），同時計算並展示 **A+H 實算總市值**（港股流通市值 ＋ A股流通市值折合港元）與 **H股口徑總市值**（總股本 × H股現價）。
3. **跨市場排程快照 (`data/market-snapshot.json` & `.github/workflows/update-market-snapshot.yml`)**：針對韓國 KRX（`005930.KS`、`005935.KS`、`000660.KS`）、澳洲 ASX 及台灣 TWSE 同業，由 GitHub Actions 排程自動更新快照，並作為離線安全備援，確保零 `NaN` 錯誤。
4. **完整 Excel 底稿 (`models/`)**：完整同步並保留各板塊最新核實 `.xlsx` 工作簿與 `sites/` 原始碼。
