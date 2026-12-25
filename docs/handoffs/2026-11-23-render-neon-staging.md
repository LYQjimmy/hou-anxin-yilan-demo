# Render／Neon 三端 Staging 交接

日期：2026-11-23。基底 development/all @ ae4c450247437b8eab4554423f4312c141510f1c；分支 feature/render-neon-staging-20261123。本次沿用已準備的 81 檔更新，加上部署相容性模組與文件；不修改封存 Phase 1～4 來源、模型和研究結果。Phase 3 API 層及同一套三端 UI 按本次授權修改。

## 已實作／已測試

- React 三頁以 Vite 編成靜態前端，由 FastAPI 同源提供；原本本機／Sites 設定保留。
- PostgreSQL 沿用十張表、事件與重播；唯一 command ID、防重、版本檢查、原子交易、writer fencing、重啟恢復。原 SQLite 模式仍可運作。
- 固定 LightGBM／同前處理，單執行緒；Staging 不載入 Random Forest，原本模式保留兩模型。私密模型掛載逐檔雜湊驗證，不提供模型下載 API。
- HTTPS Host／Origin、Secure Cookie、角色驗證、權杖輪替、管理入口預設關閉、資源上限。
- 139 Python tests；前端原 18 斷言／24 組基準、21 契約斷言／6 個儀表板測試；TypeScript、原 build 與 Staging build。
- Edge 三端 12 組，A／B／C、真實 API 寫入、PostgreSQL TLS、前後預測、匯出重播；程序重啟後三場次狀態和三頁恢復一致。

完整本機證據位於原網站 outputs/staging-20261123（未提交，避免混入私密測試資料）。原工作區 WIP 和 private canonical AI 來源均保留。

## 尚未完成

Render／Neon 帳號連接、雲端資源建置、實際 Linux Docker image／512 MB 和 0.1 CPU 壓測、雲端冷啟動／公開 TLS／Neon 連線／限額驗收。沒有公開 Staging URL、正式部署或 main 合併。沒有實體平板測試或真實醫療驗證。SQLite 歷史資料不自動搬移；新 Staging 使用獨立合成資料。

接續依 DEPLOY_STAGING.md：先建立 Free 資源、秘密設定、管理關閉驗收，再由管理者開啟管理授權測試。不要以 PR／push 代替部署成功證據，不重新訓練，不將權杖寫入原始碼。
