# 整合與驗證狀態

> 2026-10-16 後續驗證更新：[GitHub 新 clone 的實測結果與缺口](GITHUB-INTEGRATION.md)。下文的「本次未安裝／未建置／未推送」是來源準備階段紀錄；最新已執行項目以上述驗證文件為準。

日期：2026-10-16（Asia/Taipei）。此文件記錄本機準備，不宣稱已推送、已合併或已部署。

- 本機 bundle SHA-256：4231b8808dd0ac4805182ab66c0dcc15fe346d652f402febf6fb3930159522a0。
- main：739b624a84b442356c7248ac0afb57a35550c6e1，七個可達 commits；與來源 bundle 原 main 一致。
- 原工具 checkpoint refs 為 tree 物件（87cd0ee5、28d8c9f4），包含其他工作產物；僅在本機副本與 bundle 保留，不建立偽 commit、不合併 main、不發布為 release。
- 原始目錄的三份未提交設定與未追蹤 .env.example 另在管理交付包 backups/uncommitted/hou-anxin-yilan-demo/ 保留；這個 docs 分支的 .gitignore／.env.example 是經逐項審查的通用安全補充，沒有套用那些 dirty 設定。
- 原 main 沒有追蹤 README／AGENTS；本次新增通用文件，未取代既有已提交 README。
- 已執行：Node.js 24.19.0；既有模擬測試 18 assertions 通過，無 npm 依賴、無 live API。
- 尚未執行：乾淨安裝、lint、build、Worker 啟動、正式服務／外部 AI 接續驗證、部署與資料庫操作。
- 已提交來源沒有 .github/workflows 或其他自動部署觸發檔；GitHub Actions／Webhooks 實際設定須由遠端管理者核對。
