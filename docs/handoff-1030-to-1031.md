# HKEX 港股技術分析 8 年實證回測與「100 倍好用」雙模式篩選器｜1030 交棒 1031 現行靜態交接書（v1 已合併上線版）

**核心結論**：帳戶 `1030`（`anthonylam1030@gmail.com`）與 4 人 Swarm 團隊已完成 **v1 全部後端回測引擎、實盤 8 年回測、`screener/` 1A 三頁籤雙模式工作台升級、每日純標準函式庫自動化管線、CI 加固、PR #4 合併至 `main`（Merge Commit `c2d4b715a31de86025fd3c2e32d42aa7dc0957f9`）、GitHub Pages 生產上線與首輪冷快取 GitHub Actions 實跑（Run `53097621603`，2 分 26 秒成功並推送 `df230e9`）**。全程嚴格遵守 **2A 修訂（徹底取消「股價至少 1 港元」限制）** 及 **6A 靜態交接紅線（零改動自動接力狀態機、執行看板與 Don 派工指令板）**。現由帳戶 `1031`（`anthonylam1031@gmail.com`）無縫接手 **v2 上線後增強與持續維護清單**。

---

## 一、目標和範圍

**1、任務里程碑與交棒邊界**：用戶透過 `/grill me` 鎖定六項決策並以 `/swarm` 授權推進完整 v1 落地。現 v1 已全數於 `gemcodex/stock-research-models` 生產環境運行：原有 `screener/` 已原地升級為三頁籤雙模式工作台（保留單一網址及 `gemcodex` 導航），`rsi-divergence/` 與 `models/` 維持零改動。`1031` 接手範圍為獨立線上覆核、2026 第二期半仙價位顯示微調、v2 組合層回測與南向資金增強，以及退市股歸檔防倖存者偏差。

**2、六項鎖定決策對照表**

| 決策編號 | 現行落地狀態 |
| :--- | :--- |
| 1A 入口方案 | 已合併上線：原地升級 `screener/` 為三頁籤雙模式工作台，保留原有 6 大市場 184 股估值池與 `screener.js`／`indicators.js` 零修改。 |
| 2A 修訂股票池 | 已強制執行：僅設滯後 20 日均成交額達 1,000 萬港元流動性門檻，**徹底取消「股價至少 1 港元」限制**（JSON 設 `"minPriceHkd": null`、`"priceFloorRemoved": true`）；日常覆蓋全部 `2,473` 隻主板股（保留 `1,193` 至 `1,194` 隻低於 1 港元股），不預設隱藏。 |
| 3A 週期與成本 | 已落地：短線 `short_3_15d` 與中線 `medium_15_60d` 雙軌、長倉配合恒指熊市現金防守（`RG`）、雙邊 0.50%（50 bps）基準成本另加 0.75%（75 bps）及 1.00%（100 bps）壓力測試，自建乘法總回報復權。 |
| 4A 互動功能 | 已全數上線：`F1` 至 `F7` 排行榜與 DSR 徽章、恒指／科指體制雷達、六層港股陷阱盾（不含 1 港元排除）、2026 價位表對齊交易執行卡與整數手數／法定費用計算器、瀏覽器端 2,000 日迷你回測器、可視化 AND／OR 條件組合與 `localStorage` 持久化、表格↔迷你圖表網格切換及 4 股並排對比。 |
| 5A 交付切分 | 原訂 `1030` 與 `1031` 的 v1 全數功能已提前於本輪完成並合併上線；`1031` 直接基於穩定生產環境推進 v2 迭代。 |
| 6A 靜態交接紅線 | **嚴禁改動、覆寫或留言於**自動接力狀態機 `1AMeR_Qz5BlTbMn-bqR7UJyOf5u6ADL-m`、執行看板 `1xJlTv2oD3nJCTh27sz5KfDY5ztkWkp9F` 及 Don 派工指令板 `1LtTtwR29pNe9lmtzG_Dj2IC_KyfsTvTx-XAmzHTb5ig`，避免觸發 35 分鐘跨戶口故障轉移。 |

表註：本文件所有金額與比例均禁絕貨幣符號字元，統一採用「港元」或「HKD」標示。

---

## 二、資料截點／更新時間

**3、數據與線上部署時間基準**：港交所主板名單日期為 2027 年 1 月 4 日檔期（最新交易日截點 `2026-12-31`）；回測摘要 `data/hkex-backtest-summary.json` 生成時間為 `2027-01-01 08:36 HKT`（IS `2019-11-01` 至 `2023-12-31`、Purge 60 交易日、OOS `2024-04-01` 至 `2026-12-31`）；PR #4 合併時間為 `2027-01-01T05:58:54Z`（`2027-01-01 13:58 HKT`）；首輪冷快取每日 Actions 更新時間為 `2027-01-01T06:01:42Z`（`2027-01-01 14:01 HKT`），此後每個交易日約 `18:15 HKT`（`15 10 * * 1-5` UTC）自動刷新；授權數據端點僅限 `proxy.finance.qq.com` 旗下 `newfqkline/get` 介面。

---

## 三、唯一現行版本

**4、倉庫、線上環境與雲端資產唯一真實來源（SSOT）**

| 項目類型 | 唯一現行識別與狀態 |
| :--- | :--- |
| 授權 Git 倉庫與本機分支 | `/home/antigravity/gemcodex/stock-research-models`（本機維持 `feat/hkex-quant-backtest-engine`；PR #4 已合併進 `main`，分支保留未刪） |
| 關鍵 Git Commit SHA | M1–M3 引擎 `dd1345569aec93d6cad0a02e64b48ce821467dcf`；M5 初版交接 `24be77cf4f077f9b5c438cc7afd8461ffca85c2c`；Swarm v1 前端與管線 `ff3ef8883686e39390054eaff35ede50ee1e0bc7`；CI 加固 `a6bc1e310729d3de25d2401c84c3e51e4237c0c3`；**PR #4 `main` 合併 `c2d4b715a31de86025fd3c2e32d42aa7dc0957f9`**；首輪每日 CI 數據更新 `df230e9` |
| 線上生產網址與 CI Run | Pages `gemcodex.github.io/stock-research-models/screener/`（部署 Run `53097598819` 成功）；每日掃描 Actions `Update HKEX Daily Quant Screener`（首輪實跑 Run `53097621603` 成功，費時 2 分 26 秒） |
| Drive 交接資料夾 | `04_程式網站與驗收工具/HKEX技術分析回測與篩選器_雙活協作`（Folder ID：`17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t`） |
| `00_HKEX技術分析回測與篩選器_1030與1031現行交接.md` | File ID：`1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP`（與本檔 `docs/handoff-1030-to-1031.md` 同步） |
| `01_hkex-screener-100x-spec.md` | File ID：`1hOBFFlKtZtGjaSXtDiV_zdrb8VtkCJm2`（v1 設計藍圖，對應 `docs/hkex-screener-100x-spec.md`） |
| `02_hkex-backtest-report.md` | File ID：`13ARpuKCF8xMvBV1w7UqERjjtepEuQSVR`（實證報告，對應 `docs/hkex-backtest-report.md`） |
| `03_hkex-backtest-summary.json` | File ID：`1te3pw-DCRHz0zhUx8B0r0ig9g2u2ZoIN`（292 KB，嚴格 RFC 8259，對應 `data/hkex-backtest-summary.json`） |
| `04_hkex_backtest_code_and_e2e_snapshot.tar.gz` | File ID：`1Aug12jSDsrP5n-7nEd5eShYx7ODRQAqB`（227 KB，M1–M5 回測引擎與 E2E 基線快照） |
| `05_hkex_100x_screener_and_pipeline_snapshot.tar.gz` | File ID：`1Dhgu6xvGCexyE8xpLu3fbL4BKG-wtg9s`（694 KB，Swarm v1 前端、每日管線、Actions 與 Playwright QA 快照） |
| 對話同步誌與總索引 | `12_HKEX與跨項目_對話同步誌.md`（`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`，已更新至 `**15、**`）；`00_全Project最新對話總索引_README.md`（`1q0JwlnPYPGgwipPgbye7NDD_E8pm0Sao`） |

表註：未授權倉庫及本機舊路徑（如 `/home/antigravity/stock-research-models`、`gemcodex/gemcodex` 及其他公開倉庫）均未改動且繼續嚴禁觸碰。

---

## 四、已完成（v1 實證數據與上線成果）

**5、後端純標準函式庫回測引擎、微結構與每日管線**：`scripts/hkex_backtest/`（8 檔）與 `scripts/run_hkex_backtest.py` 採純 Python 3.12 stdlib，涵蓋 `data_loader.py`、`corporate_actions.py`（乘法總回報復權修復拆股斷崖與負價問題）、`microstructure.py`（2026 Phase 1／Phase 2 11 級價位表、劃一 0.0042% 股份交收費、單邊 0.1127% 與雙邊 0.2254% 法定稅費及富途／IBKR 整數手數試算）、`indicators.py`、`strategies.py`（`F1` 至 `F7` 共 24 變體）、`engine.py` 及 `stats.py`（Bailey & López de Prado 2014 DSR 與 Newey-West HAC）。每日管線 `scripts/update_hkex_screener_daily.py` 已支援 `--count 420` 參數（與冷快取 fallback），`.github/workflows/update-hkex-screener.yml` 已加固為 `timeout-minutes: 30`、`--count 420` 及 3 次 `git pull --rebase --autostash` 推送重試 loop，實跑 2 分 26 秒完成冷快取全主板掃描。

**6、`screener/` 原地雙模式三頁籤工作台（已上線）**：新增 `screener/trade-card.js`、`screener/mini-backtest.js`、`screener/rule-builder.js`、`screener/hkex-quant.js`，並原地升級 `screener/index.html` 與 `screener/screener.css`（完全不改動既有 `screener/screener.js` 及 `screener/indicators.js`）。頁籤 1「港股實證量化篩選」（預設，顯示 `2,473` 股與 `BEAR` 體制雷達）、頁籤 2「策略回測實驗室」（完整 24 策略與 50／75／100 bps 切換）、頁籤 3「6 大市場 184 股估值池」（原封保留 44 個 DOM ID 與 `184` 股），並依 Modern Web Guidance 落實鍵盤頁籤、原生 `<dialog closedby="any">`、響應式零橫向溢位與無障礙對比。

**7、港股主板 8 年實盤回測關鍵數字（源自 `data/hkex-backtest-summary.json`）**

| 實證指標 | 實盤數值與結論 |
| :--- | :--- |
| 股票池覆蓋（遵守 2A 修訂） | 回測主板 HKD 股本及 REIT 共 `2,473` 隻，成功讀取 `2,470` 隻（失敗 0 隻），活躍 `2,369` 隻、陳舊停牌 `104` 隻；**保留 `1,194` 隻低於 1 港元股份（佔 48.3%）**，合資格股日 `983,526` 筆。每日即時掃描 `data/hkex-screener-daily.json`（Actions Run `53097621603` 輸出 `3,350,948` bytes）亦核實 `active=2369`、`stale=104`、`sub1=1193`、`liquid10m=632`。 |
| 復權異常與多重檢定基數 | 企業行動異常共 `5,381` 筆（未解釋跳空逾 35% 共 5,288 筆、順延除淨 34 筆、殘餘跳空 32 筆、極端派息 11 筆、順延拆股 11 筆、未解析備註 5 筆）；`totalTrialsN = 24`，`varSrAcrossTrials = 0.01230102`。 |
| 截至 `2026-12-31` 大市體制 | **`bear`（熊市防守）**。恒指收 `22,773.48`（低於 SMA50 `22,911.97` 及 SMA200 `24,549.58`，60 日跌 6.21%）；科指收 `3,528.55`（低於 SMA50 `3,682.83` 及 SMA200 `4,433.02`，60 日跌 16.45%）。 |
| 四大樣本外基準 | 恒指 OOS `+37.68%`（最大回撤 21.8%、Sharpe `+0.64`）；盈富 `02800` OOS `+51.23%`（回撤 20.1%、Sharpe `+0.79`）；等權流動股 OOS `+14.12%`（回撤 38.4%、Sharpe `+0.32`）；隨機進場零假設 OOS `-30.19%`（單筆 `-0.468%`）。 |
| 推廣分級與風險信號 | `0` 個 `verified`（受 2025 單一年貢獻逾 50% 及 DSR 門檻限制）、**`17` 個 `watch`**、**`7` 個 `ineffective`**。歷史熊市前瞻 20 日均回報 `-2.78%`（下跌比例 58.9%），對比牛市 `+1.28%`；RSI 頂背馳 OOS 共 2,105 事件，20 日下跌比例 54.0%。 |
| 顯著正 Alpha vs 已證偽 | 前四強（100 bps 下仍為正）：`F7b_RS_NEW_HIGH`（E50 `+1.13%`、DSR `0.625`、NW t `+3.82`）、`F1b_MINERVINI_S2_RG`（`+1.70%`、NW t `+3.62`）、`F7a_XS_RS_MOM`（`+1.74%`、NW t `+3.42`）、`F6b_MTF_WK_RSI50_SQZ`（`+1.88%`、NW t `+2.56`）；超賣反彈 `F3b_DEEP_OVERSOLD_BB_RG`（E50 `+5.23%`、PF 2.20 惟 IS `-3.88%`）；已證偽：`F4a_RSI_DIV_V2`（`-1.71%`）、`F4b_MACD_DIV`（`-1.63%`）、`F4a_RSI_DIV_V2_RG`（`-0.92%`）、`F3a_CONNORS_RSI2`（`-0.15%`）、`F3a_CONNORS_RSI2_RG`（`+0.01%`）、`F5a_POCKET_PIVOT`（`-0.03%`）、`F6a_MTF_WK_EMA10_D_PB`（`-0.03%`）。 |

表註：現行股票池未包含 2018 至 2026 年已除牌或私有化股份，具倖存者偏差（已於 JSON `survivorshipDisclosureZh`、報告及線上 Tab 2 介面明確披露）。

**8、6A 靜態交接不變性保證**：本輪全流程僅於專案資料夾 `17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t` 與對話同步誌／總索引作業，**完全未修改、未覆寫、未留言於**以下三個受保護自動接力檔案：`01_自動接力狀態機.json`（ID：`1AMeR_Qz5BlTbMn-bqR7UJyOf5u6ADL-m`）、`02_自動接力執行看板與日誌.md`（ID：`1xJlTv2oD3nJCTh27sz5KfDY5ztkWkp9F`）及 `00_Don派工指令板`（ID：`1LtTtwR29pNe9lmtzG_Dj2IC_KyfsTvTx-XAmzHTb5ig`）。

---

## 五、已驗證

**9、全套自動化與生產實測驗證紀錄**：JS 語法 `node --check` 通過 `screener/` 全部 6 檔；單元測試 `/opt/pipx/bin/pytest tests/unit -q`（含 `test_update_hkex_screener_daily.py` `--count 420` 測試及 `test_js_python_parity.py` 9/9 數值對齊）實測 **188 passed, 1 skipped**；本機 Playwright 雙視窗 `tests/e2e_screener_playwright.py` 通過並完成 3 項排版修復覆核；M1–M5 獨立回歸 `run_e2e.py --tier all --phase all` **145 passed, 0 skipped**；PR #4 合併後線上 Pages 部署（Run `53097598819`）成功，三大端點均返回 **HTTP 200**（`screener/` 48,335 bytes、`hkex-backtest-summary.json` 298,550 bytes、`hkex-screener-daily.json` 3,350,976 bytes）；線上生產網址 Playwright 冒煙測試 `LIVE_PROD_PLAYWRIGHT_OK`（桌面 `1440×900` 頁籤 1 顯示 `2,473` 股與 `BEAR` 體制、低於 1 港元可見、頁籤 2 `24` 策略、頁籤 3 `184` 股；手機 `390×844` 三頁籤均 `sw=cw=bsw=390`，零 Console／Page／網站 4xx-5xx 錯誤）；冷快取每日 Actions Run `53097621603` 實跑成功（`OK active=2369 stale=104 sub1=1193 liquid10m=632 bytes=3350948`，提交 `df230e9`）；`verify_drive_handoff.py` 通過（6A 三檔零改動）。

---

## 六、待核實／阻塞

**10、已識別研究局限與小項觀察**：第一，現行股票池具倖存者偏差（未納已除牌股），未來須靠每日快照持續歸檔緩解；第二，2025 年單一年盈利貢獻偏高導致暫無策略升格 `verified`（17 個為 `watch`），判讀須配合 DSR 與大市 `bear` 體制警示；第三，港交所 2026 第二期價位表下 `(1.00, 10.00]` 區間的合法半仙價（如 `01228` `2.065`）在 `rawClose` 目前四捨五入至 2 位小數，而 `suggestedEntry` 與 `lotEntryCostHkd` 保留精確半仙價，建議 `1031` 於 v2 顯示層統一至 3 位小數；第四，GitHub Actions 提示 `actions/checkout@v4` 與 `actions/setup-python@v5` 將於 Node.js 24 棄用提醒（目前正常運行），可於 v2 順手升級版本。

---

## 七、下一步（供 1031 接手 v2 上線後迭代清單）

**11、1031 v2 具體執行優先序**：第一，**獨立線上覆核與主站導航檢查**：於 `gemcodex.github.io/stock-research-models/screener/` 獨立抽檢桌面及手機視覺與交易執行卡互動，如用戶需要再核實 `gemcodex/gemcodex` 首頁連入本篩選器之連結；第二，**半仙價位顯示一致化**：於 `scripts/update_hkex_screener_daily.py` 及 `screener/trade-card.js` 支援 `[1.00, 10.00]` 港元區間 `.xx5` 合法價位保留 3 位小數，令顯示 `rawClose` 與 `lotEntryCostHkd` 分毫不差；第三，**v2 量化功能擴充**：於 Tab 2 加入多倉位組合層資金曲線模擬器、自選觀察清單與價格／訊號警報匯出、接入真實每日南向港股通淨流入欄位，並規劃每季自動重算 `data/hkex-backtest-summary.json`；第四，**除牌股歸檔防倖存者偏差**：利用每日掃描快照建立退市／長期停牌代碼歸檔表，供後續重跑 8 年回測消除偏差；第五，**CI 版本維護**：觀察每日 `18:15 HKT` 排程穩定度，必要時將 Actions 升級至支援 Node.js 24 的新版本。

---

## 八、驗收

**12、九項標準交付摘要表**

| 交付欄位 | 本輪實況紀錄 |
| :--- | :--- |
| 日期時間（香港） | 2027-01-01 14:03 HKT |
| 帳戶與階段 | `anthonylam1030@gmail.com`（`1030`＋4 人 Swarm）｜v1 全流程完成、PR #4 合併上線、Actions 首輪實跑成功並更新 `1031` 靜態 v2 交接包 |
| 現行檔版本 | `main` 合併提交 `c2d4b715a31de86025fd3c2e32d42aa7dc0957f9`（Actions 更新 `df230e9`）；本機分支 `feat/hkex-quant-backtest-engine`（含 CI 加固 `a6bc1e3`）；Drive `17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t`（`00_` 至 `05_` 全齊） |
| 改動分頁及格位 | v1 新增／更新後端 `scripts/hkex_backtest/`、`scripts/run_hkex_backtest.py`、`scripts/update_hkex_screener_daily.py`、`scripts/verify_drive_handoff.py`、`.github/workflows/update-hkex-screener.yml`、`screener/` 6 檔、`data/hkex-backtest-summary.json`、`data/hkex-screener-daily.json`、`tests/` 及 `docs/` 3 檔；零改動 `screener.js`、`indicators.js`、`rsi-divergence/`、`models/` |
| 原值／重算值 | 維持 2A 取消 1 港元股價下限（`minPriceHkd: null`、`priceFloorRemoved: true`）；CI 由冷快取 2,000 日／20 分鐘逾時風險加固為 `--count 420`／30 分鐘＋3 次 rebase 重試，實跑 2 分 26 秒完成 |
| 來源 | 授權端點 `proxy.finance.qq.com`、港交所現行主板名單與 2026 官方費用價位表、既有 `hkex-rsi-divergence.json`／`hkex-mainboard-index.json`／`tech-screener.json` |
| 測試 | `node --check` 6/6；單元 `188 passed, 1 skipped`；本機＋線上 Playwright 雙視窗 OK；M1–M5 回歸 `145/145`；Actions Run `53097621603` 成功；Pages Run `53097598819` 三端點 HTTP 200；`verify_drive_handoff.py` `VERIFY_DRIVE_HANDOFF_OK` |
| 未完成 | 轉入 `1031` v2 增強清單（線上獨立抽檢、半仙價 3 位小數顯示、組合層回測模擬器、南向淨流入與退市股歸檔） |
| 驗收結論 | **v1 已穩定上線生產環境**、數據與 6A 紅線全部核實合規，`1030` 階段正式封存交付予 `1031` |

表註：全部 commit SHA、Run ID、Byte 數與測試結果均直接來自本輪工具實測輸出，零估算或佔位符。

---

## 九、交回

**13、1031 接手與回報方式**：`1031` 接手 v2 時請先讀本檔 `00_`（ID：`1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP`）與同步誌 `12_HKEX與跨項目_對話同步誌.md`（ID：`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`）第 `**15、**` 條，完成任何改動後以「只追加、不刪改」原則追加第 `**16、**` 條，並嚴格維持不觸碰 6A 三個自動接力系統檔。

---

## 參考來源

線上生產篩選器（GitHub Pages）：https://gemcodex.github.io/stock-research-models/screener/
GitHub Pull Request #4（已合併）：https://github.com/gemcodex/stock-research-models/pull/4
GitHub Pages 部署 Run `53097598819`：https://github.com/gemcodex/stock-research-models/actions/runs/53097598819
GitHub Actions 每日掃描首輪實跑 Run `53097621603`：https://github.com/gemcodex/stock-research-models/actions/runs/53097621603
Drive 專案交接資料夾（`HKEX技術分析回測與篩選器_雙活協作`）：https://drive.google.com/drive/folders/17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t
`00_HKEX技術分析回測與篩選器_1030與1031現行交接.md`：https://drive.google.com/file/d/1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP/view
`01_hkex-screener-100x-spec.md`：https://drive.google.com/file/d/1hOBFFlKtZtGjaSXtDiV_zdrb8VtkCJm2/view
`02_hkex-backtest-report.md`：https://drive.google.com/file/d/13ARpuKCF8xMvBV1w7UqERjjtepEuQSVR/view
`03_hkex-backtest-summary.json`：https://drive.google.com/file/d/1te3pw-DCRHz0zhUx8B0r0ig9g2u2ZoIN/view
`04_hkex_backtest_code_and_e2e_snapshot.tar.gz`：https://drive.google.com/file/d/1Aug12jSDsrP5n-7nEd5eShYx7ODRQAqB/view
`05_hkex_100x_screener_and_pipeline_snapshot.tar.gz`：https://drive.google.com/file/d/1Dhgu6xvGCexyE8xpLu3fbL4BKG-wtg9s/view
`12_HKEX與跨項目_對話同步誌.md`：https://drive.google.com/file/d/1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR/view
`00_全Project最新對話總索引_README.md`：https://drive.google.com/file/d/1q0JwlnPYPGgwipPgbye7NDD_E8pm0Sao/view
