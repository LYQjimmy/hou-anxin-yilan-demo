# 候安心：Render Free + Neon Free 三端 Staging

更新：2026-11-23（臺灣時間）。全部資料為合成資料。本文件只適用獨立 Staging，不取代既有公開 Sites 網站，也不自動合併 `main`。

## 目前結論

原有 81 個發布準備檔案的雜湊核對一致。已完成同源 React 建置、FastAPI Staging 邊界、PostgreSQL 儲存、私密模型封裝、基本管理授權與本機整合驗證。**Render／Neon 雲端資源尚未建立，沒有公開 Staging URL；不得把以下本機驗收當成雲端部署成功。**

Render Free 適合少量使用者的競賽測試展示，不能保證持續可用的正式醫療服務。官方明列 512 MB RAM、0.1 CPU、閒置 15 分鐘休眠、約一分鐘冷啟動、每工作區每月 750 免費執行小時；本機磁碟在重啟、休眠和重新部署後會遺失。使用外部 Neon 避免將 SQLite 放在短暫磁碟。[Render 免費限制](https://render.com/docs/free)、[運算規格](https://render.com/docs/compute-plans)

Neon 官方最新免費方案列出每專案 1 GB PostgreSQL、100 CU-hours／月、5 GB 對外傳輸、閒置 5 分鐘休眠。請核對建立資源當天的控制台；舊的 0.5 GB 文件快取不作為本次依據。超過免費額度會限制存取或寫入，不自動升級。[Neon 定價](https://neon.com/pricing)、[方案和限制](https://neon.com/docs/introduction/plans)

## 執行架構

```text
瀏覽器 HTTPS
    └── Render 單一 Python Web Service（Free；1 worker）
         ├── /、/hospital、/simulation：同一份 React 頁面靜態建置
         ├── /assets：公開 JS/CSS；不含模型或權杖
         ├── /api：FastAPI、授權、事件引擎及 LightGBM
         ├── /etc/secrets/houanxin-model.b64：私密模型掛載
         └── TLS verify-full → Neon 專用 Staging 資料庫
```

`staging/main.tsx` 重用原三頁，沒有第二套假資料或新模擬器。`vite.staging.config.ts` 將 API 設為 `/api`；目前 Staging 刻意只允許同源位址，避免跨站 Cookie／CORS。原本 `dev:local` 仍使用 `127.0.0.1:8765`；原 Sites 部署設定不變。

Python 正式開發來源仍為 `C:\Users\user\HouAnxin-AI`。私人 GitHub 的 `ai/` 是部署和版本保存副本，不能兩邊各自分歧開發。

## 相容性與資源實測

| 項目 | 已驗證結果／限制 |
| --- | --- |
| Python | 原 3.12.10 環境；既有 LightGBM 4.7.0、scikit-learn 1.9.1 等主版本保持不變 |
| Linux 套件 | 成功取得 38 個 CPython 3.12／Linux x86_64 wheels；版本與 SHA-256 鎖定在 `deploy/requirements-staging.lock` |
| 模型 | 同一 Phase 2 LightGBM、同一 `load_bundle`／`predict_bundle` 前處理；沒有重新訓練 |
| Staging 模型比較 | LightGBM + 原規則；Random Forest 明確回報 `disabled`，仍可在原本本機模式比較 |
| CPU | Python 1 worker、LightGBM／BLAS／OpenMP 1 thread；不需 GPU |
| Windows 完整 API | 三端操作後、套用單執行緒設定並重新啟動，工作集 183.79 MiB、Private Commit 142.36 MiB |
| Windows API 延遲 | 20 次本機 HTTPS 全院所查詢平均約 63.56 ms、P95 約 73.79 ms；是本機數據，不能外推 Render 0.1 CPU |
| 前端 | 靜態 JS 約 244 KB、CSS 約 227 KB；gzip 合計約 111.5 KB |
| 雲端待驗證 | Docker image 實際建置、Linux cgroup 峰值 RAM、0.1 CPU 延遲、Neon WAN／冷啟動、Render 健康檢查及重啟 |

本機曾使用未限制 BLAS 的程序測得約 853 MiB Private Commit，因此 Docker 明確限制所有數值執行緒。Windows 工作集並不等於 Linux cgroup 記憶體，仍需在 Render 量測；不可據此宣稱一定不會超過 512 MB。

展示限制：最多 12 個場次、同時只運行 1 場、每 5 秒推進／輪詢、最多 25,000 筆預測。達預測上限時停止時鐘並保留全部已提交資料；不偷偷刪除紀錄。這不是資料庫位元組的硬上限，仍需監控 Neon 使用量。休眠期間模擬時鐘不追趕牆鐘時間。

## PostgreSQL 與事件保存

沿用原十個資料表：`metadata`、`sessions`、`runs`、`events`、`patients`、`operations`、`commands`、`predictions`、`model_versions`、`auth_sessions`。不改 Phase 1 事件格式。

- 新 `PostgresStore` 使用 psycopg 3.3.9；單條長連線、autocommit，明確交易範圍。採 **direct endpoint**，不使用 Neon `-pooler` endpoint，避免 session 狀態／search_path 跨連線不一致。
- 專用 `houanxin_staging` schema，標記 `data_origin=synthetic`、`environment=staging`，拒絕不符資料庫。正式資料環境不受此程式支援。
- 原 SQLite placeholder 由轉接層處理；改用通用 `ON CONFLICT`。PostgreSQL 整數用 BIGINT、等待時間 DOUBLE PRECISION，保留唯一 event ID、run＋sequence、command ID、state version。
- 隊列、事件、預測與操作結果同交易提交。新程序取得 writer ID；舊程序讀寫立即失效，避免 rolling deploy 跑出兩個模擬時鐘。切換時可能短暫 503，不能宣稱零停機。
- 重啟沿用事件與手動操作重播，重建排程／亂數狀態並比對最終狀態；不以重新產生的資料覆蓋舊結果。
- 本次建立全新 Staging 資料，不會自動匯入既有 SQLite、歷史研究資料或 Cookie。既有 SQLite 保留原處。若需搬移舊展示歷史，尚需另外的逐表搬移工具、備份及重播一致性驗收。
- 斷線後不偷偷重連並使用舊記憶體狀態；健康檢查失敗，應由主機重啟、重新載入保存資料。Neon 超額停用時不可假造空資料。

## 模型與登入安全

模型沒有放入 Git、Docker image 或前端。`deploy/package-model.py` 只封裝三個既有檔案：`lightgbm.joblib`、`selection.json`、`feature-contract.json`，總封裝 273,736 bytes（base64 ZIP）。部署程式在載入 joblib 前，逐檔比對 source-controlled SHA-256 白名單，拒絕額外檔名、路徑穿越、超量或遭竄改的封裝。這是信任擁有者既有權重，不提供任意上傳模型功能。

Docker 採白名單 COPY／`.dockerignore`；Render 會把 secret files 也放到 build context，所以不能使用 `COPY . .`。執行帳號為 UID 10001／GID 1000，以讀取 Render runtime secret mount，建置過程不讀秘密。[Render Docker secrets](https://render.com/docs/docker-secrets)

管理與模擬角色使用兩組不同隨機權杖，從 Render server environment 讀取，不出現在前端。登入後為 HttpOnly、Secure、SameSite=Strict Cookie；DB 僅保存 Cookie 雜湊。權杖輪替會使該角色舊 Cookie 失效，場次擁有權保持。所有寫入仍須後端角色驗證、可信任 Origin、自訂操作標頭、合法狀態版本與指令 ID。登入有嘗試次數限制；此展示版仍是兩種共用角色，尚非多人帳號／MFA 系統。

Staging 僅接受設定的 HTTPS Host；Origin 來源從伺服器設定決定，不能由前端切成正式環境。Render 的 TLS ingress 後使用 HTTPS forwarding；其標頭不能代替管理授權。健康檢查可經內部 HTTP probe，但只提供無秘密的健康資訊。

`HOUANXIN_ENABLE_MANAGEMENT=false` 是部署預設；此時登入、醫院和模擬 API 都拒絕使用。只有完成下列驗收並由管理者明確設定 `true` 後，管理員才能登入。不得停用後端權限來展示功能。

## 免費 Staging 部署步驟

1. 連接 Render 與 Neon 帳號；先確認是 **Free** 方案與使用額度。建立新 Neon 專案，例如 `houanxin-staging`，不得指向既有正式資料庫。選擇接近 Render Singapore 的可用區域；若免費帳號沒有該區域，兩邊一起選同區，不自動升級。
2. Neon 建立專用資料庫與角色。只把這個測試專案的 direct connection string 提供給 Render；使用 `sslmode=verify-full`。容器的 `PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt` 驗證資料庫 CA 與主機名稱。不要把 DSN 放到聊天、Git、前端或截圖。
3. Render 連接私人 `LYQjimmy/hou-anxin-yilan-demo`，限定此 repository 的存取。選 `feature/render-neon-staging-20261123`，不選 `main`。用 `render.staging.yaml` 建立 Blueprint；若控制台不支援自訂 Blueprint 路徑，建立 Docker Web Service 並逐項套用此檔。方案必須顯示 **Free $0**。
4. Dockerfile `deploy/Dockerfile.staging`、build context `.`、health check `/api/health`。停用自動部署；不設定既有公開網域，不改原 Sites 專案。網站使用新的 `onrender.com` URL。
5. 設定秘密環境變數 `DATABASE_URL`、`HOUANXIN_HOSPITAL_TOKEN`、`HOUANXIN_SIMULATION_TOKEN`。一般設定為 `HOUANXIN_ENV=staging`、`HOUANXIN_ENABLE_MANAGEMENT=false`。預設同源來自 Render 自己提供的 `RENDER_EXTERNAL_URL`；自訂網域時才設定 `HOUANXIN_PUBLIC_ORIGIN=https://完整主機名`，不可含路徑。
6. 在 Render 的 Secret Files 新增 `houanxin-model.b64`，內容是下方指令建立的私密檔案，runtime 路徑 `/etc/secrets/houanxin-model.b64`。不要提交該檔或用公開下載網址。然後執行一次手動 deploy。
7. **維持管理入口關閉**，確認健康檢查、LightGBM loaded、三路由、HTTPS、Host／Origin 拒絕、匿名寫入拒絕、模型下載 404、秘密未出現在 JS／log；觀察實際 RAM 和啟動時間。
8. 通過後才由管理者設定 `HOUANXIN_ENABLE_MANAGEMENT=true`、重新部署，登入測試合成資料。確認未登入、錯誤角色、錯誤 Origin 仍不能寫入，並完成下方三端驗收。此變更不需要修改前端或重訓。
9. 每次更新固定到經驗證的 commit；手動部署分支，不自動合併 main。若檢查失敗，保留管理入口關閉；先匯出資料，再回到前一已驗證版本／停用 Staging，不改既有公開網站。

## Windows 11 PowerShell 指令

既有本機網站與 SQLite 啟動方式仍見 `PHASE3_LOCAL.md`；這一節是新 Staging 的準備指令。每段都指定工作目錄。

```powershell
# 前端原始工作區
Set-Location -LiteralPath 'C:\Users\user\Documents\ChatGPT\中華電信智慧創新應用大賽'
npm.cmd run typecheck:local
npm.cmd test
npm.cmd run test:local
npm.cmd run build:staging
```

```powershell
# Python 原始來源；原 Phase 1～4 依賴不改版
Set-Location -LiteralPath 'C:\Users\user\HouAnxin-AI'
& '.\.venv\phase3\Scripts\python.exe' -X utf8 -B -m unittest discover -s tests -q
# 沒有 HOUANXIN_TEST_POSTGRES_URL 時四個 PG 測試會明確 skipped，不能當作 PG 通過。
# PostgreSQL 測試只接受 loopback 測試伺服器，建立並清除自己的隨機 test schema。
```

```powershell
# 私密模型封裝；輸出目錄已被 Git 忽略，不會覆寫已存在的檔案
Set-Location -LiteralPath 'C:\Users\user\Documents\ChatGPT\中華電信智慧創新應用大賽'
& 'C:\Users\user\HouAnxin-AI\.venv\phase3\Scripts\python.exe' -B '.\deploy\package-model.py' `
  --model-dir 'C:\Users\user\HouAnxin-AI\models\phase2-study-20261107' `
  --manifest 'C:\Users\user\HouAnxin-AI\houanxin\phase3\model_manifest.json' `
  --output '.\private\houanxin-model.b64'
Get-Content -Raw -LiteralPath '.\private\houanxin-model.b64' | Set-Clipboard
# 在 Render Secret Files 貼上；不要貼到聊天。貼完用 Set-Clipboard -Value '' 清除。
```

```powershell
# 產生一組 64 字元密碼到剪貼簿，不印在終端；分別執行兩次供兩個角色使用
Set-Location -LiteralPath 'C:\Users\user\HouAnxin-AI'
& '.\.venv\phase3\Scripts\python.exe' -c 'import secrets; print(secrets.token_urlsafe(48))' | Set-Clipboard
# 分別貼入 Render 的 HOUANXIN_HOSPITAL_TOKEN、HOUANXIN_SIMULATION_TOKEN；貼完清除剪貼簿。
```

```powershell
# 有 Docker Desktop 的電腦可自行驗證完整 Linux image；本次 Windows 未安裝 Docker，未執行這一步
Set-Location -LiteralPath 'C:\Users\user\Documents\GitHub\hou-anxin-yilan-demo'
git switch feature/render-neon-staging-20261123
docker build -f deploy/Dockerfile.staging -t houanxin-staging:local .
```

不要把範例中的秘密改成原始碼常數；也不要在原本有 WIP 的 checkout 執行切換／清除指令。`deploy/requirements-staging.lock` 是 Linux wheel hash lock，不適用 Windows pip 安裝；Windows 保留原環境，另安裝 psycopg 固定版即可。

## 驗收流程

1. 患者端選雲杉家庭診所／Scenario A，查 042，記錄 state version、模型版本及等待分鐘。
2. 醫院角色登入 `/hospital`，報到 043、叫下一號。患者頁在約 5 秒輪詢後取得同一叫號／版本。
3. 模擬角色登入 `/simulation`，對同場次注入醫師暫停，確認 API 寫入事件、LightGBM 再推論，患者頁與預測比較卡一致。
4. 過號、回補、優先插號；非法狀態和舊版本重送回 409，合法同 command ID 重送回既有結果，不重複叫號。
5. 傳輸延遲時停止有效預測；收件後恢復。未叫號者不展示未來真值，只有已觀測結果納入 MAE。
6. B 展示延遲開診與提前結束；C 展示倍速、暫停／恢復。重設 A 不改 B、C。
7. 匯出、重播；重新整理。重啟 Render 服務後比對三場次的 run ID、state version、患者與預測。確認原有紀錄仍在 Neon，並重新確認管理權限。
8. 關閉頁面並等待閒置休眠後再次訪問，記錄真實冷啟動時間及失敗率。至少做 30 分鐘三頁同開的觀測，確認記憶體峰值有餘裕、不發生 OOM、API 期限內回應。這些雲端項目本次尚未執行。

本次本機已完成：原 Python 125 項＋新增 14 項、前端原測試與 24 組規則基準、TypeScript、原 vinext build 與 Staging build、12 組 Edge 三端流程、3 場次實際程序重啟及頁面還原。瀏覽器驗證用自簽測試 TLS、PostgreSQL `verify-full`；不等於驗證 Render 的公開憑證或 Neon 網路。測試只用合成資料。

## 費用與免費替代方案

目標主機／資料庫月費為 **US$0，前提是維持 Free 並在額度內**。沒有購買 API、域名、GPU 或磁碟。本設定沒有建立付費資源、升級方案或付費備援。

Render 的免費 compute 並不代表所有超額使用都免費：若帳號已有付款方式，超額對外傳輸／build minutes 可能計費；沒有付款方式時會停用或暫停新建置。要符合本案「不付費」，應使用未加入付款方式的 Free 工作區，或先確認帳號能設定涵蓋相關用量的零支出限制；未確認前不建立服務。build spend limit 不能當作所有流量的通用保證。[官方超額規則](https://render.com/docs/free)

本機全院所 API 回應約 106 KB；三頁每 5 秒輪詢，未壓縮流量粗估約 229 MB／小時，還不含 Neon 查詢和重複登入／實驗操作。實際以兩個控制台用量為準，展示結束應暫停模擬並關閉頁面；不以定時 ping 規避免費休眠。

若 Render 的實際記憶體／CPU 或可用性不達標：

- 優先保留本機三端展示，成本不增加；這已有完整操作驗證，仍需筆電開機。
- 可再評估 Oracle Always Free VM＋Neon。現行官方列出 AMD Micro 1 GB，或 ARM A1 合計 2 OCPU／12 GB；要選標示 Always Free 的資源。可用容量和閒置回收有限制，ARM 需重新驗證 wheel 與相同模型推論，不能直接套用本次 x86_64 lock。本次未建立或測試 Oracle 資源。[Oracle Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
- 不將 Hugging Face 的 CPU Basic「每小時免費」直接當作本案免費替代：目前官方同頁註明建立 Docker／Gradio compute Space 需要付費方案，不符合本次限制。[Spaces 現行規則](https://huggingface.co/docs/hub/spaces-overview)

無論選哪個免費平台，都沒有完成真實醫療場域驗證或 ±3 分鐘保證。原 Phase 2／Phase 4 研究權重與結果維持封存。
