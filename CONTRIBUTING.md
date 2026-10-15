# 候安心原型協作規範

## 共通流程

先讀 README、docs/ARCHITECTURE.md、docs/SETUP.md 及專案既有規範；依本規範開獨立 feature/*、fix/* 或 ai-test/* 分支。小專案不必建立 development。先查工作目錄與 remote，保留別人的未提交修改。

提交前檢查 diff、相符測試、素材權利及敏感資料。摘要須列出實際執行的指令、結果與未驗證項目。由使用者確認後才 commit/push，經 PR 審查再合併；不得 force push、直接改正式資料庫或自行部署。每款 AI、編輯器及 CI 都需各自取得合法 GitHub 權限。

## 專案要求

模擬資料與真實資料必須清楚區分；規則測試通過不能宣稱 AI 或醫療準確率。保留公眾查詢流程，不加入管理者或私人核心說明到網站使用者介面。

原始工作目錄有未提交設定與其他開發產物；本 repo 基於已核對 SHA-256 的 Git bundle 建立隔離副本，main 保留原七個 commits。禁止把原始目錄整根加入、重新 git init 或重寫歷史；原工作目錄與 Sites remote 保留。未提交設定僅在本機備份，不暗中套用。

修改 simulation.ts 必須跑對應模擬測試並檢查 UI 空狀態、錯誤與查詢更新；不要連真實病患資料做測試。
