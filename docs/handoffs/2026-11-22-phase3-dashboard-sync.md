# 2026-11-22｜候安心三端與 AI 來源同步

使用者已明確要求更新 GitHub 並部署正式網站。本次依既有協作規範使用私人儲存庫的獨立功能分支與 PR，保留 main、既有文件 PR 及歷史，不 force push。

| 項目 | 本次紀錄 |
| --- | --- |
| Repository | `LYQjimmy/hou-anxin-yilan-demo`，已確認 Private |
| 基準 | `ae4c450247437b8eab4554423f4312c141510f1c`，沿用既有跨工具文件 |
| 任務分支 | `feature/phase3-dashboard-sync-20261122` |
| 來源 | 網站既有 Windows 工作區，以及 `C:\Users\user\HouAnxin-AI` 的受限來源清單 |
| 工具／日期 | Codex、本機 Windows、2026-11-22 Asia/Taipei |
| 本機已測 | 2026-11-20 Python 125 tests 通過；原模擬 18 assertions、24 golden、Phase 3 21 assertions、新 6 tests、TypeScript、vinext build 通過；Edge 12 組跨頁及 3 場次重啟驗收通過 |
| 本次驗證 | 已核對來源保護 manifest、模型／封存研究／公開候選版未變；同步僅允許列出的文字來源與小型合成測試 fixture |
| 未驗證 | 新 GitHub clone、GitHub CI、正式三端 API、實體平板及其他瀏覽器 |
| 模型 | 保留 Phase 2 主模型選擇，未重新訓練；模型權重不提交 |
| 排除 | `.venv`、`data`、`models`、`results`、SQLite、憑證、訓練資料、完整事件匯出、無關產品、公開候選版與舊 Git checkpoint |

## 本次功能

整合 `/`、`/hospital`、`/simulation` 的場次導覽、醫院儀表板、報到／隊列狀態、合法操作與確認、十種事件、AI 前後比較及事件時間軸。三端從同一 FastAPI／SQLite 取得狀態。

Python 修正同一候診段的預測比較，避免過號回補後比較前一段；事件已套用判斷使用連續已知事件序列。前端暫停時鐘先取得同一 run 的最新版本，後端仍驗證版本與角色。沒有刪除原演算法。

`ai/` 保存正式 AI 來源及測試，涵蓋既有 Phase 1～4；這是備份同步，不是再訓練、再評估或新增開發階段。本機仍從原 AI 路徑執行。

## 部署待處理

現有前端 API 固定本機回環位址，後端也驗證 loopback、Origin、角色、指令版本。直接把此版本部署至公開 Sites 會無法讀取資料。完整三端上線需要所有者指定可執行 Python 的託管位置；另一選項是先更新可獨立運行的患者展示版。不得把 mock 或離線畫面宣稱為已部署的 AI 三端平台。

不要修改已封存的研究結果、上傳登入權杖、關閉授權、使用測試集調整模型，或為了部署重寫核心流程。

## 回復方式

本次來源更新不改正式資料庫、不刪除本機成果。若分支有問題，保留工作區並以基準 SHA 比較；合併後的回復透過審查過的 revert PR，不重寫歷史。本次 PR 的實際 commit 與上傳狀態以 GitHub 為準。
