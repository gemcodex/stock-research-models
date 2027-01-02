# HKEX 技術分析回測與篩選器｜1030 ✕ 1031 現行交接書（v6 模型審計與校準）

## 一、目標

**1、任務定位與總目標**：本交接書為 `gemcodex/stock-research-models` 港股全主板量化回測與雙模篩選器之唯一現行版本索引（SSOT）。在 v5 **PR #10** 與 Node.js 24 雙工作流 **PR #14** 上線 `main` 後，本輪於獨立分支 **`feat/hkex-quant-screener-v6`** 完成全面模型審計與 v6 校準，涵蓋 `adj_volume`／`share_step` 復權修復、CCASS 拆併供股守衛、嚴格滯後流動性分層、無狀態 `F7a` 月初再平衡、同期同期限 `02800` Newey-West t 與自相關調整 `dsrEffective`、時點 `turnover_pct` 市值分類（`unknown = 0`）、逐股微觀摩擦 `estRoundTripBps`／`micro_tick`、抗平滑週／月頻 Sharpe、`inv_atr_400_balanced`、ETag `no-cache`、`safeModelHref` 安全守衛與 `390px` 手機單欄選單。**本輪 PR 嚴格提交予人工審閱，絕不自動合併**。

**2、六項鎖定決策與現行狀態**

| 決策編號 | 現行落地狀態（v6 校準分支） |
| :--- | :--- |
| 1A 入口方案 | `screener/` 雙模架構持續生效，`screener/screener.js` 與 `screener/indicators.js` 零修改；手機 `<= 480px` `.hkex-ps-controls` 改單欄滿寬防止文字截斷。 |
| 2A 修訂股票池 | 持續強制執行 **`minPriceHkd: null`、`priceFloorRemoved: true`**；含 308 隻已除牌股與 1,193 隻現役 `< 1 港元` 股，不設 1 港元股價下限，改以 `backtestVerifiedLiquidity` 徽章區分驗證池（138 觸發）與探索池（234 觸發）。 |
| 3A 週期與成本 | 維持 50／75／100 bps 固定基準、`sqrt_hkex`／`sqrt_stress`，並新增 `micro_tick`（`max(基礎, 微觀價差) + sqrt_hkex`）及 `delistingHaircut50Expectancy` 退市 50% 折價壓力指標。 |
| 4A 互動功能 | `#q-liq` 新增 `bt_verified_10m` 滯後驗證池選項；`#ps-impact` 新增 `micro_tick`、`#ps-sizing` 新增 `inv_atr_400_balanced`；診斷列顯示週／月頻 Sharpe 與零變動日佔比。 |
| 5A 交付切分 | PR #9、PR #10、PR #14 均已合併上線 `main`；本輪 v6 審計與校準集中於獨立分支 `feat/hkex-quant-screener-v6` 開立 PR 供人工審查，不自動合併；Dependabot PR #11、#12、#13 維持 `OPEN`。 |
| 6A 靜態交接紅線 | **嚴禁改動、覆寫或留言於**自動接力狀態機 `1AMeR_Qz5BlTbMn-bqR7UJyOf5u6ADL-m`、執行看板 `1xJlTv2oD3nJCTh27sz5KfDY5ztkWkp9F` 及 Don 派工指令板 `1LtTtwR29pNe9lmtzG_Dj2IC_KyfsTvTx-XAmzHTb5ig`。 |

表註：全篇禁用貨幣符號字元，統一以「港元」或「HKD」標示；完整審計細節請見新增專報 `docs/model-audit-v5-and-v6-calibration.md`。

---

## 二、資料截點／更新時間

**3、v6 實證數據重建截點**：數據交易日截點維持 **`2026-12-31`**（恒指 22,773.48、恒科 3,528.55，雙雙處於 `bear` 體制）。v6 全量回測摘要 `data/hkex-backtest-summary.json` 生成於 **`2027-01-02 15:44 HKT`**（`413,644` bytes、`schemaVersion: "1.0.0"`）；OOS 組合交易帶 `data/hkex-portfolio-oos-trades.json`（`3,154,297` bytes、`3.01 MiB`、`schemaVersion: "1.3.0"`、`v6Calibrated: true`、`678` 交易日、`88,982` 筆交易，距 4 MiB 門檻餘 `1,040,007` bytes）；每日快照 `data/hkex-screener-daily.json` 生成於 **`2027-01-02 15:52 HKT`**（`3,839,209` bytes、`schemaVersion: "1.1.0"`）。

---

## 三、唯一現行版本

**4、倉庫、分支與雲端資產索引（SSOT）**

| 項目類型 | 現行識別與狀態 |
| :--- | :--- |
| 線上生產 `main`（合併前基準） | `main@940a14f`（承接 PR #9 `0a5ad66`、PR #10 `a76d997`、PR #14 `761f7fb` 與 Node.js 24 排程刷新） |
| v6 校準交付分支（待人工審閱） | `feat/hkex-quant-screener-v6`（涵蓋 Wave 1A/1B/1C 校準程式碼、Wave 2 重建 3 份 JSON、測試與 3 份文件，開 PR 不自動合併） |
| 已啟用 Node.js 24 排程工作流 | `Update HKEX Daily Quant Screener`（ID `476408657`，`@v7`）；`Quarterly HKEX 8-Year Backtest Refresh`（ID `477372462`，`@v7`） |
| 待 Don 審閱之 Dependabot PR | PR #11（`setup-python 5->7`）、PR #12（`checkout 4->7` 跨 3 份舊工作流）、PR #13（`@vercel/functions 3.12.1->4.0.9` 主版升級影響 `middleware.js` `next()`），全數維持 `OPEN` |
| Drive 交接資料夾與受保護紅線 | 資料夾 `17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t`；`00_`（`1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP`）；`06_` 通訊板（`1HKlvaYXCriolcApeH8lphH4fQjVuVnxD`）；`12_` 同步誌（`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`）；6A 三檔嚴禁觸碰 |

表註：`docs/workflow-v2-node24.yml` 與 `docs/workflow-v5-quarterly-backtest.yml` 原始範本完整保留未改動；`01_` 至 `05_` 歷史快照及未授權倉庫均未觸碰。

---

## 四、已完成（v6 審計發現與數據重建摘要）

**5、v6 校準核心實證結果（移除運氣與失真後之誠實基準）**

| 項目或策略 | v6 實測結果摘要 |
| :--- | :--- |
| 回測股票池與退市覆蓋 | `totalStocksFetched = 2,778`（現役 `2,473`＋已除牌 `308`，合格已除牌 `247`）、`1,060,457` 股票日、`0` 個 `verified`、`17` 個 `watch`、`7` 個 `ineffective` |
| 4 個 `02800` 同期 `NW t >= 2.0` 策略 | `F7b_RS_NEW_HIGH`（`+2.44`、DSR `0.6655`）、`F1b_MINERVINI_S2_RG`（`+2.42`）、`F1b_MINERVINI_S2`（`+2.12`）、`F5b_OBV_60D_LEAD_RG`（`+2.02`） |
| `F7a_XS_RS_MOM` 無狀態校正落差 | 由 `E50 +1.74% / DSR 0.1513（舊活性報告 0.170）/ NW t +3.41` 收斂至 `E50 +1.23% / DSR 0.0116 / NW t +0.28`（vs 恒指 `+0.65`） |
| 預設組合 `rs_liq_blend / native / equal_slot` | 由舊版 `889,279.47 港元 (+77.86%, Sh +1.1543)` 回落至 `508,506.39 港元 (+1.70%, Sh +0.1316, wSh +0.1353, mSh +0.1347, zDay 70.49%, MDD 31.43%)` |
| 每日快照關鍵驗證樣本 | `01109` 供股成功觸發 CCASS 守衛（`sbNetInflow1dM/5dM = null`）；`01728`（滯後 `2.48M`、`estRoundTripBps = 217.2`）正確標示 `backtestVerifiedLiquidity = false` |

表註：全 24 策略 `mcapTierBreakdown` `unknown` 筆數成功歸零（`0 筆`）；完整表格與 `P0`–`P2` 審計對照已收錄於 `docs/hkex-backtest-report.md` 及 `docs/model-audit-v5-and-v6-calibration.md`。

---

## 五、已驗證

**6、前輪線上紀錄與本輪本地驗證範疇**

| 驗證層級 | 狀態與說明 |
| :--- | :--- |
| 既有 `main` 線上紀錄（v5＋`@v7`） | Pages Run `53237990663`（PR #10）、`53238236700`（PR #14）、Actions Run `53238263457`（`3m21s` 零警告）與 `ALL_6_ENDPOINTS_OK` 維持歷史基準。 |
| 本輪 v6 數據產物門禁 | 3 份重建 JSON 均通過嚴格 RFC 8259、零貨幣符號、零禁用舊域名、2A `minPriceHkd: null`、`chmod 0644` 及交易帶 `< 4 MiB` 體積驗證。 |
| 本輪 v6 程式／文件與 E2E 驗證 | 由本輪 coordinator 整合執行 `py_compile`、`node --check`、`pytest tests/unit`、Playwright 雙視窗及 `verify_drive_handoff.py` 後附於 PR 描述供審查。 |

表註：未獲人工合併前，線上生產站仍維持 `main` 既有 v5 版本；v6 PR 合併後需再次執行線上雙視窗 smoke 驗收。

---

## 六、待核實／阻塞

**7、殘餘風險與後續審查項目**：第一，Dependabot PR #11／#12／#13 維持 `OPEN` 待 Don 獨立評估（尤其 PR #13 主版升級須先確認 `middleware.js` `next()` 於 Vercel Preview 之表現）；第二，172 個現役重用代碼歷史退市分段尚待後續補齊；第三，清盤退市與現金私有化要約尚未區分（現暫以 `delistingHaircut50Expectancy` 壓力檢驗揭露）；第四，Tab 3 `tech-screener.json` 延遲載入及組合曲線真每日盯市（Daily MTM NAV）回放列為 v7 Backlog。

---

## 七、下一步

**8、人工審閱與上線流程**：第一步，人工審查 `feat/hkex-quant-screener-v6` PR diff、CI `PR Quality Gate` 與 `docs/model-audit-v5-and-v6-calibration.md`；第二步，確認接受 `F7a` 與 `top4` 組合誠實修正後再手動合併至 `main`；第三步，合併後觸發或檢查 GitHub Pages 部署與雙視窗線上驗收；第四步，由 Don 獨立裁決 PR #11／#12／#13。

---

## 八、驗收

**9、九項標準交付摘要表**

| 交付欄位 | 本輪實況紀錄 |
| :--- | :--- |
| 日期時間（香港） | 2027-01-02 15:55 HKT |
| 帳戶與階段 | `anthonylam1030@gmail.com`｜v6 模型深度審計、修復、8 年數據重建與文件同步（PR 待人工審閱） |
| 現行檔版本 | `main@940a14f`（生產基準）；`feat/hkex-quant-screener-v6`（v6 校準交付分支，不自動合併） |
| 改動分頁及格位 | `scripts/hkex_backtest/*`、`scripts/run_hkex_backtest.py`、`scripts/update_hkex_screener_daily.py`、`screener/*`（不含 `screener.js`／`indicators.js`）、`data/*.json`、`tests/*` 及 3 份 `docs/*.md` |
| 原值／重算值 | `F7a` `DSR 0.1513 → 0.0116`、`NW t +3.41 → +0.28`；`top4` `rs_liq_blend` `889,279 → 508,506 港元`；`mcap unknown → 0 筆`；交易帶 `3.01 MiB` |
| 來源 | 本地實測 `data/hkex-backtest-summary.json`、`data/hkex-portfolio-oos-trades.json`、`data/hkex-screener-daily.json`、授權 `proxy.finance.qq.com` 與披露易官方名錄 |
| 測試 | 本文件與兩份專報通過零貨幣符號、零禁用舊域名、禁項目符號／半形編號、雙欄上限表與 2A 規範檢查；整套 unit／Playwright 結果隨 v6 PR 檢附 |
| 未完成 | v6 PR 人工審閱合併、合併後線上 smoke、Dependabot PR #11／#12／#13 裁決，以及 4 項 v7 Backlog |
| 驗收結論 | **v6 審計修復與實證重建已落地於 `feat/hkex-quant-screener-v6`，嚴守 2A 與 6A 紅線並靜待人工審查合併** |

表註：所有數據均取自本輪工具實測輸出，無虛構或佔位符；6A 受保護三檔維持 2026-12-29 原始時間戳記。

---

## 九、交回

**10、後續接手指引**：任何帳戶後續接手時，請先讀本檔、`docs/model-audit-v5-and-v6-calibration.md`、`docs/hkex-backtest-report.md`、`06_` 雙活通訊看板（`1HKlvaYXCriolcApeH8lphH4fQjVuVnxD`）、`12_` 同步誌（`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`）及 GitHub Issue #5 最新留言；繼續嚴守 2A（`minPriceHkd: null`）與 6A 三檔零觸碰。

---

## 參考來源

線上生產篩選器：https://gemcodex.github.io/stock-research-models/screener/
GitHub 雙活協調看板 Issue #5：https://github.com/gemcodex/stock-research-models/issues/5
GitHub Pull Request #14（Node.js 24 雙工作流已合併）：https://github.com/gemcodex/stock-research-models/pull/14
GitHub Pull Request #10（v5 已合併）：https://github.com/gemcodex/stock-research-models/pull/10
GitHub Pull Request #9（AI 品質門禁已合併）：https://github.com/gemcodex/stock-research-models/pull/9
GitHub Pull Request #11（Dependabot `OPEN`）：https://github.com/gemcodex/stock-research-models/pull/11
GitHub Pull Request #12（Dependabot `OPEN`）：https://github.com/gemcodex/stock-research-models/pull/12
GitHub Pull Request #13（Dependabot `OPEN`）：https://github.com/gemcodex/stock-research-models/pull/13
Drive 專案交接資料夾：https://drive.google.com/drive/folders/17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t
現行交接書 `00_`：https://drive.google.com/file/d/1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP/view
雙活通訊看板 `06_`：https://drive.google.com/file/d/1HKlvaYXCriolcApeH8lphH4fQjVuVnxD/view
對話同步誌 `12_`：https://drive.google.com/file/d/1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR/view
