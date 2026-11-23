> 2026-11-23 更新：Render Free／Neon Free 的獨立三端 Staging 已完成程式準備及本機 HTTPS／PostgreSQL 驗證，尚未建立雲端資源。以 [部署說明](../DEPLOY_STAGING.md) 與 [交接](handoffs/2026-11-23-render-neon-staging.md) 為最新依據。

# 跨工具開發交接

文件準備日：2026-10-17（Asia/Taipei）。本頁是所有人類與AI共用的接手入口，與供應商無關；不代表外部工具已授權或本次已commit/push。Repository：[LYQjimmy/hou-anxin-yilan-demo](https://github.com/LYQjimmy/hou-anxin-yilan-demo)。

## 接手順序

先確認本工具自己的GitHub身分與私人庫/本機目錄權限，檢查git status與remote，再fetch最新原始碼；有dirty或分歧先保全，不能用reset/force替代分析。先讀README、CONTRIBUTING、AGENTS及docs的架構/SETUP/DEPLOYMENT。本次文件提案基於feature/cross-tool-docs的1424ae8c3cb03bf6824e3532e720f7c1025f7ff0，真正下次接手要重新查遠端。

從核對過的基準開feature/*、fix/*或ai-test/<tool>-<task>，不要直接覆蓋main。重大修改前後留下可比較的diff、標準測試與結果；原測試不能刪除、skip或弱化來取得綠燈。既有問題與新增回歸分開。經使用者確認具體變更後才commit/push，沿用既有相關PR，不另開重複文件PR；合併與正式部署另待授權。

核心協作規範在[CONTRIBUTING](../CONTRIBUTING.md)及[WORKFLOW](WORKFLOW.md)；工具專用檔只作入口。禁止提交secrets、正式DB、私人OAuth或未授權資料；不修改正式DB、不自行部署/改URL/啟付費。衝突逐檔分析並重測，不force push。工具若無法確認分支、或會不經確認自動push，只使用另經核准的隔離測試庫。

## 本專案的接續限制

候安心是合成資料與規則型候診模擬原型，lib/simulation.ts不是已訓練AI或臨床模型，不接真實病患/醫院API。原main7提交及工具checkpoint原備份保全，PUOS與mock分發不混入此repo。

Node24執行既有simulation測試，build及lint分別記錄。原19項lint屬baseline，涉及a11y、React effect與chart型別使用，不能都當純格式，也不能用全面重構或關閉規則掩蓋。pnpm所有命令保持同一store/config；缺失的原鎖定optional平台套件屬環境問題，先驗包完整性，不升級lockfile。

## 每次重大修改的交接紀錄

將下列紀錄追加到本頁，或另存docs/handoffs/<日期>-<任務>.md並從本頁連結；尚無任務就不要生成空紀錄。不要把當前工具的聊天記憶當成唯一紀錄。

| 欄位 | 必填內容 |
| --- | --- |
| 任務/完成內容 | 具體功能、未做的範圍；不要把草稿寫成正式版 |
| 工具/模式/日期 | 本機/雲端、runtime版本、Asia/Taipei |
| repo/branch/base SHA | 完整repo URL、任務分支、修改前commit |
| commit狀態 | 已提交的完整SHA；尚未核准就填未提交及工作樹diff位置 |
| 修改檔案 | 每個路徑與理由；SQL/generated檔另外標示 |
| 測試 | 實際指令、exit code、pass/fail/skip、測試分支SHA與日誌；沒跑填未執行 |
| 既有/新增問題 | 已知baseline與本次回歸分開；mock不當正式服務驗收 |
| 待辦/下一工具限制 | 授權、OS/runtime、資料/secret需持有人補入，附相關PR |
| 還原 | 基準SHA、保全位置、未提交patch；共享版本以審查過的revert PR處理 |
| 人工確認 | 具體commit/push/PR/合併/部署核准範圍；沒有核准填待確認 |

實際值、密碼、個資與Token一律不填本文件。停用某個AI不影響Git原碼與這份交接規範。


## 2026-11-22 三端與 AI 來源同步

最新功能、驗收、授權與部署限制見 [交接紀錄](handoffs/2026-11-22-phase3-dashboard-sync.md)。模型、資料庫、訓練資料與憑證不提交；最新 GitHub 分支狀態以 PR 為準。
