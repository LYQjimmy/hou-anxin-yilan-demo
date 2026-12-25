# 候安心 Phase 2：私有訓練與獨立評估

唯一正式開發來源為 `C:\Users\user\HouAnxin-AI`。原 README.md 是 Phase 1 交付時的紀錄，保留原文；Phase 2 使用本文件。網站 `outputs/phase1-ai-source` 是凍結歷史副本，不再開發；`outputs/phase2-ai-patch` 僅為受檔案權限限制時的傳送暫存，不是另一套專案。

本實驗使用合成門診資料，尚未經真實醫療場域驗證。

## 架構

`cohort.py` 只產生 Phase 1 Scenario 設定 → 原 `Simulation` 產生服務真值／事件 → `dataset.py` 逐步重播已接收前綴 → 原 `features.py` 共用 helper 產生 16 欄 → 分離的 outcome join → 日期及整場切分 → train-only 前處理 → 驗證選參／保存 → 鎖定模型後評估 test 和 OOD。

所有 Phase 1 測試與資料保留。Phase 1 唯一來源調整為從 snapshot 拆出 snapshot_from_state；原 snapshot API 與 16 欄運算不變，新增逐列 parity 測試。

## 指令（PowerShell，在正式 AI 目錄執行）

```powershell
python -B -m unittest discover -s tests -v
# 每個實驗名稱只可建立一次；下列名稱是範例，已存在時會拒絕覆寫。
python -B -m houanxin.phase2 generate --name my-smoke --seed 901 --sessions 50 --ood-sessions 10 --min-patients 5 --max-patients 8 --interval-seconds 180
python -B -m houanxin.phase2 train --name my-smoke --seed 901 --threads 4 --smoke
python -B -m houanxin.phase2 evaluate --name my-smoke

python -B -m houanxin.phase2 generate --name my-study --seed 20261107 --sessions 300 --ood-sessions 60
python -B -m houanxin.phase2 train --name my-study --seed 20261107 --threads 4
python -B -m houanxin.phase2 evaluate --name my-study
python -B -m houanxin.phase2 predict --model models/my-study/lightgbm.joblib --input models/my-study/inference-example.json
```

資料在 `data/phase2/<name>`，模型在 `models/<name>`，圖表與報告在 `results/<name>`。模型／資料／結果均為私有，不應公開推送。依賴版本列於 requirements-phase2.txt；此次使用本機已安裝套件，不需要付費服務。

## 切分、取樣與公平比較

- 主實驗 30 個日期、每日 10 場；前 18 日訓練、接著 6 日驗證、最後 6 日測試。OOD 使用另一組種子／日期／新醫師 ID 與不同分布，且不調參。
- 完整場次、患者、episode、run、種子不跨集合；拒絕相同軌跡指紋的重播。每場事件與設定保存；manifest 有完整切分及 SHA-256。
- 快照為固定 180 秒網格，另收每個 episode 第一個可見候診快照。當時尚未收到的事件不可進入特徵，未來取消／叫號也不控制取樣。
- 取消、離開、未觀測、提前結束、過期接收等標籤保持 null，明列排除原因。只用完整目標進行點預測，另揭露選擇偏差。
- 數值中位數、缺值指示與類別 one-hot 皆只 fit 訓練集；未知類別為 all-zero，不以全資料編碼或 target encoding。
- 三種方法使用相同快照與真值。學習權重為每次就診等總權重；選參以驗證集每次就診等權重 MAE。另報快照與門診等權重指標、逐就診及逐場結果。
- 原規則公式完整保留，Python 比對原 24 組 golden 與 16 組 JS 邊界輸出。對新資料使用已收到的患者／完成服務／歷史平均；無近期資料時以歷史平均填入六筆。原回補排序政策與模擬器不同，報告會揭露此差異。未校準原規則的區間。
- RF 限樹深、葉大小、bootstrap 樣本數；LightGBM CPU、4 threads、固定種子、正則化與 deterministic。參數網格先寫入 training-plan.json；只用 validation early stopping／選參，保存後 test 只評估一次。未合併 train+validation 再訓練。
- 過度低估定義為實際比預測多超過 5 分鐘，±3／±5 含邊界。P90 是指定層級權重的絕對誤差分位數。特徵重要性不是因果。

## 保存與推論

LightGBM 同時保存原生 txt 與 joblib bundle；Random Forest 保存 joblib bundle；另存 preprocessing.joblib、feature-contract.json、training-plan.json、selection.json、provenance.json。bundle 包含原特徵順序、前處理、版本與模型，載入後無須重訓。

推論只接受完整的 16 個欄位（可有允許的缺值），拒絕 metadata／target 額外欄位、負值與 infinity；輸出裁切為非負且必須有限。只載入可信本機模型，不接受不明 pickle。

## 範圍

已實作流程與測試不等於實驗結果；真正完成的資料量／準確度／效能，以指定實驗 results/<name>/report.md 及結果 manifest 為準。尚無 Python API、React AI 串接、臨床驗證或正式部署，不自行進入 Phase 3。

參考：[LightGBM 參數](https://lightgbm.readthedocs.io/en/stable/Parameters.html)、[RF 參數](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.RandomForestRegressor.html)、[避免資料洩漏](https://scikit-learn.org/stable/common_pitfalls.html)、[模型保存](https://scikit-learn.org/stable/model_persistence.html)。
