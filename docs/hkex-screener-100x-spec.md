# 港股技術分析「好用一百倍」雙模式篩選器架構與前端設計規格書（供 1031 接手實作）

**核心結論**：本規格書為 `gemcodex/stock-research-models` 下一階段前端實作與自動化部署的完整藍圖。我們將採取 **1A 原地升級 `screener/` 雙模式工作台**，預設呈現「港股 8 年實證量化篩選與策略回測排行榜」，並透過頁籤無縫切換原有「6 大市場 184 股估值池」與「策略回測實驗室」，同時維持單一網址與 `gemcodex` 主站導航完整。所有選股池與預設介面均嚴格遵守最新 **2A 修訂（取消「股價至少 1 港元」限制）**，日常覆蓋港股主板約 2,435 隻活躍股份，並完整整合 **4A 全部進階互動功能**。

---

## 一、對標富途／IBKR／TradingView／AAStocks 的「100 倍好用」差異化定位

**1、主流券商與看盤工具的四大結構盲點**：富途牛牛、盈透證券（IBKR Market Screener 2.0）、TradingView 與 AAStocks 雖然提供數十至數百項靜態技術指標條件，卻均未解決香港散戶最核心的執行痛點：第一，它們從不告知用戶某個指標在扣除 2026 年港股雙邊交易成本（約 0.40% 至 0.50%）後是否真正具備樣本外正期望值；第二，缺乏針對單一港股過去 8 年的即時訊號回放；第三，缺乏按港交所最新價位表與一手買賣單位計算的風險倉位試算；第四，缺乏恒指大市體制切換下的自動防守機制。

**2、本工作台核心突破對照**

| 能力維度 | 主流工具（富途／IBKR／TV）現況 |
| :--- | :--- |
| 指標有效性驗證 | 僅提供靜態過濾（如 RSI 低於 30），無港股樣本外淨收益、勝率與 DSR 多重檢定統計。 |
| 港股微結構整合 | 缺乏 2025 至 2026 新制交收費（劃一 0.0042%）、第二期最低上落價位對齊與一手入場費即時換算。 |
| 本站雙模式突破 | 每套預設策略直接綁定 8 年樣本外回測徽章（實證推薦／觀察級／已驗證無效），點開任何港股即場執行 2,000 日乘法復權回測並繪製買賣箭頭與資金曲線。 |
| 細價股與流動性處理 | 許多工具默認隱藏低價股或混入停牌死水股；本工作台依 2A 修訂取消股價 1 港元排除，全量保留低於 1 港元活躍股並標示流動性與價差風險。 |

表註：對標資料截至 2026 年 12 月 31 日，站內網址維持 `https://gemcodex.github.io/stock-research-models/screener/`。

---

## 二、模組架構與 1A 原地雙模式升級方案

**3、單一入口與三頁籤無縫切換**：保留既有 `screener/` 目錄及網址不變，避免破壞 `gemcodex` 網站與 `rsi-divergence/` 的既有導航連結。頂部主導航提供三個明確頁籤：第一頁籤「港股實證量化篩選」（預設啟動，載入 `data/hkex-backtest-summary.json` 與 `data/hkex-screener-daily.json`）；第二頁籤「策略回測實驗室」（呈現 7 大策略家族完整樣本外排行榜、體制表現與成本壓力測試）；第三頁籤「6 大市場 184 股估值池」（原封保留現有 `data/tech-screener.json` 跨市場功能與 131 個站內估值模型連結）。

**4、建議新增與修改檔案清單**

| 檔案路徑 | 職責說明 |
| :--- | :--- |
| `screener/index.html` | 升級為雙模式工作台骨架，加入三頁籤切換、恒指／科指體制雷達列、可視化 AND／OR 條件列、表格／圖表網格切換容器與側欄交易執行卡。 |
| `screener/hkex-quant.js` | 港股實證量化篩選主控制器（載入回測摘要與每日全主板掃描、排序、篩選、最多 4 股並排對比、`localStorage` 自訂策略持久化）。 |
| `screener/mini-backtest.js` | 瀏覽器端即時 2,000 日 K 線拉取（使用 `proxy.finance.qq.com`）、乘法總回報復權、即時策略回放、買賣箭頭與資金／回撤 HiDPI Canvas 繪圖引擎。 |
| `screener/trade-card.js` | 2026 年港交所最小價位表對齊器（Phase 1 與 Phase 2 兩期完整 11 級價差）、法定費用計算器（印花稅向上取整至 1 港元＋劃一 0.0042% 股份交收費）、富途／IBKR 佣金切換與整數手數試算。 |
| `screener/rule-builder.js` | 可視化 AND／OR 自訂條件組合器，支援指標、價格相對均線、成交額、RSI、背馳標籤及大市體制條件組合與命名儲存。 |
| `screener/screener.css` | 延伸現有深色／淺色響應式設計系統，確保桌面 1440×900 與手機 390×844 均零橫向溢出與零字元重疊。 |
| `scripts/update_hkex_screener_daily.py` | 每日收市後掃描港股主板約 2,435 隻活躍股，輸出 `data/hkex-screener-daily.json`，與 `scripts/hkex_backtest/` 共用乘法復權與指標邏輯（零外部依賴）。 |
| `.github/workflows/update-hkex-screener.yml` | 每個港股交易日收市後自動執行每日掃描並更新 JSON，含失敗重試與結構驗證關卡。 |

表註：既有 `rsi-divergence/` 及 `screener/` 原本的 184 股估值池邏輯須保持向後兼容，不得破壞既有連結。

---

## 三、2A 修訂股票池與港股陷阱盾設計（明確取消 1 港元股價限制）

**5、取消股價至少 1 港元排除規則**：依據用戶最新修訂指示（`2A`），本篩選器在回測池、每日掃描與預設介面篩選條件中，**完全取消「股價至少 1 港元」限制**。JSON 結構中必須顯式設定 `"minPriceHkd": null` 與 `"priceFloorRemoved": true`。所有低於 1 港元的港股主板股份（包括低於 0.25 港元的毫股與仙股）一律納入日常掃描與前端預設列表，僅在「價格分層」篩選器中提供可選分類標籤（低於 1 港元、1 至 5 港元、5 至 20 港元、20 港元以上）讓用戶自行檢視，絕不預設隱藏或強制剔除。

**6、六層港股風險與陷阱盾（資訊標示為主、不含 1 港元股價排除）**

| 防護層級 | 偵測與標示內容 |
| :--- | :--- |
| 第 1 層：停牌與陳舊數據盾 | 自動識別最後成交日落後大市超過 7 個曆日或近 20 日零成交的停牌股份，防止死水股污染訊號（可勾選檢視）。 |
| 第 2 層：流動性分層盾 | 計算滯後 20 日平均日成交額（百萬港元），清晰標示核心活躍（1,000 萬港元以上）、中等流動（200 萬至 1,000 萬港元）與低流動風險警告。 |
| 第 3 層：一手入場費與價差盾 | 依港交所每手股數計算一手最低入場成本（港元）及 2026 年最小上落價位佔股價百分比（如低價股跳動 1 格可能逾 1% 至 3%），提醒實戰滑價成本。 |
| 第 4 層：賣空與可賣空資格盾 | 顯示官方指定可賣空證券標記（現有約 798 隻）及可得賣空比率提醒，僅作減倉避雷警報。 |
| 第 5 層：南向持股與規模上下文 | 標示港股通／大型權重／中型活躍／小型高波分層與市值（億港元），輔助區分藍籌趨勢股與事件驅動股。 |
| 第 6 層：頂背馳與體制避雷盾 | 直接連動 `rsi-divergence/` v2 引擎，若個股觸發日線或週線 RSI 三頂／雙頂背馳或恒指處於熊市體制，即亮起明確風險警示徽章。 |

表註：六層風險盾明確不包含「低於 1 港元自動排除」，低價股照常展示並提示其相對價差百分比與流動性狀況。

---

## 四、4A 全部進階互動功能規格

**7、七大策略家族 8 年樣本外排行榜與 DSR 徽章**：於「策略回測實驗室」及主表上方預設條，完整展示七大策略家族（`F1` 趨勢均線與 Minervini 階段、`F2` 布林擠壓與 55 日通道突破、`F3` 極端超賣均值回歸、`F4` RSI／MACD 背馳反轉、`F5` 口袋支點與 OBV 量能、`F6` 週線／日線多週期共振、`F7` 相對恒指橫截面動能）全部 24 個預先註冊策略變體（涵蓋短線 3 至 15 日及中線 15 至 60 日雙軌、無體制 vs 熊市防守配對）。每套策略附帶三級實證推廣徽章：`實證推薦`（`verified`）、`觀察級`（`watch`）、`已驗證無效`（`ineffective`），並並列樣本外淨期望值（0.50%、0.75%、1.00% 雙邊成本壓力測試）、Deflated Sharpe Ratio（DSR）、Newey-West HAC t 值、勝率、盈虧比、最大回撤、單一股與單一年集中度稽核。

**8、恒指／科指大市體制雷達**：頂部常駐體制狀態條，實時顯示恒生指數與恒生科技指數最新體制（`bull` 牛市趨勢、`sideways` 橫行震盪、`bear` 熊市防守），同步列出現價相對 SMA50 與 SMA200 位置、過去 60 日升跌幅及對應的當前建議啟用策略組合。當恒指進入 `bear` 體制時，熊市防守型策略自動切換現金防守提示，並標註歷史熊市前瞻 20 日平均風險。

**9、個股交易執行卡（2026 價位表對齊與整數手數試算）**：點擊任意股票列即可展開右側滑出（手機端底部抽屜）執行卡，包含四項核心模組：第一，依據 `get_tick_size_2026` 與 `snap_to_tick_2026` 自動對齊的建議入場區間、ATR 止損價、1R／2R／3R 目標價及防追高警戒（現價偏離觸發點超過 1.5 倍 ATR 時標示勿追高）；第二，輸入總本金（港元）與單筆最大風險比例（如 1% 或 2%），即時換算可買入整數手數（同時受風險上限與含費用本金上限約束）及實際風險金額；第三，一鍵切換富途香港（佣金與每筆 15 港元平台費）或 IBKR（0.08%、最低 18 港元），並精確列出法定費用明細（0.10% 印花稅向上取整至 1 港元、0.00565% 交易費、0.0027% 證監會徵費、0.00015% 會財局徵費、0.0042% 劃一股份交收費，單邊合計 0.1127%、雙邊 0.2254%）；第四，一鍵跳轉富途、AAStocks、TradingView、`rsi-divergence/` 背馳詳圖與站內 DCF 估值模型（如有覆蓋）。

**10、瀏覽器端即時 2,000 日 K 線迷你回測器**：執行卡內嵌獨立迷你回測面板，點擊後即場向 `https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param=hk<CODE5>,day,,,2000,qfq` 拉取最多 2,000 交易日原始日線與除權拆股紀錄，於瀏覽器記憶體內執行與 Python 後端一致的乘法總回報復權（杜絕比亞迪拆股斷崖與中海油負價錯誤）。用戶可選擇任意 `F1` 至 `F7` 策略或自訂成本水平（0.40%、0.50%、0.75%、1.00%），200 毫秒內於 HiDPI Canvas 繪製 K 線與歷史買賣箭頭、該策略淨值曲線 vs 買入持有基準、以及下方動態回撤子圖，回答「這套策略在這隻股票過去 8 年到底準不準？」的核心問題。

**11、可視化 AND／OR 自訂條件組合器與策略儲存**：提供免寫程式的規則群組編輯器（支援多層 AND／OR 群組切換），可組合價格分層（可選，絕不強制 1 港元以上）、20 日均成交額、RSI(2/6/9/14)、EMA／SMA 多頭排列、布林擠壓寬度百分位、55 日 Donchian 突破、口袋支點量能、OBV 創高、週線體制、相對恒指強弱、`rsi-divergence` v2 狀態與可賣空標記。用戶可自訂策略名稱並儲存至瀏覽器 `localStorage`，支援一鍵匯入／匯出 JSON 規則檔與 CSV 篩選結果匯出。

**12、表格↔迷你圖表網格切換與最多 4 股並排對比**：右上角提供檢視模式切換按鈕，在「高密度數據表格」（支援多欄排序、固定首欄股票代碼與鍵盤快捷鍵）與「迷你走勢圖卡片網格」（每張卡顯示 60 日 sparkline、核心觸發訊號、期望值與風險盾徽章）間即時切換。用戶可勾選最多 4 隻港股開啟「並排對比面板」，同期比較正規化相對收益曲線、波動率、流動性、一手入場費、各策略歷史勝率與估值指標（如有）。

---

## 五、JSON 數據契約與介面欄位規範

**13、兩份核心靜態 JSON 檔案契約**：所有前端數據來源嚴格遵循 RFC 8259 標準（嚴禁 `NaN` 與 `Infinity`），並保留純靜態架構可直接託管於 GitHub Pages。

| 數據檔案 | 頂層核心欄位結構 |
| :--- | :--- |
| `data/hkex-backtest-summary.json` | 含 `meta`（內設 `universeRule.minAvgTurnover20dHkd: 10000000`、`minPriceHkd: null`、`priceFloorRemoved: true`、`costStressBps: [50, 75, 100]`、`totalTrialsN`、`survivorshipDisclosureZh`、`anomalySummary`）、`currentRegime`、`baselines`（`hsi`、`tracker_02800`、`equal_weight_liquid`、`random_entry_null`）、`strategies`（24 個策略完整樣本內外統計與價格分層）、`riskSignals`。 |
| `data/hkex-screener-daily.json` | 含 `meta`（`asOfDate`、`generatedAtHkt`、`totalMainboardActive`、`minPriceHkd: null`、`priceFloorRemoved: true`、`dataSource`）、`regime`（與回測摘要對齊之最新大市狀態）、`stocks` 陣列（每隻股含 `code`、`name`、`category`、`rawClose`、`priceTier`、`avgTurnover20dHkd`、`lot`、`lotEntryCostHkd`、`tickSizePct`、`shortSell`、`mcapYi`、`pe`、`pb`、`divYield`、`isStale`、`triggeredStrategies`、`rsiDivSignal`、`topDivWarning`、`sparkline60d`、`suggestedEntry`、`atrStop`、`targets1to3R`、`antiChaseFlag`）。 |

表註：`data/hkex-screener-daily.json` 須對齊 `data/hkex-rsi-divergence.json` 之 v2 背馳欄位，並對低於 1 港元股價保留 3 至 4 位小數精度（杜絕 `toFixed(2)` 截斷為 0.00）。

```json
{
  "meta": {
    "minAvgTurnover20dHkd": 10000000,
    "minPriceHkd": null,
    "priceFloorRemoved": true,
    "dataSource": "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
  }
}
```

---

## 六、每日自動化管線（GitHub Actions）設計

**14、排程與異常防護**：新增 `.github/workflows/update-hkex-screener.yml`，於香港時間每個交易日收市後約 18:15 HKT（UTC 10:15，逢週一至五）自動執行 `python3 scripts/update_hkex_screener_daily.py`，亦支援 `workflow_dispatch` 手動觸發。腳本必須僅使用 Python 3.12 標準函式庫（免除 pip 安裝失敗風險），統一呼叫授權端點 `https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get`，嚴禁使用已失效或遭攔截的舊域名。寫入前執行結構與非零筆數檢查（活躍股票數須大於 2,000、無 `NaN`／`Infinity`、低於 1 港元股份數量須大於 500 以確認 2A 修訂未遭意外回退），通過後方自動提交並推送至倉庫。

**15、與 `rsi-divergence/` 及舊版 `screener/` 連動更新**：工作流順序上於 `update_hkex_rsi_divergence.py` 完成後執行，直接讀取 `data/hkex-rsi-divergence.json` 合併背馳徽章與避雷訊號，確保兩模組訊號口徑 100% 同步；原有 `update_tech_screener.py` 繼續獨立更新 6 大市場 184 股估值池，互不干擾。

---

## 七、1031 實作驗收與 Playwright E2E QA 計劃

**16、單元與前後端一致性檢查**：前端 `mini-backtest.js` 的乘法總回報復權與 `trade-card.js` 的 2026 年價位表／法定費用／整數手數邏輯，必須與 Python 版 `scripts/hkex_backtest/corporate_actions.py` 及 `microstructure.py` 進行交叉比對測試（誤差小於 1e-4）。特別抽測比亞迪（`01211`）、中海油（`00883`）、騰訊（`00700`）、中國移動（`00941`）及低於 1 港元活躍股（`03800`、`00604`、`00020`），確認前端即時計算完全正數且無小數截斷。

**17、Playwright 雙視窗驗收清單**

| 測試視窗與項目 | 必過驗收標準 |
| :--- | :--- |
| 桌面視窗（1440×900） | 三頁籤無縫切換、主表與圖表網格即時切換、體制雷達清晰可讀、執行卡展開不遮擋主導航、即時拉取 `proxy.finance.qq.com` 繪製 2,000 日買賣箭頭與資金曲線成功、4 股並排對比排版工整、Console 零 Error 及零 4xx／5xx 請求。 |
| 手機視窗（390×844） | 頁面零橫向捲動溢出（`scrollWidth <= clientWidth`）、表格首欄凍結可滑動、執行卡自動轉為底部抽屜且所有輸入與按鈕觸控面積合規、文字零截斷重疊。 |
| 2A 與功能回歸檢查 | 預設載入即可見低於 1 港元活躍股份（確認無 `>= 1 HKD` 默認過濾）、AND／OR 自訂條件儲存於重載後依然保留、CSV 匯出欄位完整且數值無 `NaN`、富途／AAStocks／TradingView／`rsi-divergence` 外連均正確。 |
| 上線前合併衛生檢查 | 僅修改 `gemcodex/stock-research-models` 授權分支並開啟 PR，待確認後合併至 `main` 驗證 GitHub Pages 建置成功；嚴禁改動未授權公開倉庫或遺留測試暫存檔於 git。 |

表註：Playwright 測試腳本應於本地靜態伺服器（如 `python3 -m http.server`）與 GitHub Pages 預覽環境各跑一輪並截圖存證。

---

## 參考來源

港交所交易費用表（印花稅、交易費、證監會及會財局徵費）：https://www.hkex.com.hk/Services/Rules-and-Forms-and-Fees/Fees/Securities-(Hong-Kong)/Trading/Transaction?sc_lang=en
港交所股份交收費改革公告（2025 年 6 月 30 日起劃一 0.0042%）：https://www.hkex.com.hk/News/Market-Communications/2025/250221news?sc_lang=en
港交所收窄最低上落價位（第一期 2025 年 8 月及第二期 2026 年 8 月）：https://www.hkex.com.hk/Services/Trading/Securities/Overview/Trading-Mechanism/Reduction-of-Minimum-Spreads?sc_lang=en
港交所每手買賣單位優化第一期公告：https://www.hkex.com.hk/News/Market-Communications/2026/260630news?sc_lang=en
富途牛牛選股器及形態選股說明：https://support.futunn.com/hant/topic105
富途香港港股收費標準：https://www.futuhk.com/support/topic2_335
盈透證券（IBKR）Market Screener 2.0 說明：https://www.ibkrguides.com/brokerportal/researchmenu/market-screener.htm
IBKR 香港股票佣金標準：https://www.interactivebrokers.com.hk/en/trading/globaltrader/pricing.php
TradingView Technical Ratings 規則說明：https://www.tradingview.com/support/solutions/43000614331-technical-ratings/
Bailey 與 López de Prado (2014) Deflated Sharpe Ratio 論文：https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf
