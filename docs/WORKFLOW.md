# Git 工作流程與備份

適用所有 AI、編輯器與人類。先核對各工具自己的合法 GitHub 授權，不共用或傳遞密碼、Token、SSH 私鑰；採官方 OAuth、GitHub CLI 或 Git Credential Manager。

1. 核對 remote、分支、工作目錄與任務範圍：`git remote -v`、`git status --short`、`git branch --show-current`。保留他人的未提交修改。
2. 在乾淨副本執行 `git fetch origin --prune`，更新本地 main 時僅用 `git pull --ff-only`。已有本機分歧先分析，不能強制覆蓋。
3. 從已核對基準建立 `feature/<task>`、`fix/<task>` 或 `ai-test/<tool>-<task>`。main 保存穩定整合基準；development 僅在共同整合需要時建立。
4. 先說明架構與改動範圍，再修改、執行對應測試與檢查 diff。未能驗證的 runtime、Google、DB 或外部工具明列待驗證。
5. 提供實際修改、測試、風險及回復方式；取得使用者對具體工作授權後才 commit／push 分支，經 PR 審查合併。正式部署另需明確授權。不能控制分支的工具只使用另行核准的私人 sandbox。
6. 衝突先保全兩邊，逐檔處理並重跑測試；禁止 force push 或自動合併未驗收功能。已發布錯誤用審查過的 revert commit 回復，保留歷史。

## Git 備份與還原

在安全的 repo 外目的地執行 `git bundle create <backup.bundle> --all`，再以 `git bundle verify <backup.bundle>` 與 SHA-256 清單核對。另存未提交差異時須先排除憑證、個資、正式資料與第三方限制素材；不得把真實 .env／.dev.vars 放入交接包。Git LFS、submodule、GitHub 設定／issues／PR、外部資料與秘密不會因 bundle 自動完整備份。

演練時在全新目錄 `git clone <backup.bundle> <restore-directory>`，核對指定 commit、branches／tags、完整性、測試與建置。bundle 若含工具專用 tree refs，保留原 bundle；它們不是 commit 或正式 release。一般 clone 不會自動取回所有非標準 refs。

此工作已驗證原始 bundle 的 SHA 與 main commit；完整服務還原還需要 DEPLOYMENT.md 列出的環境、平台授權及資料。來源備份不等於正式資料備份。
