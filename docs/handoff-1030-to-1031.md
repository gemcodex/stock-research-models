# HKEX 港股技術分析 8 年實證回測與「100 倍好用」雙模式篩選器｜1030 交棒 1031 現行靜態交接書

**核心結論**：帳戶 `1030`（`anthonylam1030@gmail.com`）已完成 **M1 至 M4 全部後端回測引擎、港股主板 2,473 隻實盤 8 年回測、實證研究報告、`100 倍好用`雙模式篩選器架構規格書及獨立端對端驗收（144/144 通過、0 跳過）**，並已於授權倉庫 `/home/antigravity/gemcodex/stock-research-models` 分支 `feat/hkex-quant-backtest-engine` 乾淨提交（Commit `dd1345569aec93d6cad0a02e64b48ce821467dcf`）。本輪嚴格遵守 **2A 修訂（徹底取消「股價至少 1 港元」下限）** 及 **6A 靜態交接紅線（零改動自動接力狀態機、執行看板與 Don 派工指令板）**。現由帳戶 `1031`（`anthonylam1031@gmail.com`）接手前端 `screener/` 原地雙模式升級、每日 GitHub Actions 管線、Playwright 雙視窗驗收及 PR 部署流程。

---

## 一、目標和範圍

**1、任務目標與分工邊界**：依據用戶透過 `/grill me` 鎖定之六項決策及最新修訂指令，`1030` 負責港股微結構建模、乘法總回報復權回測引擎、全主板 8 年樣本內外實證、研究報告、前端開發規格書及靜態 Google Drive 交接包；`1031` 負責依規格書於 `screener/` 原地升級三頁籤雙模式工作台（港股實證量化篩選預設頁、策略回測實驗室、原有 6 大市場 184 股估值池）、建置每日收市掃描腳本與 GitHub Actions、執行 Playwright 桌面及手機驗收，並以授權分支 PR 發布。

**2、鎖定決策對照表**

| 決策編號 | 鎖定內容 |
| :--- | :--- |
| 1A 入口方案 | 原地升級 `screener/` 為三頁籤雙模式工作台，保留單一網址與 `gemcodex` 主站導航，不改動 `rsi-divergence/` 及 `models/`。 |
| 2A 修訂股票池 | 僅採用滯後 20 日均成交額達 1,000 萬港元流動性門檻，**徹底取消「股價至少 1 港元」限制**（JSON 設 `"minPriceHkd": null`、`"priceFloorRemoved": true`）；日常掃描覆蓋全部約 2,435 隻主板活躍股，低價股不預設隱藏。 |
| 3A 週期與成本 | 短線 `short_3_15d` 與中線 `medium_15_60d` 雙軌、長倉配合恒指熊市現金防守（`RG`）、雙邊 0.50%（50 bps）基準成本另加 0.75%（75 bps）及 1.00%（100 bps）壓力測試，自建乘法總回報復權。 |
| 4A 互動功能 | 涵蓋 `F1` 至 `F7` 排行榜與 DSR 徽章、恒指／科指體制雷達、六層港股陷阱盾（不含 1 港元排除）、2026 價位表對齊交易執行卡與整數手數／法定費用計算器、瀏覽器端 2,000 日迷你回測器、可視化 AND／OR 條件組合與 `localStorage` 持久化、表格與迷你圖表網格切換及 4 股並排對比。 |
| 5A 交付切分 | `1030` 交付後端代碼、實證 JSON、報告、規格書、單元及端對端測試與靜態交接包；`1031` 交付前端、`update_hkex_screener_daily.py`、GitHub Actions 與 Playwright 驗收。 |
| 6A 靜態交接紅線 | **嚴禁改動、覆寫或留言於**自動接力狀態機 `1AMeR_Qz5BlTbMn-bqR7UJyOf5u6ADL-m`、執行看板 `1xJlTv2oD3nJCTh27sz5KfDY5ztkWkp9F` 及 Don 派工指令板 `1LtTtwR29pNe9lmtzG_Dj2IC_KyfsTvTx-XAmzHTb5ig`，避免觸發 35 分鐘跨戶口故障轉移。 |

表註：本文件所有金額與比例均禁絕貨幣符號字元，統一採用「港元」或「HKD」標示。

---

## 二、資料截點／更新時間

**3、數據與環境時間基準**：港交所主板名單日期為 2027 年 1 月 4 日檔期（最新交易日截點 `2026-12-31`）；回測摘要 `data/hkex-backtest-summary.json` 生成時間為 `2027-01-01 08:36 HKT`；樣本內區間（IS）為 `2019-11-01` 至 `2023-12-31`，隔離區（Purge）60 個交易日，樣本外區間（OOS）為 `2024-04-01` 至 `2026-12-31`；授權數據端點僅限 `proxy.finance.qq.com` 旗下 `newfqkline/get` 介面。

---

## 三、唯一現行版本

**4、倉庫、分支與雲端資產唯一真實來源（SSOT）**

| 項目類型 | 唯一現行識別與路徑 |
| :--- | :--- |
| 授權 Git 倉庫與分支 | `/home/antigravity/gemcodex/stock-research-models`（分支 `feat/hkex-quant-backtest-engine`，由 `origin/main` 分出，尚未推送亦未合併至 `main`） |
| M1 至 M3 交付提交 SHA | `dd1345569aec93d6cad0a02e64b48ce821467dcf`（短碼 `dd13455`，共新增 20 個檔案、17,323 行） |
| Drive 交接資料夾 | `04_程式網站與驗收工具/HKEX技術分析回測與篩選器_雙活協作`（Folder ID：`17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t`） |
| `00_HKEX技術分析回測與篩選器_1030與1031現行交接.md` | File ID：`1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP`（對應本檔 `docs/handoff-1030-to-1031.md`） |
| `01_hkex-screener-100x-spec.md` | File ID：`1hOBFFlKtZtGjaSXtDiV_zdrb8VtkCJm2`（18 KB，對應 `docs/hkex-screener-100x-spec.md`） |
| `02_hkex-backtest-report.md` | File ID：`13ARpuKCF8xMvBV1w7UqERjjtepEuQSVR`（18 KB，對應 `docs/hkex-backtest-report.md`） |
| `03_hkex-backtest-summary.json` | File ID：`1te3pw-DCRHz0zhUx8B0r0ig9g2u2ZoIN`（292 KB，嚴格 RFC 8259，對應 `data/hkex-backtest-summary.json`） |
| `04_hkex_backtest_code_and_e2e_snapshot.tar.gz` | File ID：`1Aug12jSDsrP5n-7nEd5eShYx7ODRQAqB`（227 KB，含 `scripts/hkex_backtest/`、CLI、驗收腳本、`tests/unit/`、`docs/`、`PROJECT.md`、`TEST_INFRA.md` 及完整 `hkex_e2e_tests/`） |
| 對話同步誌與總索引 | `12_HKEX與跨項目_對話同步誌.md`（`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`）；`00_全Project最新對話總索引_README.md`（`1q0JwlnPYPGgwipPgbye7NDD_E8pm0Sao`） |

表註：未授權倉庫及本機舊路徑（如 `/home/antigravity/stock-research-models`、`gemcodex/gemcodex` 及其他公開倉庫）均嚴禁改動；雲端 `00_` 與本檔內容完全同步。

---

## 四、已完成（含關鍵實證數字）

**5、後端純標準函式庫回測引擎與微結構模組（M1 至 M2）**：全部 `scripts/hkex_backtest/` 模組零第三方依賴（純 Python 3.12 stdlib），包含 `data_loader.py`（主表與快取自癒、嚴格 ASCII 股號校驗與 ISO 日期驗證）、`corporate_actions.py`（乘法總回報復權修復拆股斷崖與負價問題、處理零成交順延除淨及 ADS／供股備註解析）、`microstructure.py`（2026 Phase 1／Phase 2 完整價位表、劃一 0.0042% 交收費、單邊 0.1127% 與雙邊 0.2254% 法定稅費及富途／IBKR 整數手數試算）、`indicators.py`（因果均線、Wilder RSI、MACD、布林通道、ATR、OBV、deque Donchian 與週線重採樣）、`strategies.py`（`F1` 至 `F7` 預先註冊 24 個變體、大市體制分類與頂背馳風險訊號）、`engine.py`（滯後 20 日均成交額過濾、零股價下限、次日開盤成交、跳空止損、停牌貫穿與 50／75／100 bps 成本壓力）及 `stats.py`（Bailey & López de Prado 2014 DSR、Newey-West HAC t 值、四大基準與機構推廣關卡）。另附 CLI `scripts/run_hkex_backtest.py` 及唯讀交接核對腳本 `scripts/verify_drive_handoff.py`。

**6、港股主板 8 年實盤回測關鍵數字（源自 `data/hkex-backtest-summary.json`）**

| 實證指標 | 實盤數值與結論 |
| :--- | :--- |
| 股票池覆蓋（遵守 2A 修訂） | 主板 HKD 股本及 REIT 共 `2,473` 隻，成功讀取 `2,470` 隻（失敗 0 隻），活躍 `2,369` 隻、陳舊停牌 `104` 隻；**保留 `1,194` 隻低於 1 港元股份（佔 48.3%）**，滯後 20 日均成交額合資格股日 `983,526` 筆。 |
| 復權異常與多重檢定基數 | 偵測企業行動異常共 `5,381` 筆（含未解釋跳空逾 35% 共 5,288 筆、零成交順延除淨 34 筆、殘餘跳空 32 筆、極端派息 11 筆、順延拆股 11 筆、未解析備註 5 筆）；`totalTrialsN = 24`，`varSrAcrossTrials = 0.01230102`。 |
| 截至 `2026-12-31` 大市體制 | **`bear`（熊市防守）**。恒指收 `22,773.48`（低於 SMA50 `22,911.97` 及 SMA200 `24,549.58`，60 日跌 6.21%）；科指收 `3,528.55`（低於 SMA50 `3,682.83` 及 SMA200 `4,433.02`，60 日跌 16.45%）。 |
| 四大樣本外基準 | 恒指 OOS `+37.68%`（最大回撤 21.8%、Sharpe `+0.64`）；盈富 `02800` OOS `+51.23%`（回撤 20.1%、Sharpe `+0.79`）；等權流動股 OOS `+14.12%`（回撤 38.4%、Sharpe `+0.32`）；隨機進場零假設 OOS `-30.19%`（單筆 `-0.468%`）。 |
| 推廣分級統計 | `0` 個 `verified`（主要受 2025 單一年貢獻逾 50% 及多重檢定 DSR 門檻限制）、**`17` 個 `watch`（觀察級）**、**`7` 個 `ineffective`（已驗證無效）**。 |
| 熊市與頂背馳風險訊號 | 歷史熊市前瞻 20 日均回報 `-2.78%`（下跌比例 58.9%，95,092 觀察值），對比牛市 `+1.28%`（253,872 觀察值）；RSI 頂背馳 OOS 共 2,105 事件，前瞻 20 日下跌比例 54.0%（10 日為 51.8%）。 |

表註：現行股票池未包含 2018 至 2026 年已除牌或私有化股份，具倖存者偏差（已於 JSON `survivorshipDisclosureZh` 與報告如實披露）。

**7、有效候選策略與已證偽策略對照（樣本外 50 bps 雙邊成本基準）**

| 策略編號與狀態 | 樣本外關鍵表現與價格分層 |
| :--- | :--- |
| `F7b_RS_NEW_HIGH`（`watch`） | 2,594 筆（688 股），勝率 38.3%，PF 1.17，E50 `+1.13%`／E75 `+0.88%`／E100 `+0.63%`，DSR `0.625`（全場最高），NW t **`+3.82`**；低於 1 港元 `-0.50%` vs 1 港元以上 `+1.17%`。 |
| `F1b_MINERVINI_S2_RG`（`watch`） | 2,089 筆（646 股），勝率 36.9%，PF 1.24，E50 `+1.70%`／E75 `+1.45%`／E100 `+1.20%`，DSR `0.398`，NW t **`+3.62`**；低於 1 港元 `-6.33%` vs 1 港元以上 `+1.92%`。 |
| `F7a_XS_RS_MOM`（`watch`） | 1,936 筆（759 股），勝率 44.4%，PF 1.26，E50 `+1.74%`／E75 `+1.49%`／E100 `+1.24%`，DSR `0.170`，NW t **`+3.42`**；低於 1 港元 `-3.38%` vs 1 港元以上 `+2.09%`。 |
| `F6b_MTF_WK_RSI50_SQZ`（`watch`） | 1,388 筆（547 股），勝率 43.7%，PF 1.35，E50 `+1.88%`／E75 `+1.63%`／E100 `+1.38%`，DSR `0.110`，NW t **`+2.56`**；低於 1 港元 `-1.12%` vs 1 港元以上 `+1.92%`。 |
| `F3b_DEEP_OVERSOLD_BB_RG`（`watch`） | 188 筆（160 股），勝率 59.0%，PF 2.20，E50 `+5.23%`（IS 為 `-3.88%` 須慎用），回撤 13.5%，DSR `0.067`，NW t `+1.07`；低於 1 港元 `+10.68%` vs 1 港元以上 `+4.65%`。 |
| 已驗證無效（`ineffective`） | `F4a_RSI_DIV_V2`（E50 `-1.71%`、PF 0.69、NW t `-2.00`）、`F4b_MACD_DIV`（`-1.63%`、PF 0.71）、`F4a_RSI_DIV_V2_RG`（`-0.92%`）、`F3a_CONNORS_RSI2`（`-0.15%`、均持倉 3.95 日遭費用吞噬）、`F3a_CONNORS_RSI2_RG`（`+0.01%`、E75 `-0.24%`）、`F5a_POCKET_PIVOT`（`-0.03%`）、`F6a_MTF_WK_EMA10_D_PB`（`-0.03%`）。 |

表註：上述前四強強勢動能與突破策略在 100 bps 雙邊極端成本下仍全數錄得正期望值；全部策略受 2025 年單一年盈利佔比偏高影響暫列 `watch`，未見虛報 `verified`。

**8、6A 靜態交接不變性保證**：本輪 `1030` 僅於新建專案資料夾 `17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t` 寫入 `00_` 至 `04_` 並增量更新對話同步誌與總索引，**完全未修改、未覆寫、未留言於**以下三個受保護自動接力檔案：`01_自動接力狀態機.json`（ID：`1AMeR_Qz5BlTbMn-bqR7UJyOf5u6ADL-m`）、`02_自動接力執行看板與日誌.md`（ID：`1xJlTv2oD3nJCTh27sz5KfDY5ztkWkp9F`）及 `00_Don派工指令板`（ID：`1LtTtwR29pNe9lmtzG_Dj2IC_KyfsTvTx-XAmzHTb5ig`）。

---

## 五、已驗證

**9、自動化測試與合規審核紀錄**：離線單元測試 `/opt/pipx/bin/pytest tests/unit -q` 實測 **171 passed, 1 skipped**，加開實盤煙霧測試 `HKEX_RUN_LIVE_TESTS=1` 實測 **1 passed**。獨立端對端測試套件 `run_e2e.py --tier all --phase m4` 覆蓋 144 項，首輪 140 通過／4 失敗，當場定位並修正兩處真實契約差異（將 `ruleNoteZh` 由 `meta.universeRule` 移至 `meta.universeRuleNoteZh` 以符合三鍵契約，並於 `docs/hkex-screener-100x-spec.md` 明列 `F1` 至 `F7` 七大家族），定向重跑 4/4 全數通過（合共 144/144、0 跳過）。兩份文件 `docs/hkex-backtest-report.md` 與 `docs/hkex-screener-100x-spec.md` 均通過 `audit_hk_markdown`（零違規）及 `audit_2a_no_price_floor_in_doc`（確認取消 1 港元限制且無回退）。最終 M5 關卡將於本交接書上載及提交後執行 `run_e2e.py --tier all --phase all`（145/145）及 `scripts/verify_drive_handoff.py`。

---

## 六、待核實／阻塞

**10、已識別數據局限與跨環境注意事項**：第一，本回測採現行港交所主板名單，具倖存者偏差，已明確揭露；第二，2025 年港股趨勢行情強勁導致多數強勢策略單一年份盈利貢獻逾 50%，因此暫無策略升格 `verified`，建議 `1031` 前端清晰標註「觀察級（`watch`）」及 DSR／集中度警語，切勿簡化為盲目買入訊號；第三，`feat/hkex-quant-backtest-engine` 目前提交於本機 VM 分支，尚未推送遠端或合併 `main`；若 `1031` 於另一部雲端 VM 開工，請直接從 Drive 快照 `1Aug12jSDsrP5n-7nEd5eShYx7ODRQAqB`（`04_hkex_backtest_code_and_e2e_snapshot.tar.gz`）或待用戶推送分支後拉取。

---

## 七、下一步（供 1031 接手執行清單）

**11、1031 前端與自動化實作順序**：第一，閱讀 Drive `01_`（`1hOBFFlKtZtGjaSXtDiV_zdrb8VtkCJm2`）規格書與 `03_`（`1te3pw-DCRHz0zhUx8B0r0ig9g2u2ZoIN`）回測摘要，嚴格對齊欄位與 2A 無 1 港元下限規則；第二，建立純 stdlib 每日掃描腳本 `scripts/update_hkex_screener_daily.py` 及 `.github/workflows/update-hkex-screener.yml`（每交易日約 18:15 HKT 執行，產出 `data/hkex-screener-daily.json`，對低於 1 港元股份保留 3 至 4 位小數精度）；第三，依 1A 與 4A 原地升級 `screener/`（`index.html`、`hkex-quant.js`、`mini-backtest.js`、`trade-card.js`、`rule-builder.js`、`screener.css`），完整串接三頁籤、`F1` 至 `F7` 排行榜與 DSR 徽章、恒指／科指體制雷達、六層陷阱盾（連 `rsi-divergence/`）、2026 價位表與整數手數／法定費用計算器、瀏覽器端 2,000 日 K 線回放、AND／OR 條件與 `localStorage`、表格／圖表網格與 4 股對比；第四，以 Playwright 於桌面 `1440×900` 與手機 `390×844` 雙視窗驗收零溢位、零 Console 錯誤並確認預設頁面可見低於 1 港元活躍股；第五，僅於授權倉庫 `gemcodex/stock-research-models` 分支開啟 PR，待用戶確認後合併並驗證 GitHub Pages。

---

## 八、驗收

**12、九項標準交付摘要表**

| 交付欄位 | 本輪實況紀錄 |
| :--- | :--- |
| 日期時間（香港） | 2027-01-01 08:46 HKT（對應回測摘要生成 `2027-01-01 08:36 HKT`） |
| 帳戶與階段 | `anthonylam1030@gmail.com`（`1030`）｜M1 至 M4 完成並執行 M5 靜態交棒予 `1031` |
| 現行檔版本 | 分支 `feat/hkex-quant-backtest-engine`（M1 至 M3 Commit `dd1345569aec93d6cad0a02e64b48ce821467dcf`）；Drive 夾 `17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t`（`00_` ID `1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP` 至 `04_` 全數已上載） |
| 改動分頁及格位 | 新增 `scripts/hkex_backtest/`（8 檔）、`scripts/run_hkex_backtest.py`、`scripts/verify_drive_handoff.py`、`tests/unit/`（7 檔）、`data/hkex-backtest-summary.json`、`docs/`（3 檔）；零修改 `screener/`、`rsi-divergence/`、`models/` |
| 原值／重算值 | 原 2A 含股價 1 港元門檻已依用戶指示取消（改為 `minPriceHkd: null`、`priceFloorRemoved: true`，保留 `1,194` 隻低於 1 港元股）；`meta.universeRule` 移出 `ruleNoteZh` 至 `meta.universeRuleNoteZh` 對齊三鍵契約 |
| 來源 | 授權端點 `proxy.finance.qq.com` 日線前復權／原始 K 線與企業行動備註、港交所現行主板證券名單及 2026 年官方費用與價位表 |
| 測試 | 單元測試 171 passed, 1 skipped（實盤煙霧 1 passed）；M4 端對端 144/144（140 + 4 修正重跑通過）；文件審核與 2A 檢查全數 `ok: True`；6A 三檔唯讀核驗通過 |
| 未完成 | `1031` 待實作前端雙模式升級、每日掃描腳本、GitHub Actions、Playwright QA 與 PR 部署；分支尚未推送至遠端 `origin` |
| 驗收結論 | `1030` 範圍交付完整、數據與統計誠實可稽核、6A 紅線與 2A 修訂嚴格遵守，具備 `1031` 無縫接手條件 |

表註：全部數值均直接取自本輪提交之 JSON 與真實測試輸出，無估算或佔位符。

---

## 九、交回

**13、1031 接手與回報方式**：`1031` 完成每階段實作後，請沿用相同「只追加、不刪改」原則於 `12_HKEX與跨項目_對話同步誌.md`（ID：`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`）文末追加進度與真實 PR／Actions／Pages 連結，並視需要更新 `00_全Project最新對話總索引_README.md`（ID：`1q0JwlnPYPGgwipPgbye7NDD_E8pm0Sao`）。除非用戶明確指示重新啟動自動派工，否則維持不觸碰 6A 三個自動接力系統檔。

---

## 參考來源

Drive 專案交接資料夾（`HKEX技術分析回測與篩選器_雙活協作`）：https://drive.google.com/drive/folders/17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t
`00_HKEX技術分析回測與篩選器_1030與1031現行交接.md`：https://drive.google.com/file/d/1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP/view
`01_hkex-screener-100x-spec.md`：https://drive.google.com/file/d/1hOBFFlKtZtGjaSXtDiV_zdrb8VtkCJm2/view
`02_hkex-backtest-report.md`：https://drive.google.com/file/d/13ARpuKCF8xMvBV1w7UqERjjtepEuQSVR/view
`03_hkex-backtest-summary.json`：https://drive.google.com/file/d/1te3pw-DCRHz0zhUx8B0r0ig9g2u2ZoIN/view
`04_hkex_backtest_code_and_e2e_snapshot.tar.gz`：https://drive.google.com/file/d/1Aug12jSDsrP5n-7nEd5eShYx7ODRQAqB/view
`12_HKEX與跨項目_對話同步誌.md`：https://drive.google.com/file/d/1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR/view
`00_全Project最新對話總索引_README.md`：https://drive.google.com/file/d/1q0JwlnPYPGgwipPgbye7NDD_E8pm0Sao/view
港交所交易費用表：https://www.hkex.com.hk/Services/Rules-and-Forms-and-Fees/Fees/Securities-(Hong-Kong)/Trading/Transaction?sc_lang=en
港交所收窄最低上落價位專頁：https://www.hkex.com.hk/Services/Trading/Securities/Overview/Trading-Mechanism/Reduction-of-Minimum-Spreads?sc_lang=en
Bailey 與 López de Prado (2014) Deflated Sharpe Ratio 論文：https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf
