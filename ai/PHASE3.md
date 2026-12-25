# 候安心 Phase 3：本機 API 與共享門診狀態

Python 唯一正式開發來源為 `C:\Users\user\HouAnxin-AI`。網站 `outputs/phase1-ai-source` 為凍結歷史副本；`outputs/phase2-ai-patch` 與 `outputs/phase3-ai-patch` 僅是受檔案權限限制時的同步暫存，不是另一套執行來源。啟動與測試都在本目錄執行。

完整交付報告：`C:\Users\user\Documents\ChatGPT\中華電信智慧創新應用大賽\outputs\phase3-delivery-report.md`。

Windows 操作指引：`C:\Users\user\Documents\ChatGPT\中華電信智慧創新應用大賽\PHASE3_LOCAL.md`。

## 啟動與測試

```powershell
Set-Location -LiteralPath 'C:\Users\user\HouAnxin-AI'
& 'C:\Users\user\HouAnxin-AI\.venv\phase3\Scripts\python.exe' -X utf8 -B -m houanxin.phase3
```

API 固定綁定 `127.0.0.1`，預設 8765。React 本機版使用 `http://127.0.0.1:4300`。預設資料目錄 `data/phase3`，可用 `--data-dir` 指定其子目錄；CLI 拒絕使用其他資料路徑。

```powershell
Set-Location -LiteralPath 'C:\Users\user\HouAnxin-AI'
& 'C:\Users\user\HouAnxin-AI\.venv\phase3\Scripts\python.exe' -X utf8 -B -m unittest discover -s tests -q
& 'C:\Users\user\HouAnxin-AI\.venv\phase3\Scripts\python.exe' -X utf8 -B scripts/verify_phase3.py
```

## 架構與不變條件

- `phase3/engine.py` 繼承既有 `Simulation`，沿用其事件、reducer、排程與每醫師 RNG，只擴充互動管理操作。沒有建立第二套模擬器，沒有改寫 Phase 1 原始引擎。
- `phase3/service.py` 在 RLock 內處理命令、時鐘與查詢；寫入前使用引擎副本，只有 SQLite transaction 成功才替換記憶體狀態。`event_id`、`(run_id,event_sequence)` 及命令識別碼有唯一約束。
- 每筆命令包含 `command_id`、`expected_run_id`、`expected_version`。相同命令重送回傳原結果；相同 ID 不同內容、舊版本、非法患者轉換都拒絕。重設保留舊 run 並建立新 generation。
- 實際狀態與已接收狀態分別保存。模型只使用 Phase 1 `replay(..., knowledge=True)` 取得的連續已收件事件前綴。若有收件缺口，患者端不顯示有效分鐘數。
- 模型啟動時載入；逐次推論仍使用 Phase 2 `snapshot_from_state`、`load_bundle`、`predict_bundle` 與同一份前處理。不呼叫 fit，不讀測試集選模。
- LightGBM 為固定主要模型；Random Forest 供比較。原始規則 formula 與 legacy 排序保持不變，不冒稱是新模擬器排序的修正版。
- 只有已實際發生且已收到的同就診 episode 的下一次 `CALLED`，能完成等待標籤。取消、離開、門診結束、已在預測時間之前叫號等有不同 censor 狀態，不填假零值。
- 重啟以初始 Scenario、固定 seed、操作 journal 與已保存的模擬時間重建 RNG、排程及狀態；逐事件與已保存狀態核對，不一致時拒絕恢復。
- 真實系統時間僅用於心跳、授權到期及產生時間；模擬事件與預測時間使用含時區的模擬時間。服務離線期間不補算時鐘。

## 模型與資料

模型仍在 `models/phase2-study-20261107`。版本為 `2.0.0:phase2-study-20261107:lightgbm` 及對應 Random Forest 版本。模型 joblib SHA-256 需與 Phase 2 manifest 相符，載入函式也驗證套件版本及特徵契約。

16 欄保持不變：`effective_waiting_count`、`effective_ahead`、`checked_in_count`、`unreported_count`、`overdue_count`、`recent_service_mean_minutes`、`recent_service_variance_minutes2`、`historical_service_mean_minutes`、`session_period`、`department`、`doctor_id`、`current_service_elapsed_minutes`、`known_paused`、`known_delay_minutes`、`available_rooms`、`session_load`。

現階段互動場次為單診間、小型合成隊列。陌生醫師／科別／時段用明確標示的原始規則備援；沒有歷史服務基準、超過 60 位有效候診或非單診間時不提供有效預測。近期服務統計尚缺時，仍沿用 Phase 2 已驗證的缺值處理。連續特徵的完整分布外偵測尚未建立，支援檢查通過不代表預測可靠。

`data/phase3/credentials.json` 由首次啟動隨機產生，含 hospital 與 simulation 兩個本機角色權杖。不可放入前端或公開儲存庫。寫入 API 同時要求伺服器角色驗證、命令版本、合法狀態轉換及本機來源檢查。

## 已知界線

這是單使用者筆電展示，不是醫療正式系統。只有一個 SQLite writer；不支援多 worker、遠端使用者、多租戶院所帳號或正式患者身分驗證。舊 run 已封存，但目前 UI 與匯出按鈕顯示當前 run；尚未建立封存 run 的瀏覽介面。大量歷史下的 journal 重播與複製成本尚未做長時間壓測。

沒有新增規則 v2、模型校準、重訓、雲端服務或部署。所有情境機率、服務分布、院所與患者均為合成假設。互動驗收資料不可直接當作真實醫院紀錄，也未自動納入 Phase 2 訓練資料。

API 技術參考：[FastAPI lifespan](https://fastapi.tiangolo.com/advanced/events/)、[CORS](https://fastapi.tiangolo.com/tutorial/cors/)、[回應 Cookie](https://fastapi.tiangolo.com/advanced/response-cookies/)、[Python 3.12 sqlite3](https://docs.python.org/3.12/library/sqlite3.html)。具體行為以本專案整合測試及驗收輸出為準。
