# 候安心 HouAnXin

> 讓候診時間看得見，讓等待多一點掌握。

**AI 智慧候診時間預測與門診流程模擬平台**｜以機器學習、即時門診事件與三端整合，協助患者掌握候診進度，並支援醫療行政流程與突發情境的模擬研究。

[線上體驗](https://hou-anxin-yilan-demo.jimmy484002.chatgpt.site/) · [醫院管理](https://hou-anxin-yilan-demo.jimmy484002.chatgpt.site/hospital) · [模擬控制中心](https://hou-anxin-yilan-demo.jimmy484002.chatgpt.site/simulation) · [三端整合原始碼](https://github.com/LYQjimmy/hou-anxin-yilan-demo/tree/codex/public-release-20261206)

> **展示版聲明：** 本平台目前只使用合成門診資料，尚未接入真實院所或經過臨床場域驗證。所有預估均供研究及展示，不保證誤差在 ±3 分鐘內，也不提供醫療診斷、分流或急迫程度判定。

## 1. 專案背景

一般門診叫號多以號碼呈現進度，但號碼差距未必等於實際等待時間。患者過號回補、看診時間差異、醫師臨時暫停及優先插號，都可能使固定估算失準。患者因此難以安排時間，院方也需要處理候診資訊的不確定性。

候安心希望將單純的叫號資訊轉化為可隨門診狀態更新的等待時間預估，透過資料模擬及可重現的事件機制探索更具彈性的候診管理方式。它不是取代醫護人員決策的工具，而是候診資訊輔助平台。

## 2. 三端功能

| 使用介面 | 主要功能 |
| --- | --- |
| [患者端](https://hou-anxin-yilan-demo.jimmy484002.chatgpt.site/) | 查詢模擬院所、掛號號碼、目前叫號、有效候診人數、AI 預估與事件通知 |
| [醫院管理端](https://hou-anxin-yilan-demo.jimmy484002.chatgpt.site/hospital) | 報到、叫號、開始／結束看診、過號回補、取消及暫停／恢復 |
| [模擬控制中心](https://hou-anxin-yilan-demo.jimmy484002.chatgpt.site/simulation) | 控制模擬時間、切換門診情境、注入突發事件、比較 AI 預測、事件重播及資料匯出 |

三端共用後端門診狀態。管理操作或模擬事件會觸發相關預測更新，患者端隨後同步顯示，不是三套獨立的靜態展示畫面。

### 建議展示流程

1. 開啟三個介面，選擇相同的合成院所與場次。
2. 患者端查詢掛號號碼 `042`，醫院端執行叫號。
3. 在模擬中心注入「醫師臨時離開」，觀察事件前後的 AI 預估與患者端同步。
4. 恢復看診，操作過號回補或優先插號，再查看事件重播與匯出。

公開展示場次由訪客共用，操作有權限與頻率限制；若後端休眠，首次開啟可能需要等待喚醒。請勿輸入真實病患資料。

## 3. 系統架構

```mermaid
flowchart TD
    A["患者端"] --> G["同源 API 展示代理"]
    B["醫院管理端"] --> G
    C["模擬控制中心"] --> G
    G --> F["FastAPI：狀態驗證與權限"]
    F <--> E["離散事件引擎與隊列管理"]
    E --> P["當時可見特徵"]
    P --> M["LightGBM 候診時間預測"]
    M --> F
    F <--> D[("PostgreSQL / Neon")]
```

| 模組 | 技術 |
| --- | --- |
| 前端 | React、TypeScript、Vite／vinext |
| API 與模擬引擎 | Python 3.12、FastAPI |
| AI | LightGBM、Random Forest、scikit-learn |
| 資料儲存 | 本機 SQLite；公開展示使用 Neon PostgreSQL |
| 網站與後端部署 | ChatGPT Sites、Cloudflare Worker、Render |

### 核心設計

- **事件驅動：** 使用獨立模擬時鐘與事件排程，支援延遲開診、暫停恢復、過號回補、優先插號、大量報到、傳輸延遲等情境。
- **動態預測：** 使用有效候診人數、前方人數、近期服務時間、歷史服務時間、診間負載及已知醫師狀態等特徵，預估下一次叫號前的剩餘時間。
- **避免資料洩漏：** 模型只能使用預測當時已收到的事件；模擬服務真值獨立產生。取消或未觀測的結果不當作有效訓練標籤。
- **共享狀態與可追溯性：** 透過事件紀錄、狀態版本、交易與重複操作防護，支援跨端同步與重啟恢復。

## 4. AI 模型與實驗結果

Phase 2 比較原規則式估算、Random Forest 與 LightGBM。既有合成研究交付紀錄包含 **360 場模擬門診、14,245 次合成就診、243,371 列快照**，其中 60 場為獨立情境測試。快照數不等於患者人數。

以下為主測試集的每次就診等權重結果，單位為分鐘（命中比例除外）：

| 方法 | MAE ↓ | RMSE ↓ | 誤差 ±3 分鐘內 ↑ | 誤差 ±5 分鐘內 ↑ |
| --- | ---: | ---: | ---: | ---: |
| 原規則 | 10.31 | 16.03 | 25.1% | 38.4% |
| Random Forest | 5.45 | 8.25 | 46.1% | 63.0% |
| LightGBM | **5.08** | **7.86** | **49.8%** | **66.6%** |

LightGBM 相較原規則的主測試 MAE 降低約 **50.7%**。但在獨立情境測試中，原規則、Random Forest 與 LightGBM 的 MAE 分別為 20.14、13.87、14.05 分鐘，顯示分布轉移仍是重要挑戰。

研究以日期及完整場次切分訓練、驗證與測試資料，並維持相同的輸入快照與真值進行模型比較。上述數字來自合成研究，不代表真實醫院的預測準確度。

**目前線上部署使用 Phase 2 LightGBM。** Phase 4 另行研究擴充特徵、外部情境及預測區間校準，尚未替換公開模型。

研究方法：[Phase 1 模擬引擎](https://github.com/LYQjimmy/hou-anxin-yilan-demo/blob/codex/public-release-20261206/ai/README.md) · [Phase 2 模型研究](https://github.com/LYQjimmy/hou-anxin-yilan-demo/blob/codex/public-release-20261206/ai/PHASE2.md) · [Phase 4 研究流程](https://github.com/LYQjimmy/hou-anxin-yilan-demo/blob/codex/public-release-20261206/ai/PHASE4.md)

## 5. 資料保護與安全

目前展示資料全部為合成資料，公開訪客只能操作指定展示場次。後端實作角色及場次驗證、操作限額、狀態版本與重複操作防護；公開部署使用 HTTPS 及受限的同源代理。模型權重、管理權杖、資料庫憑證及完整訓練資料不列入版本化來源。

未來若與醫院合作，規劃於院內部署 Edge Agent，讓患者及醫師的姓名、身分證字號等直接識別欄位留在院內，只傳送預測必要的最小化資料。即使移除直接識別資訊，仍須評估間接識別風險、存取權限、資料保存與法規遵循；**這是待驗證的院內整合方案，不是目前已部署的個資去識別服務。**

## 6. 本機開發

目前 `main` 保存早期原型；三端整合與 v7 發布來源位於 [`codex/public-release-20261206`](https://github.com/LYQjimmy/hou-anxin-yilan-demo/tree/codex/public-release-20261206)。請切換到該分支再依對應文件操作。

```bash
git clone https://github.com/LYQjimmy/hou-anxin-yilan-demo.git
cd hou-anxin-yilan-demo
git switch codex/public-release-20261206
pnpm install --frozen-lockfile
```

前端需 Node.js ≥ 22.13.0；後端需 Python 3.12 及對應相依套件。完整 AI 本機環境須另行取得可信的 Phase 2 模型，不能僅靠 clone 直接取得既有訓練權重。

依 [本機三端操作指南](https://github.com/LYQjimmy/hou-anxin-yilan-demo/blob/codex/public-release-20261206/PHASE3_LOCAL.md) 啟動 Python API（預設 `127.0.0.1:8765`），再於網站根目錄執行：

```bash
pnpm run dev:local
```

前端位址：`http://127.0.0.1:4300/`。前端基本檢查可執行 `pnpm run typecheck:local`、`pnpm test`、`pnpm run test:local`；後端測試與模型設定詳見本機操作文件。原始文件包含開發者既有 Windows 環境路徑，新環境請自行調整，不應提交本機憑證。

## 7. 開發進度與後續規劃

| 階段 | 狀態 |
| --- | --- |
| Phase 1｜離散事件模擬、合成資料與事件重播 | 已完成 |
| Phase 2｜模型訓練與比較研究 | 已完成 |
| Phase 3｜患者、醫院、模擬中心三端整合 | 已完成 |
| Phase 4｜擴充模型與可靠性研究 | 研究成果已保存，未部署至展示版 |
| 公開三端展示 v7 | 2026-12-06 已發布並完成當日驗收 |
| 真實院所 Edge Agent 串接、場域資料驗證 | 待規劃與合作驗證 |

2026-12-06 發布驗收紀錄顯示公開三端基本流程 9 項、擴充功能 11 組、安全檢查 23 項通過，且 Render 重啟後三個模擬場次的狀態與預測保持一致。這是當日展示環境驗收，不是持續可用性、臨床準確度或完整資安保證。

後續優先方向為真實院所合作、合規的資料最小化串接、跨院所模型驗證及預測不確定性評估。公開展示使用免費雲端服務，存在休眠、操作限制與多人共享場次等限制。

## 8. 參賽證明
另一位成員不是AI人工智慧導論的修課學生，他是我在校外找的隊友，所以放在個人專題
<img width="658" height="908" alt="image" src="https://github.com/user-attachments/assets/4f1c0136-f354-4212-9a01-dee612890232" />

---

**候安心 HouAnXin**｜以可驗證的 AI 與事件模擬，探索更透明的候診體驗。
