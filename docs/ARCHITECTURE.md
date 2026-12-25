# 系統架構

app/page.tsx、app/layout.tsx、app/globals.css 提供原型頁面，components/ui/ 與 hooks/ 支援介面。lib/simulation.ts 在瀏覽器使用規則與合成情境計算候診區間；它是原型演算法來源，不是訓練模型。

package.json、pnpm-lock.yaml 與 pnpm-workspace.yaml 描述依賴；vite.config.ts 使用 vinext、@openai/sites-vite-plugin 與 Cloudflare 插件。.openai/hosting.json 的 D1/R2 都是 null，沒有正式醫療資料庫 schema 或 API 排程可備份。

原始工作目錄的 medical-wait-time-platform-public/ 是另製的 mock distribution，personal-university-os/ 是獨立產品；兩者都未加入本 repo 的 main 或文件分支。工具 checkpoint tree 仍保留於本機 bundle／原 refs，不將它們發布為版本。

一般程式碼可移植；Sites 插件、Worker 執行設定、既有網址與平台授權需另做移轉。取得原始碼不會保留現有 Sites URL。
