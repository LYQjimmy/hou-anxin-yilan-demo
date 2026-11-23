> 2026-11-23 更新：Render Free／Neon Free 的獨立三端 Staging 已完成程式準備及本機 HTTPS／PostgreSQL 驗證，尚未建立雲端資源。以 [部署說明](../DEPLOY_STAGING.md) 與 [交接](handoffs/2026-11-23-render-neon-staging.md) 為最新依據。

> 2026-11-22 更新：三端本機版請使用根目錄 `PHASE3_LOCAL.md`，前端命令為 `npm.cmd run dev:local`，並另啟動 Python API。新 clone 不包含模型權重，需由所有者私下提供。下文保留早期純前端原型的設定紀錄。

# 本機環境

> 2026-10-16 後續驗證更新：[GitHub 新 clone 的實測結果與缺口](GITHUB-INTEGRATION.md)。下文的「本次未安裝／未建置／未推送」是來源準備階段紀錄；最新已執行項目以上述驗證文件為準。

需求以 package.json 為準：Node.js >=22.13.0，使用 pnpm-lock.yaml。不要在 personal-university-os/ 或 medical-wait-time-platform-public/ 執行以下根專案指令。

```sh
pnpm install --frozen-lockfile
pnpm dev
```

安裝前依當前 pnpm 版本審查原生依賴建置需求，不能為解決環境政策而繞過安全控制。

| 實際指令 | 用途 |
| --- | --- |
| pnpm dev | vinext dev |
| pnpm build | vinext build |
| pnpm start | wrangler dev --config dist/server/wrangler.json；先 build，這不是正式發布 |
| pnpm test | Node experimental-strip-types 執行 tests/simulation.test.mjs |
| pnpm lint | oxlint |
| pnpm format | oxfmt，會修改檔案，僅在所需範圍執行 |

不需要應用 API Key、帳號或 DB；保留既有 .env.example。Worker 本機預覽需允許 workerd 執行；受限環境可讀取來源與跑獲准的純邏輯測試，但不能宣稱已通過 Worker 整合。2026-10-16 在乾淨隔離來源以 Node.js 24.19.0 執行既有模擬測試，18 個 assertions 通過；未安裝依賴或驗證 build／Worker runtime。
