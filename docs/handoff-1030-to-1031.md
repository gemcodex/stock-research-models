# HKEX 港股技術分析 8 年實證回測與「100 倍好用」雙模式篩選器｜1030 與 1031 現行靜態交接書（v2 已上線＋v3 待合併 PR 版）

**核心結論**：本輪已完成兩大階段。第一階段，**v2 PR #6 已合併至 `main`（Merge Commit `0948bd59cf9eab7573f412199129a7f2b5f45de9`）並正式上線 GitHub Pages**（部署 Run `53120608268` 成功、5 大生產端點全數 HTTP 200、線上雙視窗 Playwright `LIVE_V2_PROD_SMOKE_OK`、且手動觸發 `Update HKEX Daily Quant Screener` Run `53121052159` 於 3 分 23 秒成功推送 `a953096`，實證同目錄退市歸檔計數回退 `308` 隻正常運作）。第二階段，已於新分支 **`feat/hkex-quant-screener-v3`** 完成兩項量化突破並提交待審閱 PR（不自動合併 `main`）：其一，將 308 隻披露易官方非重用已除牌主板股全數納入 8 年回測消除大部分倖存者偏差（`2,781` 隻股票、`1,060,457` 合格股日、`897` 筆 OOS 退市股交易、`92` 筆 `delisted_last_bar` 強制平倉），發現 24 策略中位數拖累僅 **`-0.36 bps`**（趨勢動能策略幾乎不受影響，深度超賣 `F3b` 承壓 `-11.92` 至 `-19.31 bps`）；其二，於 Tab 2 組合模擬器新增嚴格因果之 **RS 動能／20 日均成交額排隊優先序（對比 FIFO 代碼順序）**，前四強 500,000 港元 10 槽 50 bps 實盤由 FIFO **`-44.39%`（MDD `52.65%`）** 反轉為 RS 優先 **`+82.03%`（MDD `26.76%`、+126.41 pp）** 及 `cash_100` **`+97.56%`**（同時誠實揭露前五大盈利股貢獻 `83.1%` 淨利潤及 `10M–36M` 港元中細價滑點風險）。全程嚴守 **2A 修訂（`minPriceHkd: null`）** 與 **6A 紅線（三個自動接力系統檔零觸碰）**。

---

## 一、目標和範圍

**1、兩階段交付邊界**：第一階段合併已核准的 v2 PR #6 至 `main`（保留 `feat/hkex-quant-screener-v2` 分支）並完成生產端到端覆核；第二階段於 `feat/hkex-quant-screener-v3` 實作因果排序配額與含 308 隻已除牌股的 8 年回測，**不改動** `.github/workflows/`、`rsi-divergence/`、`models/`、`screener/screener.js`、`screener/indicators.js` 及 `data/hkex-screener-daily.json`。所有數據僅來自授權端點 `proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get` 與港交所／披露易一級官方來源。

**2、六項鎖定決策與現行狀態**

| 決策編號 | 現行落地狀態 |
| :--- | :--- |
| 1A 入口方案 | v2 已於生產網址 `gemcodex.github.io/stock-research-models/screener/` 運行；v3 於 PR 中新增排隊優先序與倖存者偏差對照面板，`screener.js`／`indicators.js` 零修改。 |
| 2A 修訂股票池 | 持續強制執行 **`minPriceHkd: null`、`priceFloorRemoved: true`**；實證亦證明於因果 RS 排隊下，包含低於 1 港元股（`+82.03%`、MDD `26.76%`）明顯優於排除版 `gte_1_hkd`（`+64.59%`、MDD `33.03%`），改善 `+17.43 pp`。 |
| 3A 週期與成本 | 維持雙軌週期、恒指熊市防守（`RG`）及 50／75／100 bps 雙邊成本壓力測試。 |
| 4A 互動功能 | Tab 2 新增 `#ps-rank-mode`（RS 動能／20 日均成交額／FIFO 基準）、`[data-ps="rank-diff"]` A/B 比較列，以及 `#q-surv-audit-box` 倖存者偏差實證對照表。 |
| 5A 交付切分 | v2（PR #6）已上線 `main`；v3 已切獨立分支並提交 PR 待 Don 審閱合併。 |
| 6A 靜態交接紅線 | **嚴禁改動、覆寫或留言於**自動接力狀態機 `1AMeR_Qz5BlTbMn-bqR7UJyOf5u6ADL-m`、執行看板 `1xJlTv2oD3nJCTh27sz5KfDY5ztkWkp9F` 及 Don 派工指令板 `1LtTtwR29pNe9lmtzG_Dj2IC_KyfsTvTx-XAmzHTb5ig`。 |

表註：全篇禁用貨幣符號字元，統一以「港元」或「HKD」標示；本機 `gdrive` CLI 通道綁定 `anthonylam1030@gmail.com`，並如實標記執行角色。

---

## 二、資料截點／更新時間

**3、數據與部署時間基準**：PR #6 合併時間為 `2027-01-01T09:40:03Z`（`17:40 HKT`）；線上 `data/hkex-screener-daily.json` 由 Actions Run `53121052159` 刷新於 `2027-01-01 17:47 HKT`（收市截點 `2026-12-31`、`southbound.status="ok"`、`ccassPrev1dDate="2026-12-29"`、`totalNetInflowM=11793.65`、`delistedArchiveCount=308`）；v3 含退市股 8 年回測摘要與 OOS 組合磁帶生成於 `2027-01-01 17:56 HKT`（IS `2019-11-01` 至 `2023-12-31`、Purge 60 日、OOS `2024-04-01` 至 `2026-12-31`，共 678 交易日）。

---

## 三、唯一現行版本

**4、倉庫、分支與雲端資產索引（SSOT）**

| 項目類型 | 現行識別與狀態 |
| :--- | :--- |
| 線上生產 `main`（v2） | PR #6 合併 `0948bd59cf9eab7573f412199129a7f2b5f45de9`；Pages Run `53120608268` 成功；Actions 實跑 Run `53121052159` 提交 `a953096`（`feat/hkex-quant-screener-v2` 保留未刪） |
| v3 開發分支與 PR | 分支 `feat/hkex-quant-screener-v3`（切自 `0948bd5`）；PR #7 待審閱（`open`、`mergeable: clean`，主提交 `be8dede4e9f6a85c47fa57fac82e32ec0a6f24a5`，絕不自動合併） |
| v3 數據檔案體積 | `data/hkex-backtest-summary.json`（`309,087` bytes，`survivorshipMitigated: true`）、`data/hkex-portfolio-oos-trades.json`（`2,509,090` bytes = `2.39 MB`，`schemaVersion: "1.1.0"`，`88,381` 筆 OOS 交易） |
| Node 24 工作流暫存 | `docs/workflow-v2-node24.yml`（因 `GH_WRITE_TOKEN` 缺 `workflow` scope，待 Don 執行 `cp docs/workflow-v2-node24.yml .github/workflows/update-hkex-screener.yml` 啟用 `@v7`） |
| Drive 交接資料夾與檔案 | 資料夾 `17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t`；`00_`（`1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP`）；`12_` 同步誌（`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`，追加 `**17、**`） |

表註：`01_` 至 `05_` 歷史藍圖、報告與快照全數完整保留未刪改；未授權倉庫均未觸碰。

---

## 四、已完成（第一階段 v2 上線＋第二階段 v3 實證）

**5、第一階段｜PR #6 合併、Pages 部署與 Actions 實跑驗證**：PR #6 合併進 `main`（`0948bd5`）後，GitHub Pages Run `53120608268` 約 25 秒完成部署；五大生產端點（`screener/`、`daily`、`archive`、`portfolio`、`summary`）全數 HTTP 200 且符合 v2 schema；線上 Playwright 雙視窗冒煙測試 `LIVE_V2_PROD_SMOKE_OK`（桌面 `1440×900` 顯示 `2,473` 股、`BEAR`、南向 `+117.94 億`、`01228` `2.065 港元`／`2,065`、`24` 策略、組合 `283,290 港元`＋畫布 `1216×340`、退市 `404`/`308`＋`03333`「中國恒大」、舊池 `184` 股；手機 `390×844` 三頁籤各寬 `116px` 完整容納且 `sw=cw=bsw=390`）；隨後 `workflow_dispatch` 返回 HTTP 204，Run `53121052159` 於 3 分 23 秒成功刷新並提交 `a953096`。

**6、第二階段 A｜因果排隊優先序實證（`rs_desc` vs `liq_desc` vs `fifo_code`）**：`engine.py` 於 `build_market_context()` 以嚴格因果 `t` 計算全市場 RS 動能百分位（`1000` 至 `0`，進場仍為次日 `Open_{t+1}`）並於 `TradeRecord` 寫入 `signal_rs_pct` 與 `signal_adt20_m`；`portfolio.py` 與 `portfolio-sim.js` 同步支援三種確定性排序，且與 Python 端誤差 `< 1e-6`。以下為 **500,000 港元、10 槽、50 bps、前四強策略、`price_filter="all"`**（含 308 隻已除牌股、`2024-04-01` 至 `2026-12-31`）實盤對照：

| 排隊機制 × 熊市覆蓋 | 實盤模擬結果 |
| :--- | :--- |
| `fifo_code / native`（v2 基準） | 期末 `278,071.41` 港元（`-44.39%`、CAGR `-19.24%`、Sharpe `-0.6796`、MDD `52.65%`、`300` 執行／`7,544` 滿槽跳過） |
| `fifo_code / cash_100` | 期末 `325,035.07` 港元（`-34.99%`、MDD `46.11%`、`284` 執行） |
| `liq_desc / native`（20 日成交額優先） | 期末 `676,417.65` 港元（`+35.28%`、CAGR `+11.63%`、Sharpe `+0.7428`、MDD `18.61%`、`245` 執行／`7,617` 跳過） |
| `liq_desc / cash_100` | 期末 `694,581.63` 港元（`+38.92%`、Sharpe `+0.8157`、MDD `18.61%`、`233` 執行） |
| `rs_desc / native`（因果 RS 動能優先） | 期末 `910,128.03` 港元（`+82.03%`、CAGR `+24.37%`、Sharpe `+0.8784`、MDD `26.76%`、`266` 執行／`7,604` 跳過；較 FIFO `+126.41 pp`） |
| `rs_desc / cash_100`（RS＋熊市空倉） | 期末 `987,779.32` 港元（`+97.56%`、CAGR `+28.14%`、Sharpe `+0.9885`、MDD `26.76%`、`259` 執行） |

表註：**集中度與流動性風險誠實披露**：`rs_desc / native` 淨利潤 `+410,125` 港元（266 筆／104 勝）中，**前 5 大盈利股貢獻 `+340,645` 港元（佔淨利潤 `83.1%`）**，且皆屬日均成交 `10M–36M` 港元中細價股（`01723` `+273.94%`、`02225` `+104.26%`、`09963` `+73.23%`、`01228` `+70.37%`、`01716` `+68.28%`）；剔除單一極值 `01723` 後仍獲利 `+303,172` 港元，惟大資金實盤宜同步參考低回撤高流動性版本 `liq_desc`（MDD 僅 `18.61%`）。同場對照 `gte_1_hkd` 下 `rs_desc / native` 為 `+64.59%`（MDD `33.03%`），驗證保留低於 1 港元股具顯著正向貢獻。

**7、第二階段 B｜納入 308 隻已除牌股之倖存者偏差實證稽核**：全量母體擴充至 **`2,781` 隻**（現役主板 `2,473`＋非重用已除牌 **`308` 隻**，成功讀取 `308/308` 條歷史 K 線、`2,778` 隻載入、具合格流動性退市股 `247` 隻），總合格股日達 `1,060,457` 筆，累計產生退市股 IS 交易 `3,233` 筆、OOS 交易 **`897` 筆**（其中 **`92` 筆**以 `delisted_last_bar` 於最後交易日收市強平）。24 策略推廣分級維持 `17` 個 `watch`、`7` 個 `ineffective`，中位數 E50 拖累僅 **`-0.36 bps`**（介乎 `-19.31` 至 `+3.72 bps`）：

| 核心／拖累策略 | 僅現役 vs 含 308 退市股 E50（OOS） |
| :--- | :--- |
| `F7b_RS_NEW_HIGH` | `+1.13%` → `+1.12%`（`-1.19 bps`；退市 `32` 筆／強平 `4` 筆） |
| `F1b_MINERVINI_S2_RG` | `+1.70%` → `+1.71%`（`+0.68 bps`；退市 `24` 筆／強平 `4` 筆） |
| `F7a_XS_RS_MOM` | `+1.74%` → `+1.74%`（`-0.15 bps`；退市 `38` 筆／強平 `5` 筆） |
| `F6b_MTF_WK_RSI50_SQZ` | `+1.88%` → `+1.81%`（`-6.94 bps`；退市 `21` 筆／強平 `5` 筆） |
| `F3b_DEEP_OVERSOLD_BB_RG`（最大拖累） | 較僅現役下降 **`-19.31 bps`**（僅 1 筆退市交易，反映抄底極端超賣易踩雷） |
| `F3b_DEEP_OVERSOLD_BB`（次大拖累） | 較僅現役下降 **`-11.92 bps`**（僅 1 筆退市交易） |

表註：仍須保留兩項殘餘限制聲明：172 個現役重用代碼未能歸入退市回測，且清盤退市與私有化溢價退市均統一按最後交易日收市價（`delisted_last_bar`）結算。

---

## 五、已驗證

**8、全套自動化與視覺覆核紀錄**：JS 語法 `node --check` 通過 `7/7`；單元測試 `/opt/pipx/bin/pytest tests/unit -q` 通過 **`199 passed, 1 skipped in 4.42s`**（含真實 v3 OOS 交易帶跨 `rs_desc`／`liq_desc`／`fifo_code` 全數 JS／Python `< 1e-6` 對齊、單槽競爭優先序測試及 `delisted_last_bar` 單元測試）；Playwright E2E `tests/e2e_screener_playwright.py` 回傳 **`E2E_SCREENER_PLAYWRIGHT_OK`**（覆蓋 `#ps-rank-mode` 切換、`[data-ps="rank-diff"]` 更新、`#q-surv-audit-box` 顯示及手機 4 視圖全數 `sw=cw=bsw=390`、零錯誤）；已目視覆核 `tab2_desktop_portfolio.png`（`910,128 港元` 曲線跑贏 HSI 及 02800、4×2 KPI 銳利、A/B 列清晰）、`tab2_desktop_delisted.png`（倖存者偏差對照表完整）及 `tab2_mobile.png`（更新版聲明零溢位）。

---

## 六、待核實／阻塞

**9、殘餘風險與工程限制**：第一，`rs_desc` 策略雖在實證中大勝 FIFO，但前 5 筆盈利佔 `83.1%` 且偏中細價（`10M–36M` 港元成交額），未加入動態市場衝擊成本模型，實盤應搭配最大單股成交參與率與風險預算；第二，本機 `GH_WRITE_TOKEN` 缺 `workflow` scope，故 `docs/workflow-v2-node24.yml`（`@v7` Node.js 24＋每日自動提交退市歸檔）仍待 Don 套用；第三，退市回測尚未涵蓋 172 個重用代碼歷史分段，且全量 2,781 股冷快取重算耗時約 10 分鐘（暖快取大幅縮短）。

---

## 七、下一步

**10、待 Don 決策與 v4 候選方向**：第一步，審閱並決定是否合併v3 PR #7 #7 至 `main`（合併後將自動觸發 GitHub Pages 部署 v3）；第二步，於具 `workflow` scope 環境執行 `cp docs/workflow-v2-node24.yml .github/workflows/update-hkex-screener.yml` 啟用 Node.js 24 `@v7` 與每日自動更新退市歸檔；第三步，v4 可評估「RS × 流動性雙因子綜合評分（結合 `liq_desc` 低回撤與 `rs_desc` 高動能）」及動態市場衝擊滑點模型，檢驗能否降低前 5 大盈利股集中度。

---

## 八、驗收

**11、九項標準交付摘要表**

| 交付欄位 | 本輪實況紀錄 |
| :--- | :--- |
| 日期時間（香港） | 2027-01-01 18:00 HKT |
| 帳戶與階段 | `anthonylam1031@gmail.com`（1031 角色；`gdrive` CLI 通道為 `anthonylam1030@gmail.com`）｜Phase 1 v2 PR #6 合併上線驗證完畢；Phase 2 v3 分支開發與實證完畢並開 PR（不自動合併） |
| 現行檔版本 | 線上 `main`：PR #6 Merge `0948bd5`＋Actions `a953096`；v3 分支 `feat/hkex-quant-screener-v3`（切自 `0948bd5`，遠端 `main@a953096`，PR #7 主提交 `be8dede4e9f6a85c47fa57fac82e32ec0a6f24a5`） |
| 改動分頁及格位 | v3 共 13 檔：`data_loader.py`、`engine.py`、`portfolio.py`、`run_hkex_backtest.py`、`portfolio-sim.js`、`hkex-quant.js`、`screener.css`、`hkex-backtest-summary.json`、`hkex-portfolio-oos-trades.json`、`tests/` 3 檔與本檔；零改動 `.github/workflows/`、`rsi-divergence/`、`models/`、`screener.js`、`indicators.js`、`hkex-screener-daily.json` |
| 原值／重算值 | 組合排隊（前四強 500,000／10 槽／50 bps）：FIFO `-44.39%` → `liq_desc` `+35.28%`（MDD `18.61%`）→ `rs_desc` `+82.03%`（MDD `26.76%`、+126.41 pp）；含 308 退市股 24 策略中位數拖累 `-0.36 bps`（`F3b_RG` `-19.31 bps`） |
| 來源 | 授權 `proxy.finance.qq.com`、披露易官方 `inactivestock_sehk_c.json`／`_e.json`、港交所 `DailyStat` JS 及披露易 CCASS |
| 測試 | v2 線上 5 端點 HTTP 200＋`LIVE_V2_PROD_SMOKE_OK`＋Actions Run `53121052159` 成功；v3 `node --check` 7/7、`pytest` `199 passed, 1 skipped`、Playwright `E2E_SCREENER_PLAYWRIGHT_OK`＋3 張實圖覆核、`verify_drive_handoff.py` `VERIFY_DRIVE_HANDOFF_OK` |
| 未完成 | v3 PR #7 待 Don 審閱合併；套用 `docs/workflow-v2-node24.yml`（需 `workflow` scope）；RS×流動性複合評分與衝擊滑點（v4 候選） |
| 驗收結論 | **v2 已穩定上線生產環境**；**v3 代碼、實證數據、集中度披露、測試與視覺覆核全部就緒**，提請 PR 審閱 |

表註：所有數值均來自本輪工具實測與原子寫入 JSON 檔案，無虛構或佔位符。

---

## 九、交回

**12、後續接手指引**：請勿自動合併 v3 PR #7 至 `main`；任何帳戶後續接手時請先讀本檔 `00_`（`1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP`）、`12_HKEX與跨項目_對話同步誌.md`（`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`）第 `**17、**` 條及 v3 PR #7 審閱意見，並嚴守 6A 三檔零觸碰。

---

## 參考來源

線上生產篩選器（v2 已上線）：https://gemcodex.github.io/stock-research-models/screener/
GitHub Pull Request #7（v3 待審閱）：https://github.com/gemcodex/stock-research-models/pull/7
GitHub Pull Request #6（v2 已合併）：https://github.com/gemcodex/stock-research-models/pull/6
GitHub Pages 部署 Run `53120608268`：https://github.com/gemcodex/stock-research-models/actions/runs/53120608268
GitHub Actions 每日掃描實跑 Run `53121052159`：https://github.com/gemcodex/stock-research-models/actions/runs/53121052159
GitHub Pull Request #4（v1 已合併）：https://github.com/gemcodex/stock-research-models/pull/4
披露易已除牌股份名錄（中文）：https://www1.hkexnews.hk/ncms/script/eds/inactivestock_sehk_c.json
Drive 專案交接資料夾：https://drive.google.com/drive/folders/17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t
現行交接書 `00_`：https://drive.google.com/file/d/1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP/view
對話同步誌 `12_`：https://drive.google.com/file/d/1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR/view
