# 候安心 HouAnxin

智慧候診時間預測與門診流程模擬平台。本儲存庫維持 **Private**；包含患者端、醫院管理端、模擬控制中心，以及 Python 模擬／模型整合來源。

**所有展示資料均為合成資料，尚未經真實醫療場域驗證。預測沒有 ±3 分鐘保證。**

## 目前已實作

- `/`：院所與場次選擇、掛號查詢、目前叫號、有效候診隊列、AI 預估與事件通知。
- `/hospital`：報到、叫號、過號、回補、取消、開始／結束看診與門診暫停／恢復。
- `/simulation`：後端時鐘、1／5／10 倍速、單步、A／B／C 情境、十種事件、前後預測比較、重播及匯出。
- Python 離散事件引擎、合成資料、事件重播、SQLite 共享狀態、FastAPI 角色驗證與狀態版本保護。
- Phase 2 LightGBM 為本機主要模型，Random Forest 與原規則保留比較；Phase 4 研究來源亦保存，但沒有自動替換已整合模型。

## 來源與私人資料

| 路徑 | 用途 |
| --- | --- |
| `app/`、`components/phase3/`、`lib/phase3-api.ts` | 同一個 React／TypeScript 網站的三個頁面與 API client |
| `lib/simulation.ts` | 保留的原規則式歷史基準 |
| `ai/houanxin/` | 正式 AI 工作目錄的來源同步副本，包含 Phase 1～4 模組 |
| `ai/tests/`、`tests/` | Python 與前端測試；fixtures 為小型合成規則基準 |
| `ai/requirements-phase2.txt`、`ai/requirements-phase3.txt` | 數值套件與 API 依賴 |
| `PHASE3_LOCAL.md` | 既有 Windows 工作區啟動、管理登入及展示流程 |
| `docs/handoffs/2026-11-22-phase3-dashboard-sync.md` | 本次同步範圍、驗收與部署限制 |

本機目前仍以 `C:\Users\user\HouAnxin-AI` 為 AI 開發與執行來源。`ai/` 是其版本化來源備份；請勿同時在兩份來源分歧開發。其他獨立產品與公開作品集候選版未混入本次同步。

模型權重、訓練資料、研究結果、SQLite、權杖、`.env`、虛擬環境及完整實驗匯出均不提交。新 clone 不會自帶已訓練模型；需由所有者私下提供既有 Phase 2 模型，不能把沒有模型的環境宣稱為完整 AI 驗收環境。

## 本機執行

在既有 Windows 電腦上依 `PHASE3_LOCAL.md` 啟動 Python API，再於網站根目錄執行：

```powershell
npm.cmd run dev:local
```

網址為 `http://127.0.0.1:4300/`、`/hospital`、`/simulation`，API 為 `http://127.0.0.1:8765/api`。管理權杖由 Python 首次啟動產生，必須使用對應角色登入；前端未硬編碼權杖。

不同電腦需自行建立 Python 3.12 環境，安裝數值及 API 套件，並私下放置已訓練模型於所選 AI 根目錄的 `models/phase2-study-20261107`。不要把本機 `credentials.json` 或資料庫從別人的環境複製到 Git。

## 驗證紀錄

2026-11-20 在來源工作區完成：Python 125 項測試；原前端 18 個斷言與 24 組固定基準；Phase 3 契約 21 個斷言；新管理介面 6 項測試；TypeScript；正式 build；Edge 12 組三端操作及三場次程序重啟恢復。這些是來源工作區結果，不是 GitHub CI 或新 clone 的驗收宣稱。

```powershell
npm.cmd run typecheck:local
node --experimental-strip-types tests/simulation.test.mjs
npm.cmd run test:local
node node_modules/vinext/dist/cli.js build
```

Python 測試需在具備原數值套件及模型的 AI 環境中執行 `python -m unittest discover -s tests -q`。

## Render／Neon Staging 準備（2026-11-23）

最新 feature 分支新增同源靜態 React、FastAPI HTTPS／權限邊界、PostgreSQL 交易與重啟恢復、固定模型安全掛載及免費資源限制。完整步驟、PowerShell 指令、費用條件與驗收見 [DEPLOY_STAGING.md](DEPLOY_STAGING.md)。

原 Python 125 項加新增 14 項共 139 項通過；真實本機 PostgreSQL／HTTPS 下完成 12 組 Edge 三端操作和三場次程序重啟還原。前端原測試、TypeScript、vinext 與獨立 Staging build 通過。這是 Windows 本機驗收；Render 容器、Neon WAN、雲端冷啟動與 512 MB 限制仍待實測。

Render／Neon 雲端資源尚未建立。管理端預設關閉，只有環境確認後才設定 HOUANXIN_ENABLE_MANAGEMENT=true。維持原 Sites 網站、main 與公開候選版，不含秘密、模型權重、資料庫、訓練資料或封存研究結果。

協作規範：[AGENTS.md](AGENTS.md)、[CONTRIBUTING.md](CONTRIBUTING.md)、[docs/WORKFLOW.md](docs/WORKFLOW.md)。舊文件保留原日期語境；部署準備不等於正式上線。
