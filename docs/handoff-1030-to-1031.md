# HKEX 港股技術分析 8 年實證回測與「100 倍好用」雙模式篩選器｜1030 與 1031 現行靜態交接書（v3 已上線＋v4 待合併 PR 版）

**核心結論**：本輪已完成兩大階段。第一階段，**v3 PR #7 已合併至 `main`（Merge Commit `82e41731063ce41eaf501058166bf0268210beaa`）並正式上線 GitHub Pages**（部署 Run `53158920040` 成功、6 大生產端點全數 HTTP 200、保留 `feat/hkex-quant-screener-v3` 分支、線上雙視窗 Playwright `LIVE_V3_PROD_SMOKE_OK`）。第二階段，已於新分支 **`feat/hkex-quant-screener-v4`** 完成組合層實盤容量與衝擊成本突破並提交待審閱 PR（不自動合併 `main`）：新增 **RS × 流動性雙因子複合排隊（`rs_liq_blend`，對數化 `ADT20` 與因果 RS 百分位各佔 50%）**、**Almgren-Chriss 平方根市場衝擊滑點（`sqrt_hkex` 1% ADT ≈ 42 bps／`sqrt_stress` 2×）**、**單股 2%／5% ADT 參與率倉位上限**，以及 **即時流動性與前 5 大盈利股集中度診斷列**。實證顯示：在 `500,000` 港元固定 50 bps 下，`rs_liq_blend` 獲 **`+77.86%`（Sharpe `1.1543`、MDD `21.37%`、成交中位數 `417M` 港元）**，較純 `rs_desc`（`+82.03%`、Sharpe `0.8784`、MDD `26.76%`、`47M` 港元）提升流動性 **8.9 倍**並收窄回撤 `5.39 pp`；一旦計入 `sqrt_hkex` 衝擊成本，`rs_liq_blend` 由 `500,000` 港元起即全面反超 `rs_desc`（`+75.22%` vs `+74.58%`），於 **`10,000,000` 港元配 2% 參與率上限**下更穩守 **`+70.13%`（Sharpe `1.0845`、MDD `20.18%`、僅 19 筆縮倉）**，反觀純 `rs_desc` 急跌至 **`+18.54%`（Sharpe `0.4264`、136 筆縮倉）**。全程嚴守 **2A 修訂（`minPriceHkd: null`）** 與 **6A 紅線（三個自動接力系統檔零觸碰）**。

---

## 一、目標和範圍

**1、兩階段交付邊界**：第一階段合併已核准的 v3 PR #7 至 `main`（保留 `feat/hkex-quant-screener-v3` 分支）並完成線上端點及雙視窗覆核；第二階段於 `feat/hkex-quant-screener-v4` 實作 `RS × 流動性` 複合排隊、平方根衝擊成本與參與率縮倉，**零改動** `.github/workflows/`、`rsi-divergence/`、`models/`、`screener/screener.js`、`screener/indicators.js` 及 `data/hkex-screener-daily.json`。

**2、六項鎖定決策與現行狀態**

| 決策編號 | 現行落地狀態 |
| :--- | :--- |
| 1A 入口方案 | v3 已於生產網址運行；v4 於 PR 升級 Tab 2 組合模擬器為 8 控制項平衡網格（桌面 4×2／手機 2×4）與歸因診斷列，`screener.js`／`indicators.js` 零修改。 |
| 2A 修訂股票池 | 持續強制執行 **`minPriceHkd: null`、`priceFloorRemoved: true`**；實證 `rs_liq_blend` 於 `all` 與 `gte_1_hkd` 均達 `+77.86%`（MDD `21.37%`），`rs_desc` 則由保留低於 1 港元股貢獻 `+17.43 pp`。 |
| 3A 週期與成本 | 維持 50／75／100 bps 固定基準，並於 v4 新增平方根動態衝擊成本（`sqrt_hkex`／`sqrt_stress`）與 2%／5% ADT 參與率上限壓力測試。 |
| 4A 互動功能 | Tab 2 預設啟用 `rs_liq_blend`，新增 `#ps-impact`、`#ps-part-cap`、`#ps-capital` 上限放寬至 `20,000,000` 港元、`[data-ps="rank-diff"]` Sharpe 差異及 `[data-ps="diag-bar"]` 前 5 大貢獻籌碼。 |
| 5A 交付切分 | v3（PR #7）已合併上線 `main`；v4 切獨立分支提交待審閱 PR，絕不自動合併 `main`。 |
| 6A 靜態交接紅線 | **嚴禁改動、覆寫或留言於**自動接力狀態機 `1AMeR_Qz5BlTbMn-bqR7UJyOf5u6ADL-m`、執行看板 `1xJlTv2oD3nJCTh27sz5KfDY5ztkWkp9F` 及 Don 派工指令板 `1LtTtwR29pNe9lmtzG_Dj2IC_KyfsTvTx-XAmzHTb5ig`。 |

表註：全篇禁用貨幣符號字元，統一以「港元」或「HKD」標示；本機 `gdrive` CLI 通道綁定 `anthonylam1030@gmail.com`，並如實標記執行角色。

---

## 二、資料截點／更新時間

**3、數據與部署時間基準**：v3 PR #7 合併時間為 `2027-01-01T15:29Z`（`23:29 HKT`），GitHub Pages 部署 Run `53158920040` 完成後線上 `data/hkex-screener-daily.json` 為 `2027-01-01 18:54 HKT` 排程快照；v4 組合稽核摘要與 OOS 交易帶（`schemaVersion="1.2.0"`、`88,381` 筆、`678` 交易日）刷新於 `2027-01-01 23:33 HKT`（底層為含 308 隻已除牌股之 8 年回測母體 `2,781` 隻）。

---

## 三、唯一現行版本

**4、倉庫、分支與雲端資產索引（SSOT）**

| 項目類型 | 現行識別與狀態 |
| :--- | :--- |
| 線上生產 `main`（v3） | PR #7 合併 `82e41731063ce41eaf501058166bf0268210beaa`；Pages Run `53158920040` 成功；`feat/hkex-quant-screener-v3` 分支保留（`55486ded`） |
| v4 開發分支與 PR | 分支 `feat/hkex-quant-screener-v4`（切自 `82e4173`）；PR #8 待審閱（`open`、`mergeable: clean`，主提交 `1c8bd905c540bcd182f5135d526c56ba30c56d35`，絕不自動合併） |
| v4 數據檔案體積 | `data/hkex-backtest-summary.json`（`346,800` bytes，含 `8` 筆 `portfolioRankAudit`＋`20` 筆 `portfolioScalabilityAudit`）；`data/hkex-portfolio-oos-trades.json`（`2,509,155` bytes = `2.39 MB`，`schemaVersion: "1.2.0"`） |
| Node 24 工作流暫存 | `docs/workflow-v2-node24.yml`（因 `GH_WRITE_TOKEN` 缺 `workflow` scope，待 Don 套用至 `.github/workflows/update-hkex-screener.yml`） |
| Drive 交接資料夾與檔案 | 資料夾 `17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t`；`00_`（`1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP`）；`12_` 同步誌（`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`，追加 `**18、**`） |

表註：`01_` 至 `05_` 歷史藍圖、報告與快照完整保留未刪改；未授權倉庫均未觸碰。

---

## 四、已完成（第一階段 v3 上線＋第二階段 v4 實盤容量與衝擊稽核）

**5、第一階段｜v3 PR #7 合併、Pages 部署與線上覆核**：PR #7 合併至 `main`（`82e4173`）後，Pages Run `53158920040` 成功；6 大生產端點（`screener/`、`portfolio-sim.js`、`summary`、`tape`、`daily`、`delisted`）全數 HTTP 200 且符合 v3 schema（`survivorshipMitigated=true`、`2,781` 股、`88,381` 筆交易、`minPriceHkd=null`）；線上雙視窗冒煙測試 `LIVE_V3_PROD_SMOKE_OK`（Tab 1 `2,473` 股、`01228` `2.065 港元`／`2,065`；Tab 2 `24` 策略、預設 `rs_desc` `910,128 港元`／`+126.41 pp`、切換 `liq_desc` `676,418 港元`／`fifo_code` `278,071 港元`、畫布 `1216×340`、`#q-surv-audit-box` 正常；Tab 3 `184` 股；手機 `390×844` 三頁籤各寬 `116px` 且 `sw=cw=bsw=390`、零錯誤）。已目視覆核 3 張線上截圖。

**6、第二階段 A｜固定 50 bps 排隊機制對照（`500,000` 港元、10 槽、含 308 退市股）**

| 排隊機制 × 熊市覆蓋 | 實盤模擬結果與集中度／流動性 |
| :--- | :--- |
| `rs_liq_blend / native`（v4 推薦） | 期末 `889,279.47` 港元（`+77.86%`、CAGR `+23.33%`、Sharpe **`+1.1543`**、MDD `21.37%`、`243` 執行／`7,639` 跳過、`ADT20` 中位 **`417.0M`**、Top-5 `86.0%`／Top-1 `20.4%`） |
| `rs_liq_blend / cash_100` | 期末 `957,994.27` 港元（`+91.60%`、CAGR `+26.72%`、Sharpe **`+1.3069`**、MDD `21.37%`、`235` 執行、`ADT20` `415.0M`、Top-5 `75.4%`／Top-1 `18.3%`） |
| `rs_desc / native`（v3 基準） | 期末 `910,128.03` 港元（`+82.03%`、CAGR `+24.37%`、Sharpe `+0.8784`、MDD `26.76%`、`266` 執行、`ADT20` `47.0M`、Top-5 `85.2%`／Top-1 `24.2%`） |
| `rs_desc / cash_100` | 期末 `987,779.32` 港元（`+97.56%`、CAGR `+28.14%`、Sharpe `+0.9885`、MDD `26.76%`、`259` 執行、`ADT20` `50.0M`、Top-5 `70.5%`／Top-1 `20.4%`） |
| `liq_desc / native` | 期末 `676,417.65` 港元（`+35.28%`、CAGR `+11.63%`、Sharpe `+0.7428`、MDD `18.61%`、`245` 執行、`ADT20` `606.0M`、Top-5 `126.4%`／Top-1 `41.0%`） |
| `liq_desc / cash_100` | 期末 `694,581.63` 港元（`+38.92%`、CAGR `+12.72%`、Sharpe `+0.8157`、MDD `18.61%`、`233` 執行、`ADT20` `582.0M`、Top-5 `94.1%`／Top-1 `30.2%`） |
| `fifo_code / native`（v2 基準） | 期末 `278,071.41` 港元（`-44.39%`、CAGR `-19.24%`、Sharpe `-0.6796`、MDD `52.65%`、`300` 執行、`ADT20` `68.0M`、淨利潤非正） |
| `fifo_code / cash_100` | 期末 `325,035.07` 港元（`-34.99%`、CAGR `-14.52%`、Sharpe `-0.4771`、MDD `46.11%`、`284` 執行、`ADT20` `68.0M`、淨利潤非正） |

表註：`rs_liq_blend / native` 前 5 大淨利潤貢獻為 `06869`（`+79,514` 港元、均 `ADT 1,661M`）、`01888`（`+73,192`、`781M`）、`00358`（`+69,978`、`606M`）、`06181`（`+56,378`、`577M`）、`02338`（`+55,616`、`531M`），均屬機構可成交之中大型股；`rs_desc / native` 則高度集中於 `01723`（`+99,382`、`10.5M`）、`02225`（`+80,665`、`15.0M`）、`09963`（`+56,849`、`11.0M`）及 `01757`（`+43,474`、`15.0M`）等細價股。

**7、第二階段 B｜資金規模擴展與平方根市場衝擊壓力測試（`sqrt_hkex`：1% ADT ≈ 42 bps 雙邊，原生體制）**

| 資金規模 × 排序／上限 | 實盤模擬結果與衝擊成本 |
| :--- | :--- |
| `500,000` 港元｜`rs_liq_blend` | **`+75.22%`**（Sharpe `1.1270`、MDD `21.56%`、平均衝擊 `+6.53 bps`、總成本 `56.53 bps`） |
| `500,000` 港元｜`rs_desc` | `+74.58%`（Sharpe `0.8272`、MDD `27.20%`、平均衝擊 `+16.45 bps`、總成本 `66.45 bps`） |
| `2,000,000` 港元｜`rs_liq_blend` | **`+72.64%`**（Sharpe `1.0998`、MDD `21.77%`、平均衝擊 `+13.02 bps`） |
| `2,000,000` 港元｜`rs_desc` | `+67.67%`（Sharpe `0.7775`、MDD `27.63%`、平均衝擊 `+32.57 bps`） |
| `5,000,000` 港元｜`rs_liq_blend` | **`+69.70%`**（Sharpe `1.0685`、MDD `22.02%`、平均衝擊 `+20.50 bps`） |
| `5,000,000` 港元｜`rs_desc` | `+60.17%`（Sharpe `0.7211`、MDD `28.12%`、平均衝擊 `+50.92 bps`） |
| `10,000,000` 港元｜`rs_liq_blend` | **`+66.49%`**（Sharpe `1.0335`、MDD `22.30%`、平均衝擊 `+28.86 bps`、Top-5 `95.8%`） |
| `10,000,000` 港元｜`rs_desc` | `+52.27%`（Sharpe `0.6589`、MDD `28.71%`、平均衝擊 `+71.12 bps`、Top-5 `118.5%`） |
| `10,000,000` 港元＋2% 上限｜`rs_liq_blend` | **`+70.13%`**（Sharpe **`1.0845`**、MDD **`20.18%`**、衝擊 `+26.91 bps`、僅 `19` 筆縮倉） |
| `10,000,000` 港元＋2% 上限｜`rs_desc` | **`+18.54%`**（Sharpe `0.4264`、MDD `25.50%`、衝擊 `+46.90 bps`、高達 **`136` 筆縮倉**） |
| `10,000,000` 港元＋2% 上限｜`liq_desc` | `+30.29%`（Sharpe `0.6608`、MDD `17.66%`、衝擊 `+21.19 bps`、僅 `6` 筆縮倉） |
| `10,000,000` 港元＋2% 上限｜`fifo_code` | `-44.25%`（Sharpe `-0.8361`、MDD `52.23%`、衝擊 `+40.03 bps`、`106` 筆縮倉） |

表註：完整 20 組 `portfolioScalabilityAudit` 數據已寫入 `data/hkex-backtest-summary.json`；`rs_liq_blend` 與 `rs_desc` 均屬 Top-5 集中贏家分佈（固定 50 bps 下約 `85%`–`86%`），惟 `rs_liq_blend` 於大資金與衝擊約束下展現顯著更佳的風險調整回報及容量韌性。

---

## 五、已驗證

**8、全套自動化與視覺覆核紀錄**：JS 語法 `node --check` 通過 `7/7`；單元測試 `/opt/pipx/bin/pytest tests/unit -q` 通過 **`199 passed, 1 skipped in 6.09s`**（含 `calcLiqScoreInt` 邊界對齊、4 種排隊模式 × 4 種衝擊／縮倉組合之合成與真實 88,381 筆交易帶 `< 1e-6` JS／Python 對齊、`topContributors` 逐筆核對及 `10,000,000` 港元容量測試）；Playwright E2E 回傳 **`E2E_SCREENER_PLAYWRIGHT_OK`**（覆蓋 `#ps-rank-mode` 預設 `rs_liq_blend` 切換、`#ps-impact`、`#ps-part-cap`、`#ps-capital` `10000000`、`[data-ps="diag-bar"]` 19 筆縮倉與手機 4 視圖全數 `sw=cw=bsw=390`、零錯誤）；已目視覆核 `tab2_desktop_portfolio.png`、`tab2_mobile.png` 及 `tab2_mobile_portfolio.png`（4×2 桌面網格與 2×4 手機觸控控制項清晰平衡、無溢位）。

---

## 六、待核實／阻塞

**9、殘餘風險與工程限制**：第一，即便採用 `rs_liq_blend`，前 5 大贏家仍貢獻 `86.0%` 淨利潤（`cash_100` 為 `75.4%`），且於固定 10 槽組合下單一標的集中風險仍須於實盤透過倉位上限與動態止損控制；第二，本機 `GH_WRITE_TOKEN` 缺 `workflow` scope，故 `docs/workflow-v2-node24.yml`（`@v7` Node.js 24＋每日自動提交退市歸檔）仍待 Don 套用；第三，172 個現役重用代碼歷史分段仍未納入退市回測，且平方根衝擊係數（1% ADT ≈ 42 bps）屬標準參數估算，非港交所 L2 盤口逐筆滑點實測。

---

## 七、下一步

**10、待 Don 決策與後續候選方向**：第一步，審閱並決定是否合併 v4 PR #8 至 `main`（合併後 GitHub Pages 將自動上線 `rs_liq_blend` 與容量／衝擊模擬器）；第二步，於具 `workflow` scope 環境執行 `cp docs/workflow-v2-node24.yml .github/workflows/update-hkex-screener.yml` 啟用 Node.js 24 `@v7` 與每日自動更新退市歸檔；第三步，v5 可評估跨市場波動率平價權重（Inverse-ATR 倉位配置，檢驗能否進一步降低 Top-5 利潤集中度與回撤）及自動化季度重算 `hkex-backtest-summary.json`。

---

## 八、驗收

**11、九項標準交付摘要表**

| 交付欄位 | 本輪實況紀錄 |
| :--- | :--- |
| 日期時間（香港） | 2027-01-01 23:40 HKT |
| 帳戶與階段 | `anthonylam1031@gmail.com`（1031 角色；`gdrive` CLI 通道為 `anthonylam1030@gmail.com`）｜Phase 1 v3 PR #7 合併上線驗證完畢；Phase 2 v4 開發實證完畢並開立 PR #8（不自動合併） |
| 現行檔版本 | 線上 `main`：PR #7 Merge `82e41731063ce41eaf501058166bf0268210beaa`；v4 分支 `feat/hkex-quant-screener-v4`（切自 `82e4173`，PR #8 主提交 `1c8bd905c540bcd182f5135d526c56ba30c56d35`） |
| 改動分頁及格位 | v4 共 9 檔：`scripts/hkex_backtest/portfolio.py`、`scripts/run_hkex_backtest.py`、`screener/portfolio-sim.js`、`screener/screener.css`、`data/hkex-backtest-summary.json`、`data/hkex-portfolio-oos-trades.json`、`tests/` 2 檔與本檔；零改動 `.github/workflows/`、`rsi-divergence/`、`models/`、`screener.js`、`indicators.js`、`hkex-screener-daily.json` |
| 原值／重算值 | `500,000` 固定：`rs_desc` `+82.03%`／Sharpe `0.88`／`47M` vs `rs_liq_blend` `+77.86%`／Sharpe `1.15`／`417M`；`10,000,000`＋`sqrt_hkex`＋2% 上限：`rs_desc` `+18.54%`（`136` 縮倉）vs `rs_liq_blend` **`+70.13%`**（`19` 縮倉） |
| 來源 | 授權 `proxy.finance.qq.com` 既有 2,781 股（含 308 退市股）OOS 交易帶及披露易官方已除牌名錄 |
| 測試 | v3 線上 6 端點 HTTP 200＋`LIVE_V3_PROD_SMOKE_OK`；v4 `node --check` 7/7、`pytest` `199 passed, 1 skipped`、Playwright `E2E_SCREENER_PLAYWRIGHT_OK`＋3 張實圖覆核、`verify_drive_handoff.py` `VERIFY_DRIVE_HANDOFF_OK` |
| 未完成 | v4 PR #8 待 Don 審閱合併；套用 `docs/workflow-v2-node24.yml`（需 `workflow` scope）；Inverse-ATR 波動率平價倉位（v5 候選） |
| 驗收結論 | **v3 已穩定上線生產環境**；**v4 容量與衝擊模型、雙語 JS/Python 精準對齊、診斷列 UI 與測試全部就緒**，提請 PR #8 審閱 |

表註：所有數值均來自本輪工具實測與原子寫入 JSON 檔案，無虛構或佔位符。

---

## 九、交回

**12、後續接手指引**：請勿自動合併 v4 PR #8 至 `main`；任何帳戶後續接手時請先讀本檔 `00_`（`1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP`）、`12_HKEX與跨項目_對話同步誌.md`（`1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR`）第 `**18、**` 條及 v4 PR #8 審閱意見，並嚴守 6A 三檔零觸碰。

---

## 參考來源

線上生產篩選器（v3 已上線）：https://gemcodex.github.io/stock-research-models/screener/
GitHub Pull Request #8（v4 待審閱）：https://github.com/gemcodex/stock-research-models/pull/8
GitHub Pull Request #7（v3 已合併）：https://github.com/gemcodex/stock-research-models/pull/7
GitHub Pages 部署 Run `53158920040`：https://github.com/gemcodex/stock-research-models/actions/runs/53158920040
GitHub Pull Request #6（v2 已合併）：https://github.com/gemcodex/stock-research-models/pull/6
GitHub Actions 每日掃描實跑 Run `53121052159`：https://github.com/gemcodex/stock-research-models/actions/runs/53121052159
GitHub Pull Request #4（v1 已合併）：https://github.com/gemcodex/stock-research-models/pull/4
Drive 專案交接資料夾：https://drive.google.com/drive/folders/17GGeNXSa3N4bfbhWT3Frf259l7BrFi_t
現行交接書 `00_`：https://drive.google.com/file/d/1MVfFmlNpklBi2tdK-X5j7OaE6L1Y4ASP/view
對話同步誌 `12_`：https://drive.google.com/file/d/1Wak1HFQ3gOH8dZ7caZyXxfxGHM2n2uwR/view
