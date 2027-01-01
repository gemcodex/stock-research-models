# HKEX 港股技術分析 8 年實證回測與「100 倍好用」雙模式篩選器｜1030 與 1031 現行靜態交接書（v2 待合併 PR 版）

**核心結論**：在 v1 已合併上線（PR #4、`main@df230e9`、Merge Commit `c2d4b715a31de86025fd3c2e32d42aa7dc0957f9`）的基礎上，本輪由 `anthonylam1031@gmail.com`（1031 接手 v2 角色）完成 **v2 全部四項優先清單並建立獨立分支 `feat/hkex-quant-screener-v2`（待 Don 審閱後合併，絕不自動合併 `main`）**。實作涵蓋：v1 線上桌面與手機 UX 獨立覆核與 3 項缺陷修復、`[1.00, 10.00]` 港元合法半仙價 `.xx5` 全鏈路 3 位小數對齊、Tab 2 多倉位組合層資金曲線模擬器（87,545 筆 OOS 交易與 JS／Python 雙端精準對齊）、真實每日南向港股通資金流雷達與個股持股／淨流入欄位、港交所官方已除牌股歸檔（404 隻主板股，解決舊代碼重用與 GEM 混入）以及 Node.js 24 GitHub Actions 升級版暫存檔 `docs/workflow-v2-node24.yml`（因 `GH_WRITE_TOKEN` 缺 `workflow` scope，附一鍵套用指令）。全程嚴守 **2A 修訂（`minPriceHkd: null`）** 與 **6A 靜態交接紅線（零觸碰三個自動接力系統檔）**。

---

## 一、目標和範圍

**1、v2 交付邊界與未改動區域**：本次僅改動授權公開倉庫 `gemcodex/stock-research-models` 之分支 `feat/hkex-quant-screener-v2`，`rsi-divergence/`、`models/`、`screener/screener.js`、`screener/indicators.js` 及其他 workflows 均維持 **零 diff**。所有數據僅來自授權端點 `proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get` 及港交所／披露易一級官方來源，後端 `scripts/` 維持純 Python 3.12 stdlib。

**2、六項鎖定決策與 v2 延續狀態**

| 決策編號 | 現行落地狀態 |
| :--- | :--- |
| 1A 入口方案 | v1 已上線；v2 原地增強 `screener/`（新增 `portfolio-sim.js` 並強化南向、退市歸檔與手機 3 頁籤可見度），保留既有 `screener.js`／`indicators.js` 零修改。 |
| 2A 修訂股票池 | 持續強制執行：僅設滯後 20 日均成交額 1,000 萬港元流動性門檻，**`minPriceHkd: null`、`priceFloorRemoved: true`**；日常覆蓋 `2,473` 隻主板股（含 `1,193` 隻低於 1 港元活躍股），不預設隱藏。 |
| 3A 週期與成本 | 維持雙軌週期、恒指熊市現金防守（`RG`）及 50／75／100 bps 雙邊成本壓力測試；組合模擬器亦同步支援 50／75／100 bps 及 `all`／`gte_1_hkd` 等 2A 分層對照。 |
| 4A 互動功能 | v2 新增南向資金流雷達與篩選器、半仙價 `.xx5` 統一顯示、Tab 2 組合層資金曲線模擬器（8 項 KPI 4×2 卡片、HSI／02800 對照、年度拆解）及已除牌／長期停牌歸檔面板。 |
| 5A 交付切分 | v1（PR #4）已封存於 `main`；v2 改動集中於 `feat/hkex-quant-screener-v2` 並提交獨立 PR #6 供審閱。 |
| 6A 靜態交接紅線 | **嚴禁改動、覆寫或留言於**自動接力狀態機 `1AMeR_Qz5BlTbMn-bqR7UJyOf5u6ADL-m`、執行看板 `1xJlTv2oD3nJCTh27sz5KfDY5ztkWkp9F` 及 Don 派工指令板 `1LtTtwR29pNe9lmtzG_Dj2IC_KyfsTvTx-XAmzHTb5ig`。 |

表註：本文件全篇禁用貨幣符號字元，統一以「港元」或「HKD」標示；`gdrive` CLI 本機通道綁定為 `anthonylam1030@gmail.com`，本次任務屬 `1031` 接手 v2 角色並如實標註。

---

## 二、資料截點／更新時間

**3、數據與實測時間基準**：港交所現行主板名單檔期為 `04/01/2027`（最新收市截點 `2026-12-31`）；每日掃描 `data/hkex-screener-daily.json`（`schemaVersion: "1.1.0"`）生成於 `2027-01-01 15:06 HKT`；已除牌歸檔 `data/hkex-delisted-archive.json` 更新於 `2027-01-01 15:08 HKT`；回測摘要 `data/hkex-backtest-summary.json` 重算於 `2027-01-01 15:13 HKT`（IS `2019-11-01` 至 `2023-12-31`、Purge 60 日、OOS `2024-04-01` 至 `2026-12-31`，共 678 交易日）；南向資金市場 `T+0` 與個股 CCASS `T+2` 截點均為 `2026-12-31`（指紋防重複機制自動將 CCASS 前 1 日基準回溯至 `2026-12-29`，前 5 日基準為 `2026-12-21`）。

---

## 三、唯一現行版本

**4、倉庫、分支與雲端資產索引（SSOT）**

| 項目類型 | 現行識別與狀態 |
| :--- | :--- |
| 授權 Git 倉庫與 v2 分支 | `/home/antigravity/gemcodex/stock-research-models`（分支 `feat/hkex-quant-screener-v2`，切自 `origin/main@df230e9`） |
| 關鍵版本與 PR | v1 已合併 PR #4（Merge `c2d4b715a31de86025fd3c2e32d42aa7dc0957f9`、首輪每日 CI `df230e9`）；v2 PR #6 待審閱（主提交 `946d5bf37907853451d424266d511ecfad98022e`） |
| v2 新增／升級數據檔 | `data/hkex-screener-daily.json`（`3,643,022` bytes）、`data/hkex-delisted-archive.json`（`111,830` bytes）、`data/hkex-portfolio-oos-trades.json`（`1,834,805` bytes）、`data/hkex-backtest-summary.json`（`298,550` bytes，核心指標與 v1 零差異） |
| 線上 v1 生產網址 | `gemcodex.github.io/stock-research-models/screener/`（仍服務 v1，待 Don 核准合併 PR #6 後自動部署 v2） |
| Drive 交接資料夾 | `04_程式網站與驗收工具/HKEX技術分析回測與篩選器_雙活協作`（ID：`17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t`） |
| 交接書與同步誌 | `00_`（`1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP`，與 `docs/handoff-1030-to-1031.md` 同步）；`12_` 同步誌（`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`，本輪追加 `**16、**`） |
| 保留歷史快照（未刪改） | `01_` 藍圖（`1hOBFFlKtZtGjaSXtDiV_zdrb8VtkCJm2`）、`02_` 報告（`13ARpuKCF8xMvBV1w7UqERjjtepEuQSVR`）、`03_` 摘要（`1te3pw-DCRHz0zhUx8B0r0ig9g2u2ZoIN`）、`04_` 基線快照（`1Aug12jSDsrP5n-7nEd5eShYx7ODRQAqB`）、`05_` v1 快照（`1Dhgu6xvGCexyE8xpLu3fbL4BKG-wtg9s`） |

表註：未授權倉庫（包括 `gemcodex/aurum-hk` 及 `gemcodex/gemcodex`）全數未觸碰。

---

## 四、已完成（v2 核心實作與實證發現）

**5、優先序 1｜v1 線上獨立覆核與介面修復**：於桌面 `1440×900` 與手機 `390×844` 獨立覆核線上 v1 並檢出 3 項瑕疵：半仙價 `.xx5` 顯示與成本不符、手機版 `.wb-tablist` 裁切 Tab 2 徽章與隱藏 Tab 3 且頂欄佔 4 列、桌面抽屜手數框折行。v2 已透過 `screener/screener.css` 全數修復（手機 3 欄網格頁籤全覽＋精簡頂欄、抽屜 `minmax(140px, 1fr)` 單行顯示 `3 手（3,000 股）`、組合模擬器 8 張 KPI 卡片採均衡 4×2 網格）。

**6、優先序 2｜合法半仙價 `.xx5` 全鏈路 3 位小數對齊**：於 `scripts/update_hkex_screener_daily.py`（`_round_price()`：低於 1.0 港元 4 位、1.0 至 10.0 港元 3 位、高於 10.0 港元 2 位）、`screener/trade-card.js`（`formatHkdPrice()`）、`screener/mini-backtest.js`（`fmtPrice()`）及 `screener/hkex-quant.js`（列表、抽屜、CSV）統一精度。實盤驗證：`01228` 北海康成－Ｂ `rawClose=2.065`／`suggestedEntry=2.065`／`atrStop=1.745`／`lotEntryCostHkd=2065.0`；`03328` 交通銀行 `rawClose=9.015`／`lotEntryCostHkd=9015.0`；`00003` 香港中華煤氣 `rawClose=7.405`／`lotEntryCostHkd=7405.0`，顯示與入場金額分毫不差。

**7、優先序 3A｜真實每日南向港股通數據與雷達（`southbound.py`）**：直連港交所官方 `DailyStat` JS 及披露易 CCASS `mutualmarket.aspx?t=hk`（無任何非官方爬蟲或登入繞過），並設指紋防重複回溯守衛。截至 `2026-12-31` 實盤：`eligibleCount=1028`（主板交集 `983` 隻）、滬港通淨流入 `+5,885.63` 百萬港元、深港通 `+5,908.02` 百萬港元、總淨流入 `+11,793.65` 百萬港元（總成交 `51,778.05` 百萬、買入 `31,785.85` 百萬、賣出 `19,992.20` 百萬）、5 日累計 `+11,466.03` 百萬、20 日累計 `+32,071.30` 百萬（20 日歷史序列）；五大淨買入含 `01398`（`+1,662.8M`）、`01288`（`+1,553.76M`）、`02800`（`+1,243.72M`）、`00939`（`+1,035.42M`）、`02899`（`+915.32M`）；三大淨賣出為 `00100`（`-48.74M`）、`02723`（`-3.3M`）、`03690`（`-0.24M`）。個股抽檢：`00700` 持股 `12.3%`／1D `+283.98M`／5D `-1,183.63M`／活躍成交淨額 `+52.2M`；`00883` 持股 `22.25%`／1D `+269.85M`／5D `-833.89M`／活躍 `+145.31M`；`03328` 持股 `8.58%`／1D `+331.72M`／5D `+1,338.93M`。Tab 1 規則建立器亦新增 4 項南向欄位（預設空白維持 2A）。

**8、優先序 3B｜Tab 2 多倉位組合層資金曲線模擬器（`portfolio.py`＋`portfolio-sim.js`）**：由 8 年回測引擎輸出緊湊列式交易帶 `data/hkex-portfolio-oos-trades.json`（`1.75 MB`，`87,545` 筆 OOS 交易、678 交易日），採零槓桿、槽位上限、同日平倉即時入帳、無日內插值（`realized_on_exit_book_nav`）及與 Python 端 `< 1e-6` 精度對齊。**關鍵實證發現（執行摩擦與槽位分配警告）**：儘管前四強策略（`F7b_RS_NEW_HIGH`、`F1b_MINERVINI_S2_RG`、`F7a_XS_RS_MOM`、`F6b_MTF_WK_RSI50_SQZ`）於無約束單筆口徑下 E50 均為 `+1.13%` 至 `+1.88%`，惟於 **500,000 港元、10 槽上限、50 bps、按代碼順序 FIFO 配額**之真實組合約束下表現顯著轉負（大量訊號因滿槽被跳過）。

| 模擬設定（前四強／50 bps） | 關鍵實測結果 |
| :--- | :--- |
| `native / all`（含低於 1 港元預設） | 期末 `283,290.37` 港元（總回報 `-43.34%`、CAGR `-18.69%`、Sharpe `-0.6401`、MDD `52.66%`／551 日、槽位使用率 `81.58%`、勝率 `32.68%`、執行 `306` 筆／滿槽跳過 `7,446` 筆／同代碼跳過 `255` 筆）。 |
| `cash_100 / all`（熊市空倉防守） | 期末 `336,848.74` 港元（總回報 `-32.63%`、CAGR `-13.40%`、Sharpe `-0.4199`、MDD `41.14%`、執行 `290` 筆／熊市跳過 `137` 筆；MDD 大幅收窄 `11.52 pp`）。 |
| `half_slots / all`（熊市減半槽位） | 期末 `306,317.40` 港元（總回報 `-38.74%`、CAGR `-16.34%`、Sharpe `-0.5465`、MDD `46.17%`、執行 `295` 筆）。 |
| `native / gte_1_hkd`（排除低於 1 港元對照） | 期末 `305,170.71` 港元（總回報 `-38.97%`、CAGR `-16.46%`、Sharpe `-0.4913`、MDD `52.64%`、執行 `313` 筆／滿槽跳過 `7,186` 筆；較 `all` 改善 `+4.38 pp`）。 |
| `cash_100 / gte_1_hkd`（雙重防守對照） | 期末 `364,274.86` 港元（總回報 `-27.15%`、CAGR `-10.89%`、Sharpe `-0.2705`、MDD `40.81%`、執行 `297` 筆／熊市跳過 `133` 筆）。 |

表註：全部數字均直接由 `hkex_backtest.portfolio.simulate_portfolio_curve` 基於實盤交易帶重算；此結果揭示「單筆等權正期望值 ≠ 槽位受限 FIFO 組合正回報」，後續 v3 可進一步實作訊號品質排序配額（如 RS 排名優先）。

**9、優先序 3C｜已除牌股歸檔防倖存者偏差（`delisted_archive.py`）**：整合披露易官方 `inactivestock_sehk_c.json`／`_e.json`，嚴格排除 GEM `08xxx`（`8000 <= code_num < 9000`），遇歷史重複代碼時取最大發行人編號 `i`（確保 `03333` 映射至「中國恒大／EVERGRANDE」而非舊發行人「森源國際」，`00708` 映射「恒大汽車」），並設現役重用代碼碰撞守衛（如 `00020` 列入 `reusedCodes` 而不誤判為除牌）。實盤統計：主板退市名錄 `404` 隻、重用代碼 `172` 隻、取得騰訊 K 線 `359` 隻、落入 2018 年以來回測窗口 `308` 隻、未探測 `0` 隻、每日新增除牌 `0` 隻、長期停牌觀察（陳舊逾 30 日）`92` 隻。抽檢：`00011` 恒生銀行（`2026-01-14`、`154.3`）、`03333` 中國恒大（`2024-01-29`、`0.163`）、`00708` 恒大汽車（`2025-03-31`、`0.17`）、`02479` 天聚地合（`2025-03-31`、`65.0`）。

**10、優先序 4｜GitHub Actions 升級 Node.js 24（暫存於 `docs/workflow-v2-node24.yml`）**：已備妥升級至 `actions/checkout@v7` 與 `actions/setup-python@v7`、加入 `--archive-out data/hkex-delisted-archive.json` 參數、維持 `timeout-minutes: 30` 與 3 次 rebase 推送重試並更新 Sanity Gate 及 git staging 之完整版本。因本機環境 `GH_WRITE_TOKEN` 僅有 `repo` scope 而無 `workflow` scope（`github` plugin 於本對話無 push 權限），PR #6 維持 `.github/workflows/update-hkex-screener.yml` 與 `main` 相同以免阻擋推送，並於 `scripts/update_hkex_screener_daily.py` 加入無 `--archive-out` 時自動讀取同目錄 `hkex-delisted-archive.json` 之 `inBacktestWindowCount` 回退；請 Don 於本機或具 `workflow` 權限環境執行 `cp docs/workflow-v2-node24.yml .github/workflows/update-hkex-screener.yml` 一鍵啟用。

---

## 五、已驗證

**11、自動化測試、一致性校驗與視覺截圖**：`node --check` 通過 `screener/` 全部 **7／7** 支 JS 檔；單元測試 `/opt/pipx/bin/pytest tests/unit -q` 通過 **`198 passed, 1 skipped in 3.80s`**（涵蓋真實 27 組 JS／Python 組合模擬精準對齊、同日平倉案例、南向解析與指紋防重複、退市歸檔重複代碼／GEM／重用守衛、半仙價位四捨五入、現行 workflow 及暫存 `docs/workflow-v2-node24.yml` `@v7`、schema `1.1.0`、零貨幣符號與零禁用網域）；Playwright E2E `tests/e2e_screener_playwright.py` 回傳 **`E2E_SCREENER_PLAYWRIGHT_OK`**（`tab1CsvRows: 2473`、`tab1CsvCols: 47`、`legacyPoolRows: 184`、迷你回測畫布 `678×360` 32 色、手機 4 視圖全數 `sw=cw=bsw=390`、零 Console／Page／本機 4xx–5xx 錯誤）；視覺覆核 `tab1_desktop.png`（體制雷達＋南向雷達完整呈現）、`tab2_desktop_portfolio.png`（4×2 KPI 卡片均衡銳利）、`tab1_desktop_drawer_01228.png`（`2.065 港元`／`2,065 港元`／單行 `3 手（3,000 股）`）、`tab2_desktop_delisted.png`、`tab1_mobile.png` 與 `tab2_mobile.png` 全數達標。回測引擎亦透過重用預計算陣列與 Linux `fork` 平行處理將全量暖快取重算縮至約 4.5 分鐘，且 `data/hkex-backtest-summary.json` 僅時間戳更新、全部策略數值與 v1 完全一致。

---

## 六、待核實／阻塞

**12、現階段限制與後續觀察項**：第一，已除牌股歸檔已建立索引與前端展示，惟尚未取得退市股完整歷史逐日復權 K 線重跑 8 年全母體回測（`--include-delisted-archive` 介面已預留），因此現行回測指標仍存在一定倖存者偏差；第二，組合模擬器採代碼順序 FIFO 配額且為收市平倉記帳口徑（`realized_on_exit_book_nav`），尚未含訊號評分排序或盤中盯市淨值插值；第三，PR #6 合併至 `main` 後，仍須於首次每日 `18:15 HKT` Actions 排程實跑時觀察南向 `DailyStat`／CCASS 與退市名錄在 GitHub runner 環境的穩定度與連線耗時。

---

## 七、下一步

**13、待 Don 審閱與 v3 候選路線**：第一步，由 Don 審閱並決定是否合併 PR #6 至 `main`（合併後將自動觸發 GitHub Pages 部署 v2）；第二步，於具 `workflow` scope 環境套用 `cp docs/workflow-v2-node24.yml .github/workflows/update-hkex-screener.yml` 並觀察首輪每日 Actions `@v7` 實跑南向及歸檔欄位輸出；第三步，v3 可優先評估「依 RS／指標評分排序分配槽位（取代 FIFO 代碼順序）」以實證能否扭轉組合層拖累，並分批將 `308` 隻窗口內退市股完整日線納入 `--include-delisted-archive` 回測消弭倖存者偏差；第四步，可依需要補充 `gemcodex/gemcodex` 首頁連入連結及每季自動重算。

---

## 八、驗收

**14、九項標準交付摘要表**

| 交付欄位 | 本輪實況紀錄 |
| :--- | :--- |
| 日期時間（香港） | 2027-01-01 15:23 HKT |
| 帳戶與階段 | `anthonylam1031@gmail.com`（1031 接手 v2 角色；`gdrive` CLI 通道為 `anthonylam1030@gmail.com`）｜v2 四項優先清單全部實作完成並提交 PR #6（不合併 `main`） |
| 現行檔版本 | 分支 `feat/hkex-quant-screener-v2`（切自 `df230e9`，遠端 `main@c3a8f27`，PR #6 `mergeable: clean`、主提交 `946d5bf37907853451d424266d511ecfad98022e`）；Drive `00_` 現行交接與 `12_` 第 `**16、**` 條同步更新 |
| 改動分頁及格位 | 新增 `scripts/hkex_backtest/{portfolio,southbound,delisted_archive}.py`、`screener/portfolio-sim.js`、`data/{hkex-delisted-archive,hkex-portfolio-oos-trades}.json`、`docs/workflow-v2-node24.yml`；修改 `data_loader.py`、`engine.py`、`run_hkex_backtest.py`、`update_hkex_screener_daily.py`、`verify_drive_handoff.py`、`screener/{index.html,screener.css,hkex-quant.js,trade-card.js,mini-backtest.js,rule-builder.js}`、`data/{hkex-screener-daily,hkex-backtest-summary}.json`、`tests/` 及本交接檔；**零改動** `.github/workflows/`、`rsi-divergence/`、`models/`、`screener.js`、`indicators.js` |
| 原值／重算值 | 半仙價 `01228` `rawClose` 由 2 位 `2.06` 統一為 3 位 `2.065`（對齊 `lotEntryCostHkd=2065.0`）；組合模擬器揭露前四強 10 槽 FIFO 實盤 `-43.34%`（`native/all`）對比 `cash_100/all` `-32.63%`（MDD 收窄 `11.52 pp`）；退市歸檔修正 `03333` 由「森源國際」校正為「中國恒大」並排除 GEM `08xxx`（主板 `404` 隻、未探測 `0` 隻）；摘要 JSON 核心數值與 v1 零差異 |
| 來源 | 授權 `proxy.finance.qq.com`、港交所官方 `DailyStat` JS、披露易 CCASS `mutualmarket.aspx` 與 `inactivestock_sehk_c.json`／`_e.json` |
| 測試 | `node --check` 7/7；`pytest tests/unit -q` `198 passed, 1 skipped`；Playwright `E2E_SCREENER_PLAYWRIGHT_OK`＋6 張實圖覆核通過；`verify_drive_handoff.py` 確認 6A 三檔零改動 |
| 未完成 | PR #6 待 Don 審閱合併；套用 `docs/workflow-v2-node24.yml` 至 `.github/workflows/update-hkex-screener.yml`（需 `workflow` scope）並觀察首輪 Actions `@v7` 實跑；退市股全歷史 K 線回測與非 FIFO 排序配額（列為 v3 候選） |
| 驗收結論 | **v2 代碼、實盤數據、測試與視覺覆核全部就緒**，維持嚴格 2A 與 6A 紅線，提請 PR #6 審閱 |

表註：所有數值、檔案大小與測試輸出均源自本輪工具實測結果，無虛構或佔位符。

---

## 九、交回

**15、後續接手指引**：合併前請勿直接覆寫 `main`；任何帳戶後續接手時請先讀本檔 `00_`（`1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP`）、`12_HKEX與跨項目_對話同步誌.md`（`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`）末尾及 PR #6 審閱意見，於 `12_` 以「只追加、不刪改」原則記錄下一條，並嚴格遵守 6A 三個受保護自動接力檔零觸碰。

---

## 參考來源

線上生產篩選器（v1 GitHub Pages）：https://gemcodex.github.io/stock-research-models/screener/
GitHub Pull Request #6（v2 待審閱）：https://github.com/gemcodex/stock-research-models/pull/6
GitHub Pull Request #4（v1 已合併）：https://github.com/gemcodex/stock-research-models/pull/4
授權倉庫 `gemcodex/stock-research-models`：https://github.com/gemcodex/stock-research-models
港交所官方南向每日統計（DailyStat JS）：https://www.hkex.com.hk/eng/csm/DailyStat/data_tab_daily_20261231e.js
披露易港股通持股紀錄（CCASS）：https://www3.hkexnews.hk/sdw/search/mutualmarket.aspx?t=hk
披露易已除牌股份名錄（中文）：https://www1.hkexnews.hk/ncms/script/eds/inactivestock_sehk_c.json
披露易已除牌股份名錄（英文）：https://www1.hkexnews.hk/ncms/script/eds/inactivestock_sehk_e.json
Drive 專案交接資料夾：https://drive.google.com/drive/folders/17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t
`00_HKEX技術分析回測與篩選器_1030與1031現行交接.md`：https://drive.google.com/file/d/1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP/view
`05_hkex_100x_screener_and_pipeline_snapshot.tar.gz`（v1 快照）：https://drive.google.com/file/d/1Dhgu6xvGCexyE8xpLu3fbL4BKG-wtg9s/view
`12_HKEX與跨項目_對話同步誌.md`：https://drive.google.com/file/d/1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR/view
