# HKEX 港股技術分析 8 年實證回測與「100 倍好用」雙模式篩選器｜1030 與 1031 現行靜態交接書（v4 已上線＋v5 待審閱 PR 版）

**核心結論**：本輪已完成兩大階段。第一階段，**v4 PR #8 已合併至 `main`（Merge Commit `bf7f371462cf06c66f37d7774babb90eec5cffbb`）並正式上線 GitHub Pages**（部署 Run `53201531517` 成功、6 大生產端點全數 HTTP 200、保留 `feat/hkex-quant-screener-v4` 分支、線上雙視窗 Playwright `LIVE_V4_PROD_SMOKE_OK`）。第二階段，已於新分支 **`feat/hkex-quant-screener-v5`** 完成 **嚴格因果訊號日 Wilder ATR14% 波動率平價倉位配置**（`equal_slot`／`inv_atr_400`／`inv_atr_300_def`／`risk_1pct_2atr`）、**3×3 桌面與 2 欄＋末項滿寬手機控制網格** 及 **Node.js 24 季度 8 年回測排程範本**（`docs/workflow-v5-quarterly-backtest.yml`），並提交待審閱 PR #10（絕不自動合併 `main`）。實證誠實顯示：**等槽位配置（`equal_slot`）於動能領先排隊（`rs_liq_blend`／`rs_desc`）維持最高總回報與 Sharpe**（故保留為預設基準），而 **反 ATR 防守配置（`inv_atr_300_def`）顯著壓低最大回撤**（`rs_liq_blend` MDD 由 `21.37%` 降至 `14.81%`、`rs_desc` MDD 由 `26.76%` 降至 `13.45%` 且 Top-5 利潤集中度由 `85.2%` 降至 `73.4%`）；在 **`liq_desc`（20 日均成交額優先）** 下，`inv_atr_400` 更於回報、回撤、Sharpe 及集中度全面超越等槽位（`+43.51%` vs `+35.28%`、MDD `14.32%` vs `18.61%`、Sharpe `+0.9497` vs `+0.7428`、Top-5 `84.5%` vs `126.4%`）。全程嚴守 **2A 修訂（`minPriceHkd: null`）** 與 **6A 紅線（三個自動接力系統檔零觸碰）**。

---

## 一、目標和範圍

**1、兩階段交付邊界**：第一階段將 v4 PR #8 合併至 `main`（保留 `feat/hkex-quant-screener-v4` 分支）並完成生產端點與雙視窗覆核；第二階段於 `feat/hkex-quant-screener-v5` 新增因果 `signal_atr14_bps`（OOS 交易帶欄 `"a"`、`schemaVersion: "1.3.0"`、`88,381/88,381` 精準回填）、四種 ATR14% 倉位配置模式、`portfolioSizingAudit` 20 組稽核表、`#ps-sizing` UI 與對照診斷列、以及 `docs/workflow-v5-quarterly-backtest.yml`，**零改動** `.github/workflows/`、`rsi-divergence/`、`models/`、`screener/screener.js`、`screener/indicators.js` 及 `data/hkex-screener-daily.json`。

**2、六項鎖定決策與現行狀態**

| 決策編號 | 現行落地狀態 |
| :--- | :--- |
| 1A 入口方案 | v4 已於生產網址運行；v5 於 PR #10 升級 Tab 2 組合模擬器為 9 控制項平衡網格（桌面 3×3／手機 2 欄＋末項滿寬），`screener.js`／`indicators.js` 零修改。 |
| 2A 修訂股票池 | 持續強制執行 **`minPriceHkd: null`、`priceFloorRemoved: true`**；含 308 隻已除牌股與低於 1 港元股，無股價下限過濾。 |
| 3A 週期與成本 | 維持 50／75／100 bps 固定基準、平方根衝擊（`sqrt_hkex`／`sqrt_stress`）與 2%／5% ADT 參與率上限，v5 倉位縮放位於參與率上限之前執行。 |
| 4A 互動功能 | Tab 2 新增 `#ps-sizing`（預設 `equal_slot`），於 `[data-ps="rank-diff"]` 非預設時即時附加「倉位配置對照 vs 等槽位」，於 `[data-ps="diag-bar"]` 顯示「執行中位數 ATR14」。 |
| 5A 交付切分 | v4（PR #8）已合併上線 `main`；v5 切獨立分支 `feat/hkex-quant-screener-v5` 提交待審閱 PR #10，絕不自動合併 `main`。 |
| 6A 靜態交接紅線 | **嚴禁改動、覆寫或留言於**自動接力狀態機 `1AMeR_Qz5BlTbMn-bqR7UJyOf5u6ADL-m`、執行看板 `1xJlTv2oD3nJCTh27sz5KfDY5ztkWkp9F` 及 Don 派工指令板 `1LtTtwR29pNe9lmtzG_Dj2IC_KyfsTvTx-XAmzHTb5ig`。 |

表註：全篇禁用貨幣符號字元，統一以「港元」或「HKD」標示；本機 `gdrive` CLI 通道綁定 `anthonylam1030@gmail.com`，並如實標記執行角色。

---

## 二、資料截點／更新時間

**3、數據與部署時間基準**：v4 PR #8 合併並由 GitHub Pages 部署 Run `53201531517` 上線後，線上 `data/hkex-screener-daily.json` 為 `2027-01-01 18:54 HKT` 排程快照；v5 組合稽核摘要與 OOS 交易帶（`schemaVersion="1.3.0"`、`88,381` 筆、`678` 交易日）刷新於 `2027-01-02 05:31 HKT`（回填自本機快取 `1,149` 隻 2,000 根復權 K 線，`exactHits=88,381/88,381`）。

---

## 三、唯一現行版本

**4、倉庫、分支與雲端資產索引（SSOT）**

| 項目類型 | 現行識別與狀態 |
| :--- | :--- |
| 線上生產 `main`（v4） | PR #8 合併 `bf7f371462cf06c66f37d7774babb90eec5cffbb`；Pages Run `53201531517` 成功；`feat/hkex-quant-screener-v4` 分支保留（`83539e97`） |
| v5 開發分支與 PR | 分支 `feat/hkex-quant-screener-v5`（切自 `bf7f371`）；PR #10 待審閱（`open`、`mergeable: clean`，主提交 `a8b1228610bf77a6de5d2babfac511f1719fcff6`，絕不自動合併 `main`） |
| v5 數據檔案體積 | `data/hkex-backtest-summary.json`（`378,688` bytes，含 `8` 筆 rank＋`20` 筆 scalability＋`20` 筆 sizing 稽核）；`data/hkex-portfolio-oos-trades.json`（`2,866,155` bytes = `2.73 MB < 4 MB`，`schemaVersion: "1.3.0"`） |
| Node 24 工作流暫存 | `docs/workflow-v2-node24.yml`（每日篩選器 `@v7`）及 `docs/workflow-v5-quarterly-backtest.yml`（季度 8 年回測 `@v7`，待 Don 於具 `workflow` scope 環境套用） |
| Drive 交接資料夾與檔案 | 資料夾 `17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t`；`00_`（`1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP`）；`12_` 同步誌（`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`，追加 `**21、**`） |

表註：`01_` 至 `05_` 歷史藍圖、報告與快照完整保留未刪改；未授權倉庫均未觸碰。

---

## 四、已完成（第一階段 v4 上線＋第二階段 v5 因果 ATR14% 波動率平價倉位配置）

**5、第一階段｜v4 PR #8 合併、Pages 部署與線上覆核**：PR #8 合併至 `main`（`bf7f371`）後，Pages Run `53201531517` 成功；6 大生產端點（`screener/`、`portfolio-sim.js`、`summary`、`tape`、`daily`、`delisted`）全數 HTTP 200 且符合 v4 schema（`minPriceHkd=None`、`priceFloorRemoved=True`、`schemaVersion="1.2.0"`、8 筆 rank＋20 筆 scalability）；線上雙視窗冒煙測試 **`LIVE_V4_PROD_SMOKE_OK`**（Tab 1 `2,473` 股；Tab 2 `24` 策略、`rs_liq_blend` 期末 `889,279 港元`／`+77.86%`／Sharpe `1.15`、`diag-bar` 顯示 `417M` 與 `06869`、`10,000,000` 港元配 `sqrt_hkex`＋2% 上限顯示 `流動性縮倉 19 筆`／`+70.13%`、畫布 `1216×340` nonZero `20,400`；Tab 3 `184` 股；手機 `390×844` 三頁籤各寬 `116px` 且 `sw=cw=bsw=390`、零錯誤）。已目視覆核 2 張線上截圖。

**6、第二階段｜因果 ATR14% 倉位配置誠實 A/B 實證（`500,000` 港元、10 槽、固定 50 bps、含 308 退市股）**

| 排隊 × 體制 × 倉位配置 | 實盤模擬結果與風險回報取捨 |
| :--- | :--- |
| `rs_liq_blend / native / equal_slot`（預設） | 期末 `889,279.47` 港元（`+77.86%`、CAGR `+23.33%`、Sharpe **`+1.1543`**、MDD `21.37%`、Top-5 `86.0%`／Top-1 `20.4%`、中位 ATR `4.42%`、`243` 筆） |
| `rs_liq_blend / native / inv_atr_400` | 期末 `713,680.35` 港元（`+42.74%`、CAGR `+13.83%`、Sharpe `+0.9177`、MDD `19.04%`、Top-5 `109.4%`、`243` 筆） |
| `rs_liq_blend / native / inv_atr_300_def` | 期末 `674,172.50` 港元（`+34.83%`、CAGR `+11.50%`、Sharpe `+0.9817`、MDD **`14.81%`**、Top-5 `95.9%`、`243` 筆） |
| `rs_liq_blend / native / risk_1pct_2atr` | 期末 `719,114.68` 港元（`+43.82%`、CAGR `+14.15%`、Sharpe `+0.8333`、MDD `20.83%`、Top-5 `124.9%`、`241` 筆） |
| `rs_desc / native / equal_slot` | 期末 `910,128.03` 港元（`+82.03%`、CAGR `+24.37%`、Sharpe `+0.8784`、MDD `26.76%`、Top-5 `85.2%`／Top-1 `24.2%`、中位 ATR `5.90%`、`266` 筆） |
| `rs_desc / native / inv_atr_400` | 期末 `709,765.63` 港元（`+41.95%`、CAGR `+13.61%`、Sharpe `+0.8574`、MDD `17.62%`、Top-5 `73.6%`、`266` 筆） |
| `rs_desc / native / inv_atr_300_def` | 期末 `657,280.06` 港元（`+31.46%`、CAGR `+10.47%`、Sharpe `+0.8557`、MDD **`13.45%`**、Top-5 **`73.4%`**、`266` 筆） |
| `rs_desc / native / risk_1pct_2atr` | 期末 `766,832.79` 港元（`+53.37%`、CAGR `+16.85%`、Sharpe **`+0.9158`**、MDD `20.85%`、Top-5 `73.5%`、`260` 筆） |
| `liq_desc / native / equal_slot` | 期末 `676,417.65` 港元（`+35.28%`、CAGR `+11.63%`、Sharpe `+0.7428`、MDD `18.61%`、Top-5 `126.4%`／Top-1 `41.0%`、中位 ATR `4.01%`、`245` 筆） |
| `liq_desc / native / inv_atr_400` | 期末 **`717,527.92`** 港元（**`+43.51%`**、CAGR `+14.06%`、Sharpe **`+0.9497`**、MDD **`14.32%`**、Top-5 **`84.5%`**、`243` 筆，全面優於等槽位） |
| `liq_desc / native / inv_atr_300_def` | 期末 `616,066.96` 港元（`+23.21%`、CAGR `+7.90%`、Sharpe `+0.7210`、MDD `13.40%`、Top-5 `116.3%`、`245` 筆） |
| `liq_desc / native / risk_1pct_2atr` | 期末 `720,162.21` 港元（`+44.03%`、CAGR `+14.21%`、Sharpe `+0.8804`、MDD `18.97%`、Top-5 `89.7%`、`239` 筆） |
| `rs_liq_blend / cash_100 / equal_slot` | 期末 `957,994.27` 港元（`+91.60%`、CAGR `+26.72%`、Sharpe `+1.3069`、MDD `21.37%`、Top-5 `75.4%`、`235` 筆） |
| `rs_liq_blend / cash_100 / inv_atr_300_def` | 期末 `705,823.36` 港元（`+41.16%`、CAGR `+13.38%`、Sharpe `+1.1333`、MDD `14.81%`、Top-5 `82.4%`、`235` 筆） |

表註：完整 20 組 `portfolioSizingAudit` 已寫入 `data/hkex-backtest-summary.json`；高動能贏家波動偏高，故 `inv_atr_300_def` 壓低回撤但犧牲動能上行，唯有在大型高流動池（`liq_desc`）或純動能小盤（`rs_desc`）下才能改善風險調整後回報或 Top-5 集中度，因此預設維持 `equal_slot` 並開放透明切換。

**7、季度 8 年回測 Node.js 24 排程範本**：已於 `docs/workflow-v5-quarterly-backtest.yml` 暫存季度排程（`cron: '0 2 2 1,4,7,10 *'`，即每季首個交易週 10:00 HKT，`actions/checkout@v7`＋`actions/setup-python@v7`），執行 `run_hkex_backtest.py --include-delisted-archive data/hkex-delisted-archive.json` 並內建 `survivorshipMitigated == True`、`schemaVersion == "1.3.0"` 與交易帶 `< 4 MB` 門禁。

---

## 五、已驗證

**8、全套自動化與視覺覆核紀錄**：JS 語法 `node --check` 通過 `7/7`；單元測試 `/opt/pipx/bin/pytest tests/unit -q` 通過 **`200 passed, 1 skipped in 7.83s`**（涵蓋 `signal_atr14_bps == 400` 因果驗證、`calcTargetAlloc` 於 `800 bps` 之 `0.375× / 0.50× / 0.625×` 數學精準對齊、全部 4 種 `sizingMode` 在合成與真實 88,381 筆交易帶 `< 1e-6` JS／Python 對齊、`10,000,000` 港元 `sqrt_hkex`＋2% 上限，以及 `workflow-v5-quarterly-backtest.yml` 範本檢查）；Playwright E2E（`/opt/pyenv/shims/python3`）回傳 **`E2E_SCREENER_PLAYWRIGHT_OK`**（驗證 `#ps-sizing` 預設 `equal_slot`、切換 `inv_atr_300_def`／`inv_atr_400`／`risk_1pct_2atr`、`倉位配置對照`、`執行中位數 ATR14：4.42%`、以及手機 5 視圖全數 `sw=cw=bsw=390` 與 `#ps-sizing` 滿寬 `>= 300px`、零錯誤）；已目視覆核 `tab2_desktop_portfolio.png`（平衡 3×3 網格）及 `tab2_mobile_portfolio.png`（第 9 項滿寬對齊無橫滑）；字面貨幣符號與禁用網域掃描 `HYGIENE_CHECK_OK`。

---

## 六、待核實／阻塞

**9、殘餘風險與工程限制**：第一，`equal_slot` 下 `rs_liq_blend` 仍具 Top-5 `86.0%` 利潤集中度，若改用 `inv_atr_300_def` 雖將回撤降至 `14.81%`，惟回報由 `+77.86%` 回落至 `+34.83%`，顯示無免費午餐；第二，本機 `GH_WRITE_TOKEN` 缺 `workflow` scope，故 `docs/workflow-v2-node24.yml` 與 `docs/workflow-v5-quarterly-backtest.yml` 兩份 Node.js 24 工作流仍待 Don 手動套用至 `.github/workflows/`；第三，172 個現役重用代碼歷史分段仍未納入退市回測。

---

## 七、下一步

**10、待 Don 決策與後續操作**：第一步，審閱並決定是否合併 v5 PR #10 至 `main`（合併後 GitHub Pages 將自動上線 3×3 控制網格與 `#ps-sizing` 波動率平價模擬器）；第二步，於具 `workflow` scope 環境執行 `cp docs/workflow-v2-node24.yml .github/workflows/update-hkex-screener.yml` 及 `cp docs/workflow-v5-quarterly-backtest.yml .github/workflows/quarterly-hkex-backtest.yml`；第三步，v6 可評估動態止損跟隨（ATR 移動止損／時間止損參數網格壓力測試）或跨策略相關性上限（產業／風格分散限制）。

---

## 八、驗收

**11、九項標準交付摘要表**

| 交付欄位 | 本輪實況紀錄 |
| :--- | :--- |
| 日期時間（香港） | 2027-01-02 10:42 HKT |
| 帳戶與階段 | `anthonylam1031@gmail.com`（1031 角色；`gdrive` CLI 通道為 `anthonylam1030@gmail.com`）｜Phase 1 v4 PR #8 合併上線驗證完畢；Phase 2 v5 開發實證完畢並開立 PR #10（不自動合併） |
| 現行檔版本 | 線上 `main`：PR #8 Merge `bf7f371462cf06c66f37d7774babb90eec5cffbb`；v5 分支 `feat/hkex-quant-screener-v5`（切自 `bf7f371`，PR #10 主提交 `a8b1228610bf77a6de5d2babfac511f1719fcff6`） |
| 改動分頁及格位 | v5 共 12 檔：`engine.py`、`portfolio.py`、`run_hkex_backtest.py`、`portfolio-sim.js`、`screener.css`、`hkex-backtest-summary.json`、`hkex-portfolio-oos-trades.json`、`tests/` 3 檔、`docs/workflow-v5-quarterly-backtest.yml` 與本檔；零改動 `.github/workflows/`、`rsi-divergence/`、`models/`、`screener.js`、`indicators.js`、`hkex-screener-daily.json` |
| 原值／重算值 | `rs_liq_blend/native`：`equal_slot` `+77.86%`／MDD `21.37%`／Sharpe `1.1543` vs `inv_atr_300_def` `+34.83%`／MDD `14.81%`／Sharpe `0.9817`；`liq_desc/native`：`equal_slot` `+35.28%`／MDD `18.61%` vs `inv_atr_400` **`+43.51%`**／MDD **`14.32%`** |
| 來源 | 授權 `proxy.finance.qq.com` 本機快取 `1,149` 隻 2,000 根復權 K 線（`88,381/88,381` 精準回填）及披露易官方退市名錄 |
| 測試 | v4 線上 6 端點 HTTP 200＋`LIVE_V4_PROD_SMOKE_OK`；v5 `node --check` 7/7、`pytest` `200 passed, 1 skipped`、Playwright `E2E_SCREENER_PLAYWRIGHT_OK`＋2 張實圖覆核、`HYGIENE_CHECK_OK` |
| 未完成 | v5 PR #10 待 Don 審閱合併；套用兩份 `@v7` 工作流範本（需 `workflow` scope） |
| 驗收結論 | **v4 已穩定上線生產環境**；**v5 因果 ATR14% 倉位配置、誠實回報／回撤對照、3×3／手機網格與季度工作流範本全部就緒**，提請 PR #10 審閱 |

表註：所有數值均來自本輪工具實測與原子寫入 JSON 檔案，無虛構或佔位符。

---

## 九、交回

**12、後續接手指引**：請勿自動合併 v5 PR #10 至 `main`；任何帳戶後續接手時請先讀本檔 `00_`（`1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP`）、`12_HKEX與跨項目_對話同步誌.md`（`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`）第 `**21、**` 條及 v5 PR #10 審閱意見，並嚴守 6A 三檔零觸碰。

---

## 參考來源

線上生產篩選器（v4 已上線）：https://gemcodex.github.io/stock-research-models/screener/
GitHub Pull Request #10（v5 待審閱）：https://github.com/gemcodex/stock-research-models/pull/10
GitHub Pull Request #8（v4 已合併）：https://github.com/gemcodex/stock-research-models/pull/8
GitHub Pages 部署 Run `53201531517`：https://github.com/gemcodex/stock-research-models/actions/runs/53201531517
GitHub Pull Request #7（v3 已合併）：https://github.com/gemcodex/stock-research-models/pull/7
GitHub Pages 部署 Run `53158920040`：https://github.com/gemcodex/stock-research-models/actions/runs/53158920040
GitHub Pull Request #6（v2 已合併）：https://github.com/gemcodex/stock-research-models/pull/6
GitHub Pull Request #4（v1 已合併）：https://github.com/gemcodex/stock-research-models/pull/4
Drive 專案交接資料夾：https://drive.google.com/drive/folders/17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t
現行交接書 `00_`：https://drive.google.com/file/d/1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP/view
對話同步誌 `12_`：https://drive.google.com/file/d/1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR/view
