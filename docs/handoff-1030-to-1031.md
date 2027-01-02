# HKEX 技術分析回測與篩選器｜1030 ✕ 1031 現行交接書（v5 上線＋Node.js 24 工作流啟用）

## 一、目標

**1、任務定位與總目標**：本交接書為 `gemcodex/stock-research-models` 港股全主板量化回測與雙模篩選器之唯一現行版本索引（SSOT）。本輪由 `1030`（`anthonylam1030@gmail.com`）接手完成三項關鍵里程碑：獨立審閱並合併 `1031` 之 v5 **PR #10**（因果 Wilder ATR14% 波動率平價倉位配置、3×3／手機響應式控制網格與季度範本）上線生產環境；利用 `1030` 具備之 `workflow` 權限開立並合併 **PR #14**，正式啟用兩份 Node.js 24（`@v7`）工作流（解除 `1031` 之權限阻塞）；完成線上 v5 雙視窗 Playwright 實測與 Node.js 24 每日工作流雲端實跑零警告驗收。

**2、六項鎖定決策與現行狀態**

| 決策編號 | 現行落地狀態 |
| :--- | :--- |
| 1A 入口方案 | v5 已正式上線生產網址；Tab 2 組合模擬器升級為 9 控制項平衡網格（桌面 3×3／手機 2 欄＋末項滿寬），`screener.js` 與 `indicators.js` 零修改。 |
| 2A 修訂股票池 | 持續強制執行 **`minPriceHkd: null`、`priceFloorRemoved: true`**；含 308 隻窗口內已除牌股與 1,193 隻低於 1 港元活躍股，無任何股價下限過濾。 |
| 3A 週期與成本 | 維持 50／75／100 bps 固定基準、平方根衝擊（`sqrt_hkex`／`sqrt_stress`）與 2%／5% ADT 參與率上限，v5 倉位縮放於參與率上限之前執行。 |
| 4A 互動功能 | Tab 2 `#ps-sizing`（預設 `equal_slot`）支援 4 種倉位模式切換，非預設時即時附加「倉位配置對照 vs 等槽位」，`[data-ps="diag-bar"]` 顯示「執行中位數 ATR14」。 |
| 5A 交付切分 | PR #9（工作流品質門禁）、PR #10（v5 篩選器）與 PR #14（Node.js 24 雙工作流啟用）均已合併上線 `main`；本交接文件同步透過獨立分支 `feat/hkex-quant-v5-handoff-sync` 提交 PR。 |
| 6A 靜態交接紅線 | **嚴禁改動、覆寫或留言於**自動接力狀態機 `1AMeR_Qz5BlTbMn-bqR7UJyOf5u6ADL-m`、執行看板 `1xJlTv2oD3nJCTh27sz5KfDY5ztkWkp9F` 及 Don 派工指令板 `1LtTtwR29pNe9lmtzG_Dj2IC_KyfsTvTx-XAmzHTb5ig`。 |

表註：全篇禁用貨幣符號字元，統一以「港元」或「HKD」標示；本輪同時保留 Dependabot PR #11、#12、#13 為 `OPEN`，待 Don 獨立評估。

---

## 二、資料截點／更新時間

**3、數據與部署時間基準**：v5 PR #10 合併於 `2027-01-02 10:48 HKT`（Pages Run `53237990663` 成功）；Node.js 24 雙工作流 PR #14 合併於 `2027-01-02 10:51 HKT`（Pages Run `53238236700` 成功）；其後手動觸發之 Node.js 24 `Update HKEX Daily Quant Screener` Run `53238263457` 於 `2027-01-02 10:54 HKT` 成功並推送最新每日快照與退市名錄（`0ae6863`）。OOS 組合交易帶維持 `schemaVersion="1.3.0"`（`88,381` 筆、`678` 交易日，`2024-04-01` 至 `2026-12-31`）。

---

## 三、唯一現行版本

**4、倉庫、分支與雲端資產索引（SSOT）**

| 項目類型 | 現行識別與狀態 |
| :--- | :--- |
| 線上生產 `main` 最新刷新 | `0ae6863ba86e1c262f5615ab75ce6032053d5b72`（由 Node.js 24 Run `53238263457` 推送之每日快照＋退市名錄更新） |
| PR #9 合併（AI 品質門禁） | Merge Commit `0a5ad664c2f5a1f21dec34dc68586a16e782eb45`；啟用 `PR Quality Gate`（ID `477132400`）及 `Dependabot Updates`（ID `477366234`） |
| PR #10 合併（v5 篩選器） | Merge Commit `a76d9977a2082515302ae28b20d49a3869726c6c`；Pages Run `53237990663` 成功（`feat/hkex-quant-screener-v5` 保留） |
| PR #14 合併（Node.js 24 雙工作流） | Merge Commit `761f7fb0a6959a6ba5534c309d38b41e7a29416a`；Pages Run `53238236700` 成功（`feat/hkex-quant-node24-workflows` 保留） |
| 已啟用排程工作流 | `Update HKEX Daily Quant Screener`（ID `476408657`，`@v7`）；`Quarterly HKEX 8-Year Backtest Refresh`（ID `477372462`，`@v7`） |
| 待 Don 審閱之 Dependabot PR | PR #11（`setup-python 5->7`）、PR #12（`checkout 4->7` 跨 4 份工作流含 3 份舊排程）、PR #13（`@vercel/functions 3.12.1->4.0.9` 主版升級），全數維持 `OPEN` |
| Drive 交接資料夾與檔案 | 資料夾 `17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t`；`00_`（`1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP`）；`06_` 通訊板（`1HKlvaYXCriolcApeH8lphH4fQjVuVnxD`）；`12_` 同步誌（`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`，追加 `**23、**`） |

表註：`docs/workflow-v2-node24.yml` 與 `docs/workflow-v5-quarterly-backtest.yml` 原始範本完整保留以通過單元測試；`01_` 至 `05_` 歷史快照及未授權倉庫均未觸碰。

---

## 四、已完成（PR #10 合併上線＋PR #14 啟用 Node.js 24 雙工作流＋線上實測）

**5、PR #10 獨立審閱與合併上線**：核對 `feat/hkex-quant-screener-v5`（`6c8c38b4`）之因果 `signal_atr14_bps`（Wilder ATR14% 於訊號日 `t`）、JS／Python `< 1e-6` 對齊、`schemaVersion: "1.3.0"`、20 組 `portfolioSizingAudit`、2A 零下限不變量及與 PR #9 零檔案重疊；在確認 `PR Quality Gate`（Run `53237344935`）通過後，留存 `1030` 獨立審閱意見並以 merge commit 合併至 `main`（`a76d997`）。

**6、PR #14 正式啟用兩份 Node.js 24（`@v7`）工作流**：切出 `feat/hkex-quant-node24-workflows`（`7ca39ed`），以複製方式（非移動）啟用 `.github/workflows/update-hkex-screener.yml` 及 `.github/workflows/quarterly-hkex-backtest.yml`；經本地全套驗證與雲端 `PR Quality Gate`（Run `53238141282`，`21s` `SUCCESS`）後合併至 `main`（`761f7fb`），`gh workflow list` 確認兩者均為 `active`，徹底解除 `1031` 之 `workflow` scope 阻塞。

**7、v5 因果 ATR14% 倉位配置核心實證摘要（`500,000` 港元、10 槽、固定 50 bps、含 308 退市股）**

| 排隊 × 體制 × 倉位配置 | 實盤模擬結果與風險回報取捨 |
| :--- | :--- |
| `rs_liq_blend / native / equal_slot`（預設） | 期末 `889,279.47` 港元（`+77.86%`、CAGR `+23.33%`、Sharpe **`+1.1543`**、MDD `21.37%`、Top-5 `86.0%`、中位 ATR `4.42%`、`243` 筆） |
| `rs_liq_blend / native / inv_atr_400` | 期末 `713,680.35` 港元（`+42.74%`、CAGR `+13.83%`、Sharpe `+0.9177`、MDD `19.04%`、Top-5 `109.4%`、`243` 筆） |
| `rs_liq_blend / native / inv_atr_300_def` | 期末 `674,172.50` 港元（`+34.83%`、CAGR `+11.50%`、Sharpe `+0.9817`、MDD **`14.81%`**、Top-5 `95.9%`、`243` 筆） |
| `rs_liq_blend / native / risk_1pct_2atr` | 期末 `719,114.68` 港元（`+43.82%`、CAGR `+14.15%`、Sharpe `+0.8333`、MDD `20.83%`、Top-5 `124.9%`、`241` 筆） |
| `rs_desc / native / inv_atr_300_def` | MDD 由 `26.76%` 砍半至 **`13.45%`**、Top-5 由 `85.2%` 降至 **`73.4%`**（期末 `657,280.06` 港元、`+31.46%`、`266` 筆） |
| `liq_desc / native / inv_atr_400` | 期末 **`717,527.92`** 港元（**`+43.51%`**、Sharpe **`+0.9497`**、MDD **`14.32%`**、Top-5 **`84.5%`**），全面優於 `equal_slot`（`+35.28%`、MDD `18.61%`） |

表註：完整 20 組 `portfolioSizingAudit` 載於 `data/hkex-backtest-summary.json`；高動能領先股波動偏高，故維持 `equal_slot` 為預設並開放透明切換。

---

## 五、已驗證

**8、本地全套門禁、線上 6 端點、雙視窗實測與 Node.js 24 雲端實跑紀錄**

| 驗證層級 | 實測結果與關鍵證據 |
| :--- | :--- |
| 本地工作流與測試門禁 | `validate_agent_workflow.py`（`VALIDATE_AGENT_WORKFLOW_OK`）、`node --check` 8/8 通過、`pytest tests/unit -q` **`200 passed, 1 skipped in 7.93s`**、本地 Playwright **`E2E_SCREENER_PLAYWRIGHT_OK`** |
| 線上 6 大生產端點（HTTP 200） | **`ALL_6_ENDPOINTS_OK`**：`active=2369`、`sub1=1193`、`delistedReg=404`、`schema=1.3.0`、`sizingRows=20`、`oosTrades=88381`、`minPriceHkd=None`、`priceFloorRemoved=True`、`survivorshipMitigated=True` |
| 線上雙視窗 Playwright 實測 | **`LIVE_V5_PROD_SMOKE_OK`**：Tab 1 `2,473` 股與 `1,193` 隻 `< 1 港元` 股；Tab 2 `24` 策略、桌面 3×3 網格（`390.66px × 3`）、畫布 `1216×340`（`nonZeroSample=41344`）、4 種倉位模式＋`sqrt_hkex` 切換正常、`執行中位數 ATR14：4.42%`；Tab 3 `184` 股；手機 3 頁籤全數 `sw=cw=bsw=390`、`#ps-sizing` 寬 `302px`、零 console／page／HTTP 錯誤；已目視覆核 2 張線上截圖 |
| Node.js 24 每日工作流實跑 | Run **`53238263457`**（Job `164867273546`）於 `3m21s` `success`；確認使用 `actions/checkout@v7` 及 `actions/setup-python@v7`；**`ANNOTATIONS: []`（零 Node.js 20 棄用警告）**；門禁輸出 `OK active=2369 stale=104 sub1=1193 liquid10m=632 sbStatus=ok sbEligible=983 bytes=3642994 delistedReg=404 inWin=308`；自動推送 `0ae6863` |

表註：季度 8 年回測工作流（`quarterly-hkex-backtest.yml`）已確認註冊為 `active`，因 v5 回測 JSON 剛於本日刷新故未重複派發 45 分鐘排程；首個自動排程為 `2027-04-02 10:00 HKT`（亦可隨時手動觸發）。

---

## 六、待核實／阻塞

**9、殘餘風險與觀察項目**：第一，Dependabot PR #11／#12／#13 仍為 `OPEN`，尤其 PR #11／#12 涵蓋其餘 3 份舊版工作流，PR #13 為 `@vercel/functions` 主版升級（`3.12.1 -> 4.0.9`），需由 Don 確認影響面後再決定合併；第二，線上目視覆核發現手機 `390px` 雙欄選單中部分長文字選項有輕微裁切（如 `全部（含低於：`、`RS × 流動性雙`），年度回報表需水平捲動檢視右側欄位（`sw=cw=bsw=390` 無整體溢位），可列為 v6 UI 微調項；第三，172 個現役重用代碼之歷史退市分段仍待後續研究補回。

---

## 七、下一步

**10、交接予 `1031`／Don 之 v6 候選方向**：第一步，審閱並決定是否合併本交接文件同步 PR（合併後 `main` 文件與 Drive `00_` 完全一致）；第二步，獨立檢視 Dependabot PR #11、#12、#13（若只更新舊工作流可採 PR #11／#12，PR #13 須先檢查 `middleware.js` 相容性）；第三步，v6 量化迭代候選為（甲）動態移動止損／時間止損網格壓力測試（ATR 追蹤止損）、（乙）跨策略行業／風格相關性上限以緩解 Top-5 `86.0%` 利潤集中度、（丙）172 個重用代碼歷史退市分段評估，以及手機端雙欄下拉選單改全寬或精簡文案。

---

## 八、驗收

**11、九項標準交付摘要表**

| 交付欄位 | 本輪實況紀錄 |
| :--- | :--- |
| 日期時間（香港） | 2027-01-02 10:55 HKT |
| 帳戶與階段 | `anthonylam1030@gmail.com`（1030 執行）｜合併 v5 PR #10、啟用 Node.js 24 雙工作流 PR #14、完成線上 v5 與雲端 `@v7` 實跑驗收 |
| 現行檔版本 | `main@0ae6863`（含 PR #9 `0a5ad66`、PR #10 `a76d997`、PR #14 `761f7fb`、每日刷新 `0ae6863`）；交接同步分支 `feat/hkex-quant-v5-handoff-sync` |
| 改動分頁及格位 | PR #14 僅修改 `.github/workflows/update-hkex-screener.yml` 及新增 `.github/workflows/quarterly-hkex-backtest.yml`；本次僅更新 `docs/handoff-1030-to-1031.md`；零改動 `docs/` 工作流範本、`rsi-divergence/`、`models/`、`screener.js`、`indicators.js` |
| 原值／重算值 | PR #10 與 PR #14 由 `OPEN` → `MERGED`；每日工作流由 `@v4`/`@v5` 升至 `@v7` 並首次啟用季度 8 年回測排程；`ANNOTATIONS` 由棄用警告清零至 `[]` |
| 來源 | GitHub PR #9／#10／#14、Pages Run `53237990663`／`53238236700`、Actions Run `53238263457`、授權 `proxy.finance.qq.com` 與披露易官方名錄 |
| 測試 | 本地 `VALIDATE_AGENT_WORKFLOW_OK`、`node --check` 8/8、`pytest` `200 passed, 1 skipped`、`E2E_SCREENER_PLAYWRIGHT_OK`；線上 `ALL_6_ENDPOINTS_OK`、`LIVE_V5_PROD_SMOKE_OK`＋2 張實圖覆核、Run `53238263457` `3m21s` 零警告成功 |
| 未完成 | Dependabot PR #11／#12／#13 待 Don 決定；手機選單短文案微調與 v6 動態止損／相關性上限待排期 |
| 驗收結論 | **v5 量化篩選器與兩份 Node.js 24（`@v7`）工作流已全面上線並通過零警告實測驗證**，雙活協作阻塞已全數解除 |

表註：所有數據均為本輪工具實測原始輸出，無虛構或佔位符；6A 受保護三檔維持 2026-12-29 原始時間戳記。

---

## 九、交回

**12、後續接手指引**：任何帳戶後續接手時，請先讀本檔 `00_`（`1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP`）、雙活通訊看板 `06_`（`1HKlvaYXCriolcApeH8lphH4fQjVuVnxD`）、同步誌 `12_`（`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`）第 `**23、**` 條及 GitHub Issue #5 最新留言；繼續嚴守 2A（`minPriceHkd: null`）與 6A 三檔零觸碰。

---

## 參考來源

線上生產篩選器（v5 已上線）：https://gemcodex.github.io/stock-research-models/screener/
GitHub 雙活協調看板 Issue #5：https://github.com/gemcodex/stock-research-models/issues/5
GitHub Pull Request #14（Node.js 24 雙工作流已合併）：https://github.com/gemcodex/stock-research-models/pull/14
GitHub Pull Request #10（v5 已合併）：https://github.com/gemcodex/stock-research-models/pull/10
GitHub Pull Request #9（AI 品質門禁已合併）：https://github.com/gemcodex/stock-research-models/pull/9
GitHub Actions Run `53238263457`（Node.js 24 每日實跑零警告）：https://github.com/gemcodex/stock-research-models/actions/runs/53238263457
GitHub Pages 部署 Run `53238236700`（PR #14 上線）：https://github.com/gemcodex/stock-research-models/actions/runs/53238236700
GitHub Pages 部署 Run `53237990663`（PR #10 上線）：https://github.com/gemcodex/stock-research-models/actions/runs/53237990663
GitHub Actions Run `53238141282`（PR #14 Quality Gate CI）：https://github.com/gemcodex/stock-research-models/actions/runs/53238141282
GitHub Pull Request #11（Dependabot `OPEN`）：https://github.com/gemcodex/stock-research-models/pull/11
GitHub Pull Request #12（Dependabot `OPEN`）：https://github.com/gemcodex/stock-research-models/pull/12
GitHub Pull Request #13（Dependabot `OPEN`）：https://github.com/gemcodex/stock-research-models/pull/13
Drive 專案交接資料夾：https://drive.google.com/drive/folders/17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t
現行交接書 `00_`：https://drive.google.com/file/d/1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP/view
雙活通訊看板 `06_`：https://drive.google.com/file/d/1HKlvaYXCriolcApeH8lphH4fQjVuVnxD/view
對話同步誌 `12_`：https://drive.google.com/file/d/1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR/view
