# 候安心 Phase 3 本機展示

此版僅使用合成資料，透過 FastAPI、SQLite 及已保存的 Phase 2 模型，連動患者、醫院管理與模擬控制三個介面。沒有連接真實醫院，也沒有部署。

完整檔案、路由、資料庫、驗收數據與限制請見 [Phase 3 交付報告](C:/Users/user/Documents/ChatGPT/中華電信智慧創新應用大賽/outputs/phase3-delivery-report.md)。Python 正式來源為 [HouAnxin-AI](C:/Users/user/HouAnxin-AI/PHASE3.md)。

2026-11-20 已整合三頁導覽、醫院儀表板、合法隊列操作、事件時間軸及 AI 前後預測比較；最新驗收請見 [管理介面交付紀錄](C:/Users/user/Documents/ChatGPT/中華電信智慧創新應用大賽/outputs/dashboard-20261120/delivery-report.md)。原 Phase 3 報告為當時成果紀錄，未覆寫。患者端仍使用原設計，新增導覽可保留選定院所與場次。

## 在 Windows 11 啟動

開啟兩個 PowerShell 視窗。以下命令各自設定工作目錄，不需要啟用虛擬環境，也不需要更改 PowerShell 執行原則。

**視窗一：啟動 API，保持此視窗開啟。**

```powershell
Set-Location -LiteralPath 'C:\Users\user\HouAnxin-AI'
& 'C:\Users\user\HouAnxin-AI\.venv\phase3\Scripts\python.exe' -X utf8 -B -m houanxin.phase3
```

看到 `Uvicorn running on http://127.0.0.1:8765` 表示已就緒。首次啟動會建立 8 間合成院所的展示場次及兩種本機管理權杖；之後會恢復原資料庫。使用 Ctrl+C 停止。

**視窗二：啟動 React 網站，保持此視窗開啟。**

```powershell
Set-Location -LiteralPath 'C:\Users\user\Documents\ChatGPT\中華電信智慧創新應用大賽'
npm.cmd run dev:local
```

開啟以下網址；請使用 `127.0.0.1`，不要改成 `localhost`。兩個服務都只綁定本機。

- [患者端](http://127.0.0.1:4300/)
- [醫院管理端](http://127.0.0.1:4300/hospital)
- [候安心智慧門診模擬控制中心](http://127.0.0.1:4300/simulation)
- [API 健康狀態](http://127.0.0.1:8765/api/health)

`dev:local` 使用既有 `vite.phase3.config.ts`，與一般入口共用 `app` 的三個頁面，只有啟動設定不同。`127.0.0.1:4300` 是本機整合版；公開展示候選版是另一個目錄，未修改。原 `vite.config.ts` 與正式部署設定均保留。不要用 `npm run start` 或舊 `localhost:3000` 當作這一版的啟動方式。此電腦已驗證 PATH 中的 Node 24.22.1；不再使用已不存在的舊 Codex Node 路徑。

## 管理登入

API 第一次啟動後，在第三個 PowerShell 視窗執行以下命令，把醫院管理權杖複製到剪貼簿，再貼入 `/hospital` 的「管理權杖」欄位登入：

```powershell
((Get-Content -Raw -Encoding utf8 -LiteralPath 'C:\Users\user\HouAnxin-AI\data\phase3\credentials.json') | ConvertFrom-Json).hospital | Set-Clipboard
```

模擬控制權杖：

```powershell
((Get-Content -Raw -Encoding utf8 -LiteralPath 'C:\Users\user\HouAnxin-AI\data\phase3\credentials.json') | ConvertFrom-Json).simulation | Set-Clipboard
```

貼入 `/simulation` 後登入。模擬控制角色也可操作醫院管理；醫院管理角色不能重設或注入模擬事件。瀏覽器使用 HttpOnly、SameSite=Strict 的 8 小時工作階段 Cookie，前端沒有內建權杖，也不存到 localStorage。登入另一角色會更新同一個本機 Cookie。

權杖、模型、資料庫與完整匯出資料應保留於本機私有目錄，不要納入公開展示版或公開 GitHub。

## 現場展示流程

1. 在模擬控制中心登入模擬控制角色，選「雲杉家庭診所」，建立 Scenario A。從頁首導覽將患者端與醫院管理端開在新分頁，網址會保留同一個場次。患者端輸入 `042` 並按「查看候診預估時間」。同一瀏覽器可用模擬控制角色操作兩個後台；要分開展示角色時，使用不同瀏覽器設定檔。
2. 模擬控制中心先暫停模擬時鐘，使用手動叫號；方便逐步展示。若先前操作過，可按「重新開始」並確認目前場次，舊執行紀錄仍保留。
3. 醫院管理端按「叫下一號」。患者端在下一次輪詢後顯示目前叫號 `037`，042 前方有效人數與 AI 預測會更新。
4. 模擬控制中心的「AI 預測變化」選 042，再選「醫師臨時離開」並注入。比較事件前後預估、差異、狀態版本與模型版本；患者端會顯示同一筆更新。數值由模型產生，可能增加、減少或不變。再注入「醫師恢復看診」。
5. 醫院管理端對 037 按「登記過號」並確認，再按「過號回補」。他會回到有效隊列後方，不會因號碼較小而被誤認為已完成；回補開始新的候診段，不拿上一段的預測做差異比較。
6. 模擬控制中心選「特殊患者優先插入」，選 037。等待醫院頁面同步後，叫下一號，再按「開始看診」。
7. 模擬控制中心填入單步 1 秒並推進。醫院端按「結束看診」並確認。手動結束所記錄的服務時間是已實際推進的模擬時間，不會使用模型預測當成真值。這個 1 秒操作只是驗證流程，並非合理的臨床服務時間假設；正常情境請讓引擎自動完成抽樣服務時間。
8. 在模擬控制中心查看實際叫號已發生的紀錄與 MAE。仍未叫號的紀錄顯示破折號及「等待實際叫號」，不會提前暴露未來真值。
9. 注入 30 秒「資料傳輸延遲」。患者端暫停顯示有效預估；單步推進 31 秒後可收到資料。再設定 0 秒恢復後續事件即時傳輸。
10. 按「驗證事件重播」，再按「匯出實驗資料」。重新整理患者頁面或重啟 API，場次資料仍存在。

連續跨頁操作前，等候約 2 秒讓畫面同步。若顯示「場次或狀態已更新」，重新確認隊列再操作；後端刻意拒絕以舊版本覆寫新狀態。執行自動模擬時，後端持續推進時間，即使所有瀏覽器頁面關閉也不由前端計時器控制。

「暫停模擬」只凍結後端時鐘，會先取得同一執行紀錄的最新版本再送出；重設或狀態不同時拒絕操作。患者異動、事件及重設仍使用畫面已確認的版本，沒有自動重送。取消、過號、結束看診、提前關診、更換醫師與重設均有確認步驟。

其他展示情境可在模擬中心建立：B 有延遲開診與中途暫停；C 有過號回補、優先插號及較不穩定的服務時間。也可選擇初始的 B／C 場次。重設同一場次、相同種子可重現服務抽樣；新場次使用獨立識別碼與亂數軌跡。

## 本機資料與驗收資料

- 平常展示：`C:\Users\user\HouAnxin-AI\data\phase3\simulation.sqlite3`。
- 本次瀏覽器驗收：`C:\Users\user\HouAnxin-AI\data\phase3\dashboard-20261120\simulation.sqlite3`，與平常展示資料隔離。
- 最新畫面、測試與瀏覽器紀錄：`C:\Users\user\Documents\ChatGPT\中華電信智慧創新應用大賽\outputs\dashboard-20261120`。
- 原 Phase 3 三情境紀錄保留於 `C:\Users\user\HouAnxin-AI\results\phase3-integration-20261107`，舊畫面在 `outputs\phase3-evidence`，本次未覆寫。

若要恢復本次驗收場次，先停止原 API，再使用同一個 API 命令加上：

```powershell
Set-Location -LiteralPath 'C:\Users\user\HouAnxin-AI'
& 'C:\Users\user\HouAnxin-AI\.venv\phase3\Scripts\python.exe' -X utf8 -B -m houanxin.phase3 --data-dir 'C:\Users\user\HouAnxin-AI\data\phase3\dashboard-20261120'
```

此時權杖檔也位於該 `dashboard-20261120` 目錄內，登入時應使用該目錄的權杖。不要同時啟動兩個 API。資料庫使用單一寫入程序鎖；要備份時，先正常停止 API，再複製整個資料目錄，包含可能存在的 SQLite WAL 檔案。重設不會刪除其他場次，也不會刪除已封存的舊執行。

## 重跑檢查

Python：

```powershell
Set-Location -LiteralPath 'C:\Users\user\HouAnxin-AI'
& 'C:\Users\user\HouAnxin-AI\.venv\phase3\Scripts\python.exe' -X utf8 -B -m unittest discover -s tests -q
```

上述測試使用暫存資料庫。舊 `scripts/verify_phase3.py` 會覆寫原 Phase 3 驗收輸出，因此本次不重跑該報告產生指令。

React：

```powershell
Set-Location -LiteralPath 'C:\Users\user\Documents\ChatGPT\中華電信智慧創新應用大賽'
npm.cmd run typecheck:local
node --experimental-strip-types tests/simulation.test.mjs
npm.cmd run test:local
node node_modules/vinext/dist/cli.js build
```

目前使用既有 Node 24.22.1 及 Python 3.12.10。Phase 3 的獨立 `.venv/phase3` 使用既有 Phase 2 數值套件，額外 API 套件鎖在 `requirements-phase3.txt`。沒有修改全域 ML 環境或重新訓練。

本實驗使用合成門診資料，尚未經真實醫療場域驗證。預測沒有 ±3 分鐘保證，也沒有經校準的預測區間。
