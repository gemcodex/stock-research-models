# HKEX 量化回測與雙模篩選器｜v5 模型深度審計與 v6 校準報告

**核心結論**：本輪 v6 全面審計將過往 v5 線上系統中所有潛在的前視偏差、陣列起點相位依賴、統計檢定口徑偏差、前／後端單位不一致與微觀摩擦簡化逐一量化修復並重新跑通全量 8 年（2018 至 2026）實證。**最重大的實證發現為**：移除 `F7a_XS_RS_MOM` 原本的有狀態 20 根 K 線計數器（改為純日曆月份切換與新入榜邊緣觸發）後，其樣本外表現由 `E50 +1.74% / DSR 0.1513（舊活性報告 0.170）/ NW t +3.41` 大幅回落至 **`E50 +1.23% / DSR 0.0116 / NW t +0.28`（vs 恒指 `+0.65`）**；連帶令舊版 `top4` 預設組合 `rs_liq_blend / native / equal_slot` 由看似亮眼的 `889,279.47 港元 / +77.86% / Sharpe +1.1543 / MDD 21.37%` 回落至誠實的 **`508,506.39 港元 / +1.70% / Sharpe +0.1316 / MDD 31.43%`**。然而，**仍有 4 個策略通過更嚴格的同期同期限盈富基金（`02800`）Newey-West t 檢定（`>= +2.0`）**：`F7b_RS_NEW_HIGH`（`+2.44`）、`F1b_MINERVINI_S2_RG`（`+2.42`）、`F1b_MINERVINI_S2`（`+2.12`）與 `F5b_OBV_60D_LEAD_RG`（`+2.02`）。

**審計立場與紅線確認**：全程保留 **v5 優勢設計**（乘法總回報復權、嚴格因果 Wilder ATR14%、308 隻已除牌股名錄、3×3 控制網格、`schemaVersion: "1.3.0"` 緊湊交易帶）及 **2A 零股價下限規則**（`minPriceHkd: null`、`priceFloorRemoved: true`），嚴禁任何未經證實之過擬合修飾。

---

## 一、v5 保留優勢與 v6 校準前後核心落差

**1、v5 既有優勢完整保留**：經源碼審查與端對端重跑，v5 已建立之以下基礎設施維持零回退且數值穩健：`scripts/hkex_backtest/corporate_actions.py` 乘法總回報復權確保所有歷史價格嚴格大於零（6,241 筆異常均透明保留）；`scripts/hkex_backtest/delisted_archive.py` 納入 308 隻非重用已除牌主板股（合格 247 隻、OOS 903 筆交易、88 筆 `delisted_last_bar`）；`data/hkex-portfolio-oos-trades.json` 經壓縮加上 `m` 微觀成本陣列後僅 **3,154,297 bytes（3.01 MiB）**，距離工作流 4 MiB（4,194,304 bytes）門檻仍餘 **1,040,007 bytes** 安全緩衝。

**2、v5 vs v6 核心量化指標對比總覽**

| 核心檢驗指標 | v5 舊口徑 → v6 校準後實測 |
| :--- | :--- |
| `F7a_XS_RS_MOM` 期望值／DSR／NW t | `E50 +1.74% / DSR 0.1513（活性報告 0.170）/ NW t +3.41` → **`E50 +1.23% / DSR 0.0116 / NW t +0.28`（vs 恒指 `+0.65`）** |
| `top4` `rs_liq_blend / native / equal_slot` | `889,279.47 港元 (+77.86%, Sh +1.1543, MDD 21.37%)` → **`508,506.39 港元 (+1.70%, Sh +0.1316, MDD 31.43%)`** |
| `top4` `rs_desc / native / inv_atr_400` | 全量對照下為 **`633,636.85 港元 (+26.73%, Sh +0.6457, wSh +0.6303, mSh +0.5520, MDD 21.49%)`** |
| 通過 `02800` 同期同期限 `NW t >= 2.0` 策略 | 4 個：`F7b_RS_NEW_HIGH`（`+2.44`）、`F1b_MINERVINI_S2_RG`（`+2.42`）、`F1b_MINERVINI_S2`（`+2.12`）、`F5b_OBV_60D_LEAD_RG`（`+2.02`） |
| `mcapTierBreakdown` `unknown` 筆數 | 靜態市值缺失導致多筆歸類 `unknown` → 改用時點 `turnover_pct` 回推後全 24 策略 **`unknown = 0 筆`** |
| 每日快照觸發股流動性分層（`2026-12-31`） | 未區分滯後門檻 → **`backtestVerifiedTriggerCount = 138`**、`exploratoryIlliquidTriggerCount = 234`（如 `01728`） |

表註：`F7a` 舊版 `DSR 0.1513` 與 `NW t +3.41` 為 `v6-quant` 校準前活性對照輸出（舊 v4 報告載為 `0.170 / +3.42`），結論一致指向相位依賴曾嚴重虛高 `F7a` 統計顯著性。

---

## 二、P0／P1／P2 完整審計問題清單與修復方案

**3、八項關鍵發現（P0–P2）與工程落地紀錄**

| 審計編號與級別 | 缺陷根因、v6 修復內容與實證影響 |
| :--- | :--- |
| `P0-1`（數據正確性） | 拆合股導致原始 `volume` 斷崖污染 OBV 與量比，且南向 CCASS 股數變動受拆併／供股扭曲。v6 於 `AdjustedBar` 新增 `share_step` 與 `turnover_pct`，`strategies.py` 及 `mini-backtest.js` 改取 `adj_volume`（停牌零量維持 `0`），並於 `update_hkex_screener_daily.py` 加入 `_has_share_split_event` 守衛（純現金息不攔截）。實測成功攔截 **`01109` 華潤置地（供股 100 股供 15 股）** 之 1D／5D 失真流量（均設 `null`），以及 `02994` 之 5D 流量。 |
| `P0-2`（前後端因果一致） | 每日快照原 `avgTo20M` 包含當日 `t` 成交額，易將當日爆量但未達歷史門檻之低流動股誤列為已驗證池；另 `mini-backtest.js` `holdDays` 多計 1 日。v6 並排新增嚴格滯後 `[t-20, t-1]` 之 `laggedAvgTo20M` 與 `backtestVerifiedLiquidity`，UI 新增 `bt_verified_10m` 篩選與 `低流動未驗證` 徽章（如 `01728` 當日 20 日均額 3.52M、滯後 2.48M）；`mini-backtest.js` `holdDays` 修正為 `Math.max(1, exitIdx - entryIdx)`。 |
| `P0-3`（統計檢定嚴謹度） | 舊版 `neweyWestTstat` 未按個別交易進出場期間精確配對基準，且 DSR 未考量日序列自相關折損有效樣本數。v6 新增 `_horizon_benchmark_return`（`bisect_right` 配對進出場收盤價）計算同期同期限 `02800` `neweyWestTstat`（並附 `neweyWestTstatVsHsi`），同時於 `dsrDetails` 新增 `lag1Autocorr`、`effectiveSampleSize` 與 `dsrEffective`。如 `F7b` 有效樣本由 507 折損至 323.9（`dsrEffective 0.6336`）。 |
| `P0-4`（100 倍單位錯誤） | `screener/rule-builder.js` 之 `rs60dVsHsi` 原預設值為小數制思維，與 JSON 百分比數值（如 `+5` 代表 `+5%`）不符。v6 已更正為 `unit: "%"`、`step: 1`、`defaultValue: 5`，標籤更新為「相對恒指 60 日超額強弱（%）」。 |
| `P1-1`（組合平滑與防餓死） | `realized_on_exit_book_nav` 僅在出場日入帳，產生 `67%–71%` 零變動日；同時 `inv_atr_400` 無單槽資金上限易引致高波環境資金餓死。v6 於 Python／JS 雙端對齊新增 `weeklySharpe`（防 `nDays % 5 === 0` 重複尾點）、`monthlySharpe`、`zeroReturnDayPct`，並新增 `inv_atr_400_balanced`（反 ATR 倍數 `[0.35, 1.15]` 且不逾剩餘現金平均槽位之 `1.15×`）。 |
| `P1-2`（相位 drift 與體制不對稱） | `F7a` 舊版 20 根計數器依賴陣列起點長度（`--count 420` vs `2000` 觸發日漂移），虛增樣本外收益；另 IS（2019–2023 熊市）與 OOS（2024–2026 牛市）存在結構性體制不對稱，令幾乎所有策略 IS 為負而 2025 單年貢獻逾五成獲利。v6 將 `F7a` 改為無狀態日曆月初／新進榜邊緣觸發，徹底消除長度依賴並如實揭露跨體制風險。 |
| `P1-3`（微觀成本與退市壓力） | 統一 50 bps 忽略仙股寬價差（如 `01728` 股價 0.265 港元預估雙邊摩擦達 **217.2 bps**）；靜態市值回溯導致 `unknown` 桶混雜。v6 新增每檔 `estRoundTripBps`、`TradeRecord.micro_cost_bps`、`micro_tick` 衝擊模式（`500k__rs_desc` 均成本由 64.91 bps 升至 71.30 bps）、時點 `turnover_pct` 市值分類（`unknown = 0`），以及 50% 退市折價壓力期望值 `delistingHaircut50Expectancy`。 |
| `P2-1`（安全、快取與手機 UX） | `hkex-quant.js` 原以 `{ cache: "no-store" }` 禁用 ETag 重驗證且 `modelLink` 缺 URL scheme 白名單；手機 `390px` 雙欄選單裁切長文案。v6 於 `trade-card.js` 與 `hkex-quant.js` 實作 `safeModelHref`（封鎖 `javascript:`、`data:`、`//` 與路徑穿越），4 處 fetch 改用 `{ cache: "no-cache" }` 支援 `304`，並於 `@media (max-width: 480px)` 將 `.hkex-ps-controls` 轉為單欄滿寬。 |

表註：所有 Python／JavaScript 雙端演算法變更均遵循單一公式基準，由 `tests/unit/test_js_python_parity.py` 及 `tests/e2e_screener_playwright.py` 鎖定回歸。

---

## 三、四個真正具備 `02800` 同期超額顯著性的核心策略評估

**4、校準後穩健觀察級核心（全部 `watch`，因 2025 單年獲利佔比仍逾 50% 且 DSR < 0.85）**

| 策略代號 | 關鍵穩健度證據（含已除牌 308 股與 50% 退市折價） |
| :--- | :--- |
| `F7b_RS_NEW_HIGH` | OOS 2,626 筆｜E50 +1.12%｜退市折價 +1.04%（4 筆）｜DSR **0.6655**（`dsrEff` 0.6336）｜NW t（`02800`）**+2.44**（恒指 +2.87）｜單股最高 1.09% |
| `F1b_MINERVINI_S2_RG` | OOS 2,113 筆｜E50 +1.70%｜退市折價 +1.61%（4 筆）｜DSR 0.4181（`dsrEff` 0.4335）｜NW t（`02800`）**+2.42**（恒指 +2.88）｜`>= 1 港元` +1.95% |
| `F1b_MINERVINI_S2` | OOS 2,341 筆｜E50 +1.67%｜退市折價 +1.58%（4 筆）｜DSR 0.2261（`dsrEff` 0.2690）｜NW t（`02800`）**+2.12**（恒指 +2.59）｜`>= 1 港元` +1.91% |
| `F5b_OBV_60D_LEAD_RG` | OOS 4,051 筆｜E50 +1.19%｜退市折價 +1.16%（2 筆）｜DSR 0.0266（`dsrEff` 0.0697）｜NW t（`02800`）**+2.02**（恒指 +2.47）｜`< 1 港元` 亦有 +2.84% |

表註：`F6b_MTF_WK_RSI50_SQZ` 仍維持高勝率與高盈虧比（PF 1.34、E50 +1.81%、退市折價 +1.64%），惟同期 `02800` NW t 為 +1.41（恒指 +1.85），屬於次級觀察指標；`F7a_XS_RS_MOM` 經無狀態修正後不再列入顯著超額名單，提醒投資者切勿高估月度輪動訊號。

---

## 四、Dependabot PR #11／#12／#13 審閱建議

**5、全部維持 `OPEN` 交由 Don 獨立裁決**

| Dependabot PR | 影響範圍評估與建議處置 |
| :--- | :--- |
| PR #11（`setup-python 5 -> 7`） | 僅涵蓋 3 份舊排程工作流；兩份新工作流（`update-hkex-screener.yml` 及 `quarterly-hkex-backtest.yml`）已由 PR #14 率先升級至 `@v7`。建議維持 `OPEN` 待確認舊工作流相容後獨立處理。 |
| PR #12（`checkout 4 -> 7`） | 與 PR #11 同屬 3 份舊工作流升級範圍（無衝突新雙工作流核心邏輯）。建議維持 `OPEN`，避免與 v6 校準 PR 混雜。 |
| PR #13（`@vercel/functions 3.12.1 -> 4.0.9`） | 主版本升級，倉庫內僅 `middleware.js` 引用 `next()`。存在主版行為變更風險，必須先於 Vercel Preview 環境驗證後再決定是否合併，目前維持 `OPEN`。 |

---

## 五、殘餘技術債與未來研究排程（v7 Backlog）

**6、本輪刻意未納入範疇之誠實待辦清單**

| 未來項目 | 核心限制說明與建議解法 |
| :--- | :--- |
| 172 個現役重用代碼歷史退市分段 | 港交所歷史上存在舊公司除牌後代碼重用予新上市公司，目前未能歸入退市池；未來須配合日期分段拉取修復。 |
| 清盤退市 vs 現金私有化要約分類 | 現行 `delisted_last_bar` 採統一平倉及 50% 壓力折價，未來可接入披露易通告分類以區分真實歸零風險與私有化折讓。 |
| Tab 3 延遲載入 `tech-screener.json` | 進一步縮短首頁首次互動載入（FCP／LCP）資源佔用，改於切換至 Tab 3 時按需 fetch。 |
| 組合曲線真每日盯市（Daily MTM NAV） | 目前 `realized_on_exit_book_nav` 存在 67%–71% 零變動日（已透過週／月頻 Sharpe 緩解），未來需導入壓縮持倉日收益陣列實現完整每日 MTM 回放。 |

---

## 參考來源

港交所交易費用表：https://www.hkex.com.hk/Services/Rules-and-Forms-and-Fees/Fees/Securities-(Hong-Kong)/Trading/Transaction?sc_lang=en
港交所股份交收費改革公告（0.0042%）：https://www.hkex.com.hk/News/Market-Communications/2025/250221news?sc_lang=en
港交所收窄最低上落價位（第二期）：https://www.hkex.com.hk/Services/Trading/Securities/Overview/Trading-Mechanism/Reduction-of-Minimum-Spreads?sc_lang=en
Bailey 與 López de Prado (2014) Deflated Sharpe Ratio：https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf
Newey 與 West (1987) HAC 估計量：https://www.econometricsociety.org/publications/econometrica/1987/05/01/simple-positive-semi-definite-heteroskedasticity-and
騰訊財經授權港股日線接口：https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get
港交所披露易南向 CCASS 持股查詢：https://www3.hkexnews.hk/sdw/search/mutualmarket.aspx?t=hk
