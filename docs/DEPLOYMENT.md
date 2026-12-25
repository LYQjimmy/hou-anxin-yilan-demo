> 2026-11-23 更新：Render Free／Neon Free 的獨立三端 Staging 已完成程式準備及本機 HTTPS／PostgreSQL 驗證，尚未建立雲端資源。以 [部署說明](../DEPLOY_STAGING.md) 與 [交接](handoffs/2026-11-23-render-neon-staging.md) 為最新依據。

> 2026-11-22 更新：最新三端仍依賴本機 Python API；完整正式發布需要可執行 Python／LightGBM 且可保存資料的後端託管位置。本次 GitHub 同步不代表正式部署成功，詳見 [交接紀錄](handoffs/2026-11-22-phase3-dashboard-sync.md)。下文保留既有 Sites 原型的部署基準。

# 部署與還原

> 2026-10-16 後續驗證更新：[GitHub 新 clone 的實測結果與缺口](GITHUB-INTEGRATION.md)。下文的「本次未安裝／未建置／未推送」是來源準備階段紀錄；最新已執行項目以上述驗證文件為準。

目前沿用既有 Sites 專案，不建立替代正式站。盤點基準：Sites v6、HEAD 739b624a84b442356c7248ac0afb57a35550c6e1，七個本地 commits；本機設定的未提交修改不屬該正式版本。

已核對本機 bundle 並在隔離副本保留原 main 七個 commits 與工具 tree refs；原工作目錄的未提交差異另存本機備份，未套用到本 repo。其他 nested 產品不加入本 repo。不得重新初始化原 repo，也不得重寫既有 Sites/GitHub 歷史。一般 Git 備份與還原程序見 [Git 工作流程與備份](WORKFLOW.md)。

還原原型需來源、pnpm-lock.yaml、合成情境、測試、靜態資產、Sites 專案識別與經授權的發布帳號。此原型無正式 DB 或真實醫療 API，因此不存在已驗證的病患資料還原能力。

若未來換到 Cloudflare Workers 或自有伺服器，需在獨立環境重建 vinext/Worker 與替換 Sites 插件整合，完成 UI／模擬／HTTP 驗證後再擬切換；網域與平台 URL 分開處理。這只是遷移方案，未實施。
