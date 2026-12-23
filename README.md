# 股票研究模型與即時估值總庫 (Stock Research Models · Live Quotes & Market Cap)

- **線上總控台（GitHub Pages 即開即用）**：<https://gemcodex.github.io/stock-research-models/>
- **港股全主板 RSI 三頂／三底背馳分析器（HKEX 2,466 股 · 日/週線 Wilder RSI · 視線包絡演算法 · MACD/量能共振 · 三窗趨勢線圖）**：<https://gemcodex.github.io/stock-research-models/rsi-divergence/>（每個平日 HKT 16:45 由 [`scripts/update_hkex_rsi_divergence.py`](./scripts/update_hkex_rsi_divergence.py) 與 [`.github/workflows/update-hkex-rsi-divergence.yml`](./.github/workflows/update-hkex-rsi-divergence.yml) 自動掃描全主板並更新 `data/hkex-rsi-divergence.json` 與 `data/hkex-mainboard-index.json`）
- **多市場股票技術分析篩選器（港／美／A／韓／澳／台 184 標的 · Minervini Stage 2 · RSI / MACD / KDJ / 布林通道 · 即時 K 線圖）**：<https://gemcodex.github.io/stock-research-models/screener/>（每日由 [`scripts/update_tech_screener.py`](./scripts/update_tech_screener.py) 與 [`.github/workflows/update-tech-screener.yml`](./.github/workflows/update-tech-screener.yml) 自動更新 `data/tech-screener.json`，並支援瀏覽器免代理直連騰訊前復權 K 線）
- **全球股市 27 大指數即時估值總控台（Forward P/E · 10Y 分位 · 雙基準 ERP）**：<https://gemcodex.github.io/global-market-valuation/>
- **全球 16 家高純度金礦股全 P&P 儲量壽命 LOM 簡化 DCF 與 15 檔金價敏感度（港／美／澳 · 8%–12% 雙模式 WACC）**：<https://gemcodex.github.io/stock-research-models/gold/global-gold-simple-dcf.html>
- **香港 12 家金礦股深度分析 v3（線上互動儀表板｜53 座單礦 × 7 檔金價壓測）**：<https://gemcodex.github.io/stock-research-models/gold/hk-12-gold-miners-v3.html>
- **模型一（線上互動版）｜全港股護城河收息組合模型 (`v0.3 R2`)**：<https://gemcodex.github.io/stock-research-models/value/moat-dividend.html>
- **模型二（線上互動版）｜港股破淨現金收息組合模型 (`市值 ≤ 1.0× 嚴格淨現金`)**：<https://gemcodex.github.io/stock-research-models/value/net-cash-dividend.html>
- **港股回購監察 App & PWA**：<https://gemcodex.github.io/hkex-buyback-monitor/>
- **港股六大解禁半新股深度監控系統（沽空池・CCASS・Pre-IPO 成本階梯）**：<https://gemcodex.github.io/hkex-unlock-monitor/>

---

## 一、港股收息雙模型獨立分拆專區（護城河收息模型 vs 破淨現金收息模型）

原本整合之「雙引擎收息組合」已正式**徹底分拆為兩個獨立收息模型**（互不混倉），並已於 **GitHub Pages 線上發佈**，各附專屬互動網頁（支援即時股價、A+H 實算市值與每手整股試算）、GitHub 原生直讀報告及獨立 Excel 底稿：

| 獨立模型 | 選股哲學與硬門檻 | 核心代表持股 | 正常化稅後淨息率 | 線上互動網頁 (GitHub Pages) | GitHub 原生直讀報告 | 獨立 Excel 底稿 |
| :--- | :--- | :--- | :---: | :--- | :--- | :--- |
| **模型一：全港股護城河收息組合模型** *(v0.3 R2)* | 掃描全市場 2,767 隻普通股+REIT；美債 **5.06%** 門檻、嚴格高淨現金、10年低谷正 FCF 與 6 欄極端壓測；`PENDING=0%` | `00811` 新華文軒、`02669` 中海物業、`01126` 德林國際、`02232` 晶苑國際、`01127` 獅子山 *(及模式C `00941`/`00883`)* | **5.92%** *(模式A 46%+54%現金)* / **6.29%** *(模式C)* | [開啟模型一線上版 ↗](https://gemcodex.github.io/stock-research-models/value/moat-dividend.html) | [`value/MOAT_DIVIDEND_MODEL.md`](./value/MOAT_DIVIDEND_MODEL.md) | [`全港股護城河收息組合模型_v03_r2_20261207.xlsx`](./models/value/%E5%85%A8%E6%B8%AF%E8%82%A1%E8%AD%B7%E5%9F%8E%E6%B2%B3%E6%94%B6%E6%81%AF%E7%B5%84%E5%90%88%E6%A8%A1%E5%9E%8B_v03_r2_20261207.xlsx) |
| **模型二：港股破淨現金收息組合模型** *(Negative EV)* | 主板 2,453 股精篩 **即時總市值 ≤ 1.0× 嚴格淨現金**（A 級 `0.45×–0.86×`）；剔除零普通息陷阱與假併表 | `03983` 中海化、`06626` 越秀服務、`00710` 京東方精電、`02877` 神威、`00032` 港通、`02348` 東瑞、`00113` 迪生、`00420` 福田、`01896` 貓眼 *(備含 `00909`)* | **6.64%** *(模式A 常規息；TTM 8.08%；穿透淨現金 1.52×)* | [開啟模型二線上版 ↗](https://gemcodex.github.io/stock-research-models/value/net-cash-dividend.html) | [`value/NET_CASH_DIVIDEND_MODEL.md`](./value/NET_CASH_DIVIDEND_MODEL.md) | [`港股破淨現金收息組合模型_20261207.xlsx`](./models/value/%E6%B8%AF%E8%82%A1%E7%A0%B4%E6%B7%A8%E7%8F%BE%E9%87%91%E6%94%B6%E6%81%AF%E7%B5%84%E5%90%88%E6%A8%A1%E5%9E%8B_20261207.xlsx) |

---

## 二、選配：iPhone 私人密碼鎖部署（Vercel 3 分鐘設定）

若需要個人密碼保護之獨立部署，本專案亦內建伺服器端密碼閘門（`middleware.js` + `vercel.json`）與 iPhone PWA 圖示設定（`manifest.json` / `icon.svg`）：

1. 登入免費的 [Vercel](https://vercel.com)（以 GitHub 帳號授權登入），點選 **Add New Project** 並匯入儲存庫 `gemcodex/stock-research-models`（Root Directory 保持根目錄 `/` 即可）。
2. 在 **Environment Variables** 新增 `ACCESS_PASSWORD`（必填）及選填 `BUYBACK_APP_URL`。
3. 點選 **Deploy** 後，用 **iPhone Safari** 開啟產生的專屬 `https://你的專案.vercel.app` 網址並「加入主畫面」即可。

---

## 三、研究模型目錄（GitHub Pages 線上直達與相對路徑）

### 1. 石油與天然氣
- **中海油 CNOOC Research v34 (`00883.HK`)**：[`oil/index.html`](./oil/index.html)
- **六大油企盈利預測引擎 (`00883` · `XOM` · `CVX` · `COP` · `OXY` · `PBR`)**：[`oil/earnings-lab.html`](./oil/earnings-lab.html)
- **中國石油油價敏感度模型 (`00857.HK`)**：[`oil/petrochina/index.html`](./oil/petrochina/index.html)
- **全球上游油企 Brent $85 估值研究**：[`oil/brent85.html`](./oil/brent85.html)
- **Occidental (`OXY`) 頁岩油四季業績與經濟性**：[`oil/oxy-2025.html`](./oil/oxy-2025.html)

### 2. 黃金與礦業
- **全球 16 家高純度金礦股全 P&P 儲量壽命 LOM 簡化 DCF 模型（港／美／澳 · 全儲量耗竭零終值 · 2024 至今業績 · 重大發現與 2026E–2030E 產量 · 2,500–6,000 美元／盎司 15 檔敏感度 · 8%–12% 雙模式 WACC）**：[線上互動版 ↗](https://gemcodex.github.io/stock-research-models/gold/global-gold-simple-dcf.html) · [GitHub 報告](./gold/GLOBAL_GOLD_SIMPLE_DCF_REPORT.md) · [Excel 模型](./models/gold/Global_Gold_16_Simple_DCF_20261215.xlsx)
- **香港 12 家金礦股深度分析 v3（2023A–2026Q3 傳導 · 53 座單礦 LOM · 2,500–5,000 美元/盎司七檔壓測 · 統一億港元）**：[線上互動版 ↗](https://gemcodex.github.io/stock-research-models/gold/hk-12-gold-miners-v3.html) · [GitHub 報告](./gold/HK_12_GOLD_MINERS_V3_REPORT.md) · [Excel 模型](./models/gold/1031_%E9%A6%99%E6%B8%AF12%E9%87%91%E7%A4%A6%E8%82%A1%E6%B7%B1%E5%BA%A6%E5%88%86%E6%9E%90_%E6%A5%AD%E7%B8%BE%E5%A3%BD%E5%91%BD%E8%88%87%E9%87%91%E5%83%B9%E6%95%8F%E6%84%9F%E5%BA%A6_20261208.xlsx)
- **金礦股研究室 v2（`02259.HK` 逐礦橋接 · US$2,000–5,000 壓力測試 · 18 家港股／國際金礦即時市值對比）**：[`gold/index.html`](./gold/index.html)
- **紫金礦業 2026 業績預測與五年分析框架 (`02899.HK` A+H 實算即時市值)**：[`mining/zijin-2899.html`](./mining/zijin-2899.html)

### 3. 煤炭
- **香港煤炭股 IFRS 18 季互動與分部敏感度模型 (`01088` · `01171` · `01898`)**：[`coal/index.html`](./coal/index.html)

### 4. 集運與油運
- **航運盈利研究室｜中遠海控 (`01919.HK`) 與國際集運同業敏感度**：[`shipping/index.html`](./shipping/index.html)
- **中遠海能 (`01138.HK`) 18 季財務回測與 VLCC 運價敏感度**：[`shipping/cosco-energy-1138.html`](./shipping/cosco-energy-1138.html)

### 5. 半導體與記憶體
- **三星電子 (`005930.KS`) & SK 海力士 (`000660.KS`) 五年 K-IFRS 與 2027 HBM 情景估值**：[`value/semiconductor.html`](./value/semiconductor.html)

### 6. 港股高息、護城河、破淨現金與事件驅動
- **模型一（獨立版）：全港股護城河收息組合模型 (`v0.3 R2 · 2,767 股全掃描`)**：[線上互動版 ↗](https://gemcodex.github.io/stock-research-models/value/moat-dividend.html) · [GitHub 報告](./value/MOAT_DIVIDEND_MODEL.md)
- **模型二（獨立版）：港股破淨現金收息組合模型 (`市值 ≤ 1.0× 嚴格淨現金`)**：[線上互動版 ↗](https://gemcodex.github.io/stock-research-models/value/net-cash-dividend.html) · [GitHub 報告](./value/NET_CASH_DIVIDEND_MODEL.md)
- **港股主板嚴格淨現金核心實時監察 (16隻) · PB<1 價值池 (17隻) · `00655` 穿透 NAV · `03818` Level 3 核對**：[線上互動版 ↗](https://gemcodex.github.io/stock-research-models/value/net-cash-pb.html)
- **高息低估值核心三股 (`00941` · `00883` · `00288`)**：[`value/hsi-core-three.html`](./value/hsi-core-three.html)
- **恆指低估值高派息及環球估值折讓**：[`value/hsi-high-dividend.html`](./value/hsi-high-dividend.html)
- **萬洲國際 (`00288.HK`) 完整投資分析**：[`value/wh-group-0288.html`](./value/wh-group-0288.html)

---

## 四、即時股價與市值更新架構

1. **瀏覽器直連即時行情 (`assets/live-quotes.js`)**：透過支援跨網域 (`Access-Control-Allow-Origin: *`) 之騰訊財經批次行情接口 (`qt.gtimg.cn`) 及即時匯率接口 (`open.er-api.com`)，於頁面開啟時即時拉取港股、滬深 A 股、美股及六大商品期貨（Brent、WTI、Henry Hub、COMEX 黃金、白銀、美銅），並每 60–90 秒自動刷新。
2. **雙重上市市值精算**：針對 A+H 雙重上市標的（如 `00883`、`00857`、`01088`、`01171`、`01898`、`01919`、`01138`、`02899`、`01787`、`00941`、`00811`），同時計算並展示 **A+H 實算總市值**（港股流通市值 ＋ A股流通市值折合港元）與 **H股口徑總市值**（總股本 × H股現價）。
3. **跨市場排程快照 (`data/market-snapshot.json` & `.github/workflows/update-market-snapshot.yml`)**：針對韓國 KRX（`005930.KS`、`005935.KS`、`000660.KS`）、澳洲 ASX 及台灣 TWSE 同業，由 GitHub Actions 排程自動更新快照，並作為離線安全備援，確保零 `NaN` 錯誤。
4. **完整 Excel 底稿 (`models/`)**：完整同步並保留各板塊最新核實 `.xlsx` 工作簿。
