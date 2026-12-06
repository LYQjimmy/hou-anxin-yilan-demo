# P0 同源公開展示部署

此目錄是部署轉接層，沿用 `C:\Users\user\HouAnxin-AI` 的事件、狀態、資料庫與 Phase 2 模型，不重建模擬器或重訓。所有展示資料為合成資料，尚未經真實醫療場域驗證。

## 最新狀態（2026-12-06，臺北）

原網址已發布三端 v7；公開三端基本流程 9 項、擴充功能 11 組、安全 23 項通過。最新版本、證據、限制與還原程序見 [正式交付紀錄](RELEASE_20261206.md)。以下 2026-12-01 段落保留為歷史，不再代表目前狀態；Render／Neon 已運作，連接器已可用，不需重建雲端服務。

新增公開驗收：`public_functional.mjs`、`public_security.mjs`（`--after-restart` 比對三場次恢復結果）。所有寫入測試只操作既有三個合成場次，不能並行執行；安全測試最多 31 次無效操作用於確認每分鐘限額。

包裝前排除 `dist/server/.wrangler` runtime 快取。Render 既有 `PGSSLCERT`、`PGSSLKEY`、`PGSSLCRL` 設為 `/tmp/houanxin-private/` 路徑，避免非 root libpq 存取 `/root/.postgresql`；`sslmode=verify-full` 保持啟用。

## 歷史狀態（2026-12-01，臺北）

- 原 Sites v6 仍在線；新版尚未發佈。還原點與檢查結果在 `outputs/p0-sites-20261130/`。
- 已建立 Render Free 服務 `houanxin-ai-demo` 和 Neon Free 專案。匿名 Headless 健康檢查仍收到 Render 喚醒頁（503），不能視為 AI 已上線。
- 雲端目前使用較早、管理功能關閉的 bootstrap。此目錄最新的受限展示 adapter 尚未更新到 Render。
- 既有 Python：139 項，135 通過、4 項獨立 PostgreSQL 測試因未提供測試連線而跳過。
- 新增 Python：12 項通過；gateway：10 項通過；既有前端測試與 TypeScript 通過；Sites Worker 和三端正式建置通過。修正 Cloudflare 不支援 redirect:error，改為 manual 並明確拒絕 3xx。
- 本機 Headless 已驗證三頁開啟、Worker 連至真 LightGBM、醫院叫號更新共享狀態、醫師暫停觸發新模型預測。患者頁等待「門診暫停」文字逾時，尚待診斷實際畫面與選取場次；未宣稱完整三端或手機驗收通過。紀錄：outputs/p0-sites-20261130/local-browser-acceptance.json。
- Neon/Render 公開環境整合驗收尚未完成，不可以本機結果替代。最新私有封裝 36 檔，SHA256 d34241c8a40fa7344c0bb2ea859e94b9ccaffe4224244b114ab712eabb3de634，尚未上傳至 Render。

## 安全與資料路徑

瀏覽器 `/api` → Sites Worker → 固定 HTTPS Render origin → 既有 FastAPI → Neon PostgreSQL。

Worker 私有環境變數為 `HOUANXIN_BACKEND_ORIGIN`、`HOUANXIN_PUBLIC_ORIGIN`、`HOUANXIN_HOSPITAL_TOKEN`、`HOUANXIN_SIMULATION_TOKEN`。權杖不可放入前端建置、Git 或回覆。Sites 使用簽章、HttpOnly、SameSite=Strict、Secure 的一小時展示 cookie；不向瀏覽器發放後端角色權杖。

Render 除原有角色驗證，再驗證 gateway HMAC，只允許三個合成場次：`demo-green-field`、`demo-peace-united`、`demo-morning-light`。禁止任意建立場次、登入與完整內部原始狀態匯出；匯出僅包含已收到事件及已觀測分析。操作額度儲存在同一隔離資料庫的 `reviewer_limits`，每分鐘 30 次、每日 1000 次、每日 20 次重設，並限制場次重設次數。

公開訪客共用這三個場次，不適合多人同時獨立實驗。原 API 版本檢查會拒絕衝突操作。此次不擴充為正式醫療服務或患者身分驗證。

## 檔案

- `public-gateway.ts`：同源代理、受限展示 cookie、CSRF、路由與回應篩選。
- `reviewer_boundary.py`：伺服器端額外授權、場次範圍及持久化額度。
- `public_entry.py`：載入現有固定模型並套用額外邊界。
- `houanxin_bootstrap.py`：私有來源及模型封裝模板、雜湊校驗、鎖定套件、非 root 執行。
- `prepare_private.py`：產生私有 payload；生成檔只放 ignored outputs/private，既有權杖不會重建。
- `prepare_site.py`：只將前端和代理複製到原 Sites 的獨立工作副本。
- `test_*.py`、`test_gateway.mjs`：可重跑的安全及相容性測試。
- `serve_acceptance.py`：僅 loopback、獨立合成資料的真模型驗收 API。
- `check_public.mjs`：普通匿名 Headless 檢查；不繞過驗證或複製登入資料。

## 歷史部署交接（已由 2026-12-06 交付紀錄取代）

1. 先檢查 Render 原有服務的最新 runtime log，確認啟動、記憶體、Neon TLS 與 health check。不要重建另一個服務。
2. Render/Neon API 連接器尚未可用；若桌面鎖定，需要完成連接器授權，或解鎖後使用已登入的主控台。不可讀取瀏覽器 cookie 來冒充 API 授權。
3. 用 `prepare_private.py` 重新封裝已驗證的 adapter，只更新原服務的 `houanxin_bootstrap.py` secret file；保留既有資料庫和兩個角色權杖。
4. 驗證真 LightGBM、Neon 保存/重啟恢復與受限操作，再設定 Sites 私有環境變數，透過 Sites 官方 source helper 保存並部署到原 project。不要操作 GitHub。
5. 匿名桌面及手機驗證三端事件、AI 重新推論、同步、重新整理和資料持久化後才宣告完成。

Render 免費服務會休眠且無持久磁碟；此 bootstrap 會在啟動時安裝鎖定 wheel，冷啟動需要額外時間。實際 512 MB 記憶體、啟動時間與免費額度仍須量測。不得購買方案或宣稱可保證 ±3 分鐘。

參考：[Render Free](https://render.com/docs/free)、[Existing Image](https://render.com/docs/deploying-an-image)、[Secret Files](https://render.com/docs/docker-secrets)、[Neon plans](https://neon.com/docs/introduction/plans)。
