# GitHub 整合與新環境驗證

核對日期：2026-10-16（Asia/Taipei）。這份紀錄補充先前的原始碼盤點與文件準備結果；安裝及建置結果來自真正從 GitHub 取得的新 clone。

私人 Repository：[LYQjimmy/hou-anxin-yilan-demo](https://github.com/LYQjimmy/hou-anxin-yilan-demo)。通用文件位於 `feature/cross-tool-docs`，透過[文件草稿 PR #1](https://github.com/LYQjimmy/hou-anxin-yilan-demo/pull/1)審查；本次沒有合併 main 或發布網站。

## 原始碼與版本保全

- main 保留來源提交 `739b624a84b442356c7248ac0afb57a35550c6e1` 與原七個 commits。它是來源保全基準，不代表原型已成為完成臨床驗證的醫療產品。
- 原始工作目錄的未提交 `.gitignore`、`.oxlintrc.json`、`tsconfig.json` 與未追蹤 `.env.example` 另保留本機備份，沒有暗中套用至 main。文件分支的 ignore／env 安全補充經逐項審查。
- 其他獨立產品與 mock distribution 未加入本 Repository 的 main。工具 checkpoint 是 tree 物件，仍保留在本機原 refs 與 bundle，沒有偽造 commit、合併 main 或當成 release 發布。
- 已從 GitHub 建立長期工作副本 `C:\Users\user\Documents\GitHub\hou-anxin-yilan-demo`，追蹤 `origin/feature/cross-tool-docs`；fetch、pull --ff-only、refs SHA、README／應用程式／lockfile 一致性與 `git fsck --full --no-reflogs` 均通過。驗證結束時工作樹乾淨。

## 已執行的驗證

環境：Node.js 24.19.0、pnpm 11.25.0；沿用既有 `pnpm-lock.yaml`，沒有修改 package.json、lockfile、架構或應用程式。

| 項目 | 結果 | 範圍 |
| --- | --- | --- |
| 原 lockfile 安裝 | 通過，exit 0 | 首次使用 `install --frozen-lockfile --ignore-scripts --ignore-workspace`，官方 npm registry、空 user／global npm 設定與本次指定 store／cache |
| 模擬測試 | 通過，18 assertions | 新 clone 執行 `node --experimental-strip-types tests/simulation.test.mjs`；純邏輯、合成資料，沒有 live API |
| 建置 | 通過，exit 0 | 原 `pnpm run build`／vinext build；只產生本機建置結果 |
| lint | 未通過，exit 1 | 19 個既有診斷；沒有為了通過檢查而修改應用程式或放寬規則 |

lint 的 19 個診斷包括 14 個 JSX 無障礙規則、2 個 React compiler 的 EffectSetState，以及 3 個 TypeScript template expression 規則。代表位置包括 `components/ui/input-group.tsx:52`、`components/ui/label.tsx:9`、`components/ui/pagination.tsx:58`、`hooks/use-mobile.ts:16`、`components/ui/carousel.tsx:98`，及 `components/ui/chart.tsx:155`、`:203`、`:302`。這些問題屬保留下來的來源 baseline，應另案審查處理；不能宣稱全部品質檢查已通過。

## pnpm 執行過程的限制

首次 frozen install 確實停用 lifecycle scripts，公開套件下載曾有 `error(23)`，同一次安裝的自動重試後成功。隨後執行 `pnpm run lint` 時沒有完整沿用先前 store 與 ignore-scripts 選項，觀察到 pnpm 11 自動重建 node_modules，改用預設 AppData pnpm store。

同批行程助理的自動重建日誌明確記錄三個公開 esbuild 套件的 postinstall；候安心日誌沒有觀察到相同 postinstall 記錄。因此不能把本次整體驗證描述為「全流程完全沒有執行依賴 scripts」。本次 build 通過的結果是在上述自動重建之後取得，沒有再重複建置來改寫這段紀錄。

最後已僅執行一次明確的離線 `install --offline --frozen-lockfile --ignore-scripts --ignore-workspace`，回到本次指定的隔離 store，exit 0；實際 `.modules.yaml` 的 store 位置已核對。未更改全域 pnpm store 設定，也未刪除預設 cache。後續所有 pnpm 命令應沿用相同 store、cache、空白 npm 設定與明確的依賴 script 政策，並審查日誌，避免驗證環境因隱含重裝而漂移。這些依賴目錄皆為新 clone 安裝所得，沒有借用原專案 node_modules。

## 尚未驗證與下一步

GitHub 原始碼、clone、依賴安裝與本機 build 的可操作性已驗證；持續運作的 Worker／HTTP 服務、正式環境、真實醫院 API、醫療準確率、完整服務還原，以及 Gemini、Claude Code、Cursor、Copilot、Windsurf 等外部 AI 工具接續開發，均未在本次驗證。測試通過不等於已部署或已完成臨床預測驗收。

原網站未重新部署，正式資料與資料庫未修改，沒有停止服務、啟用付費方案或讀取／複製真實秘密。各工具仍需各自取得合法 Repository 權限。

下一步先審查文件 PR，將既有 lint 問題另列修正任務；需要實際預覽、外部 AI 或搬遷託管平台時，使用獨立分支與測試環境另行驗證。操作規範見 [CONTRIBUTING](../CONTRIBUTING.md)、[SETUP](SETUP.md)、[部署與還原](DEPLOYMENT.md)及 [Git 工作流程](WORKFLOW.md)。
