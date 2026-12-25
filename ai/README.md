# 候安心 Phase 1：私有合成門診模擬引擎

已實作：獨立 Python 離散事件引擎、完整事件紀錄、重播、三個小量情境、point-in-time 特徵與標籤、標準函式庫自動化測試。

未實作：模型訓練／推論、Python HTTP API、資料庫、真實院所串接、完整管理介面、正式部署。這個模擬引擎尚未接到 React 網站；原站仍使用規則基準及修正後的狀態管理。

所有輸出均為 `synthetic`，不是醫療紀錄，不是臨床準確度證據。此目錄為私有開發用途；不隨公開展示候選版發佈。

## 執行與測試

在 PowerShell 切換到指定 AI 目錄後執行，不需要安裝額外套件：

```powershell
Set-Location -LiteralPath 'C:\Users\user\HouAnxin-AI'
python -B -m unittest discover -s tests -v
python -B -m houanxin --scenario A --seed 42
python -B -m houanxin --scenario B --seed 42
python -B -m houanxin --scenario C --seed 42
```

不提供 `--output` 時只印摘要，不寫資料檔。需要匯出時：

```powershell
python -B -m houanxin --scenario A --seed 42 --output 'C:\Users\user\HouAnxin-AI\data\raw'
```

輸出於指定根目錄下的 deterministic run UUID 子目錄。相同設定與種子的目錄若已存在，拒絕覆寫；要重現比對請使用不同的輸出根目錄，不必更換種子。

`--until '2026-11-06T09:10:00+08:00'` 可在指定模擬時間截止，未取得完整結果的標籤保持 `null`。`--interval-seconds 60` 控制特徵取樣間隔。所有 CLI 路徑都由使用者明確指定，沒有上傳或網路連線。

## 架構

1. `schemas.py`：不可變設定、時區驗證、事件欄位、run/event 識別碼。
2. `engine.py`：`heapq` 事件佇列、獨立時鐘、每位醫師自己的 seeded RNG、狀態轉移。
3. `replay.py`：單一 reducer 重建真實或已接收的狀態；拒絕混用不同 run/session。
4. `features.py`：只從已接收事件建立特徵，另行連接未來叫號標籤。
5. `scenarios.py`：A、B、C 預設合成情境。
6. `export.py`：不覆寫的 JSONL 匯出、摘要、SHA-256 manifest。
7. `__main__.py`：CLI；不依賴 React 計時器或系統現在時間。

事件優先序是 `(occurred_at, operation_phase, scheduling_sequence)`；同時刻外部命令先處理、服務完成其次、最後才派診，避免同時大量報到因回呼順序而有不同結果。事件另有連續的 `event_sequence`。

## 參數

`SessionConfig`：`clinic_id`、`department`、`session_id`、`period`、`scheduled_start`、`actual_start`、`doctors`、`room_doctor_ids`、`transmission_delay_seconds`、各事件類型的 `event_delays`。

診間數為 `room_doctor_ids` 長度，每個診間同時配置一位不同醫師。實際開診可晚於預計開診。未實際開診前，`actual_start` 不會進入可見事件狀態。

`DoctorConfig`：`doctor_id`、`mean_minutes`、`std_minutes`、`distribution`（Gamma 或 lognormal）、`historical_mean_minutes`。歷史平均是明確已知的合成先驗，與私有的真值分布參數分開。近期已完成服務時間由事件衍生，負載為有效候診人數加目前服務人數；暫停、延誤由當時可見事件決定。

`PatientPlan`：`encounter_id`、`ticket`、`registration_type`、`appointment_at`、`arrived_at`、`check_in_at`、`priority`、`miss_first_call`、`recheck_delay_minutes`。最後兩項是模擬器私有未來計畫，不是特徵。預約者可在開始時已知，現場掛號者到院前不會出現在可見狀態。

患者狀態為 `registered / arrived / waiting / called / in_service / overdue / cancelled / left / completed / session_closed`。每次報到／回補遞增 `episode`；保留各次 `check_ins`、`calls`、`overdues`，不以掛號號碼推斷是否已叫號。

服務時間只由醫師自己的 RNG 與分布抽樣，最低一秒，與預測模型無關。`std_minutes=0` 可用於確定性邊界測試。暫停會停止目前服務的進度、使舊完成排程失效；恢復後延續剩餘時間，不重新抽樣。

## 支援的事件情境

| 情境 | 實作方式與限制 |
| --- | --- |
| 延遲開診 | `actual_start` 晚於預定時間；`delay` 只公告已知延誤，不讓模型知道私有真值 |
| 臨時離開／恢復 | `pause`、`resume`，可針對單一或全部診間 |
| 過號 | 叫號後依 `miss_first_call` 產生 `OVERDUE`，不開始服務 |
| 重新報到 | `recheck_in`；也可指定過號後固定幾分鐘回補，回補進新 episode 的隊尾 |
| 優先插號 | 對已報到患者 `priority`；下一個空診間優先處理，不打斷正在看診者 |
| 大量報到 | `mass_check_in`，同一時間批次報到，穩定排序 |
| 提前結束 | `close`；現有服務允許完成，其他未完成候診標記 `session_closed` |
| 傳輸延遲 | 全域或按事件類型配置延遲；發生順序與收到順序可以不同 |
| 更換醫師 | `change_doctor`，只允許空診間與預先配置的替代醫師；不允許一醫師同時佔兩診間 |
| 取消／離開 | `cancel`、`depart`；不將其當完成看診，也不補零標籤 |

有效隊列為優先級降序、報到事件順序升序。這是可重現的研究規則，並非宣稱所有院所皆使用此政策。原網站的三位後插入過號候補規則維持獨立；未來比較時需固定同一規則與輸入狀態。

## 事件契約 1.0

每筆事件均包含：

`run_id, scenario_id, session_id, encounter_id, event_id, event_type, occurred_at, recorded_at, event_sequence, event_payload, data_origin, schema_version`。

- 診間／門診事件的 `encounter_id` 可以是 `null`。
- 時間統一輸出帶 `+00:00` 的 UTC ISO 8601；輸入也必須帶時區。
- `recorded_at >= occurred_at`；延遲可造成收到順序不同，不以接收順序重寫發生真值。
- `event_payload` 保存受影響實體的當下狀態；服務完成前不寫入抽樣服務長度、預定完成時間或未來結果。
- run UUID 由完整設定、種子與 schema 版本產生；event UUID 由 run 與順序產生。不使用系統現在時間。
- 事件是私有研究資料，沒有個資欄位或真實姓名。未提供防竄改簽章或正式環境存取控制。

完整紀錄可透過 `replay()` 重建最終狀態；此功能不是從任意 checkpoint 恢復 RNG／未來事件佇列。要繼續完整模擬，使用原設定與種子重跑至所需時間。

## 防洩漏與訓練資料契約 1.0

`snapshot()` 只使用 `occurred_at <= as_of` 且 `recorded_at <= as_of` 的連續事件前綴。若訊息失序，先緩衝後續訊息直到缺口收到，以取得陳舊但一致的狀態；**不從完整真值偷偷補齊缺失事件**。目前採門診場次整體緩衝，非逐實體高效串流實作。

輸出列分為：

- `metadata`：run/session/encounter、episode、預測時間、可見事件順序、觀察截止；不是模型輸入。
- `features`：固定白名單的 16 欄。
- `target`：`next_called_at`、`remaining_wait_minutes`、`outcome_observed`、`outcome_status`。
- `eligible_for_training`：當時狀態為 waiting 且已觀察到合適下一次叫號的列。
- 根層 `schema_version`、`data_origin='synthetic'`。

特徵欄位：

`effective_waiting_count, effective_ahead, checked_in_count, unreported_count, overdue_count, recent_service_mean_minutes, recent_service_variance_minutes2, historical_service_mean_minutes, session_period, department, doctor_id, current_service_elapsed_minutes, known_paused, known_delay_minutes, available_rooms, session_load`。

定義：

- `checked_in_count`：waiting、called、in_service 的人數，不含已完成、已取消、等待重新報到的過號者。
- `unreported_count`：已知但仍 registered／arrived 的人數。
- 近期服務統計只用已收到、已完成的最近 6 次服務；無歷史為 `null`，變異數是母體變異數（分鐘平方）。
- 多診間的 `doctor_id` 為目前已知醫師 roster 排序後以 `|` 串接，不猜測未來分派醫師；服務已過時間取佔用診間的最小值，皆扣除已知暫停。這是初版聚合，不是完整多醫師路由模型。
- `available_rooms`：已開診且未結束、未暫停且空閒的診間數。
- `known_delay_minutes`：最近公告值；開診時清零，不宣稱是精確剩餘延誤。
- 候診真值為同 episode 下一次 `CALLED.occurred_at - prediction_at`，單位分鐘。
- 若叫號早已發生但資料尚未送達，標記 `already_called_before_snapshot`，排除訓練，不偽造負值或零。
- 取消、離開、結束門診、尚未觀察到叫號時，標籤為 `null`、`outcome_observed=false`。
- 標籤也必須在 `observed_until` 前收到；快照只由當時狀態產生。不能將 metadata、target、私有情境設定整包當作 X。

`generate_rows()` 在固定時間網格及事件收到時點取樣。這些列不是獨立患者：未來必須按 run/session/encounter 及時間切分，不可隨機拆快照。

## 預設情境

- A：8 位患者，正常報到、Gamma 服務時間、一般叫號。
- B：8 位患者，延遲開診 12 分鐘，中途暫停 10 分鐘。
- C：8 位患者，同時報到、資料傳輸延遲、優先插號、1 位過號後回補、1 位取消、lognormal 不穩定服務時間與中途暫停。

三者都是虛構研究情境；C 保留取消者的不完整結果，並非每位患者都必須有數值標籤。

## 匯出內容與限制

每個 run 產生 `events.jsonl`、`training_rows.jsonl`、`truth.jsonl`、`final_state.json`、`manifest.json`。manifest 記錄設定、種子、版本與資料 SHA-256；情境設定可能包含未來事件，只供重現，不供訓練特徵。

初版是小資料、記憶體實作；特徵生成會重播事件，不適合直接生成數十萬快照。不同 Python 版本的非均勻亂數演算法可能變更，重現實驗應固定 Python／引擎版本並核對事件雜湊。

未解決／僅規劃：資料庫、真實資料隔離部署、權限驗證、跨程序多人同步、可恢復長任務、批次高效特徵、統計分布校準、模型訓練、臨床效果驗證。所有真值只代表這組合成機制。

## Phase 2 建議（尚未執行）

先固定 schema、場次、時間切分與觀察截止；僅使用合適完整結果。規則基準、Random Forest、LightGBM 比較同一組可見快照與相同測試場次。若將原 TypeScript 規則移植 Python，需通過網站的 24 組 golden outputs 與新增邊界案例。保存模型版本、特徵順序、類別映射與指標，再另案接 API。MAE、±3 分鐘命中率、區間覆蓋率尚無訓練結果。

## 查核來源

- Python 獨立 RNG、Gamma／lognormal 與重現性：https://docs.python.org/3.12/library/random.html
- 事件優先佇列：https://docs.python.org/3.12/library/heapq.html
- 時區 aware datetime：https://docs.python.org/3.12/library/datetime.html
