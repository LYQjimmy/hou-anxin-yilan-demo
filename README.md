# 候安心：醫療候診資訊原型

本專案展示合成院所、查詢與規則型候診時間區間；並未接真實醫院 API、訓練 AI 模型或完成臨床預測驗證。原產品名稱保留「候安心」。

React／TypeScript 前端由 vinext 與 Worker 提供，核心模擬在 lib/simulation.ts。

GitHub 目標：[LYQjimmy/hou-anxin-yilan-demo](https://github.com/LYQjimmy/hou-anxin-yilan-demo)，Private。main 保留原始提交 739b624a84b442356c7248ac0afb57a35550c6e1 及其七個 commits；文件在 feature/cross-tool-docs 分支供 PR 審查，上傳實際狀態請核對 GitHub refs。GitHub 保存原始碼，不代表網站已重新發布。

2026-10-16 在隔離副本以 Node.js 24.19.0 執行 `node --experimental-strip-types tests/simulation.test.mjs`：18 個 assertions 通過。依賴安裝、build、Worker runtime 與正式服務未重新驗證。

原始工作目錄另有未提交設定、mock Demo 與獨立 Personal University OS；這些不在本 repo 的 main 或文件分支。未提交 .gitignore、.oxlintrc.json、tsconfig.json 及 .env.example 僅保留本機備份，未暗中套用。

[架構](docs/ARCHITECTURE.md) · [設定](docs/SETUP.md) · [部署／還原](docs/DEPLOYMENT.md) · [協作](CONTRIBUTING.md) · [Git 工作流程](docs/WORKFLOW.md) · [整合驗證](docs/INTEGRATION-STATUS.md)

## GitHub 整合後的實際驗證

2026-10-16 的 GitHub 新 clone、安裝、測試、建置結果與未通過項目，見 [GitHub 整合驗證](docs/GITHUB-INTEGRATION.md)。先前來源準備與歷史階段報告保留原日期語境；不能以舊紀錄代替這次驗證。外部 AI 工具接續與正式部署仍待另外驗證。

## 跨工具交接紀錄

接手順序、分支與重大修改紀錄見 [docs/AI-HANDOFF.md](docs/AI-HANDOFF.md)。本輪文件只在獨立本機分支準備，尚未commit/push；各工具須獨立授權，不能假設已連接。
