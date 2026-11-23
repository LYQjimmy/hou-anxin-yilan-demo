# 候安心 Phase 4：私有研究操作

本研究使用合成門診資料，尚未經真實醫療場域驗證。

唯一正式 Python 來源：`C:\Users\user\HouAnxin-AI`。`houanxin/phase4` 為獨立模組；不被 Phase 3 API 載入，不替換 Phase 2 模型。網站 `outputs/phase4-ai-patch` 僅是權限同步暫存。

完整研究報告：`results/phase4-study/phase4-study-20261108/report.md`。歷史誤差報告：`results/phase4-study/diagnosis/report.md`。正式資料／模型：`data/phase4/phase4-study-20261108`、`models/phase4-study-20261108`。

## 載入已完成模型，不重新訓練

```powershell
Set-Location -LiteralPath 'C:\Users\user\HouAnxin-AI'
& '.\.venv\phase3\Scripts\python.exe' -X utf8 -B -m houanxin.phase4 predict --name phase4-study-20261108
```

程式介面：`houanxin.phase4.evaluation.infer(model_folder, request)`。request 僅含 `features` 與帶時區的 `prediction_at`；推論範例在模型目錄。38 項特徵需先以 `houanxin.phase4.features.snapshot(received_events, encounter_id, as_of)` 產生，不能把未來情境設定或 outcome 放入輸入。推論回傳點估計、區間、模型版本、預測／產生時間、synthetic 及 research_only 標記。

這是研究接口，沒有暴露新 API、授權入口或自動對 Phase 3 提供區間。過期／終止患者仍須由 API 驗證；研究函式本身只驗證數值與欄位契約。joblib 只載入可信任本機產物。

## 回歸測試與驗收

```powershell
Set-Location -LiteralPath 'C:\Users\user\HouAnxin-AI'
& '.\.venv\phase3\Scripts\python.exe' -X utf8 -B -m unittest discover -s tests -q
& '.\.venv\phase3\Scripts\python.exe' -X utf8 -B scripts/verify_phase4.py --name phase4-study-20261108
```

## 另建版本重現（不是覆寫既有成果）

以下使用全新名稱，會建立新資料與模型，已存在時拒絕覆寫。不可在看過同一 final test 後以新名稱重新調參卻仍宣稱完全未接觸。重現不需要修改參數；換名稱會改變種子命名空間與軌跡，所以逐位元重現應使用 `scenario_for` 搭配原 manifest 的 name/index/kind/seed，或在全新資料根目錄重跑原名。

```powershell
Set-Location -LiteralPath 'C:\Users\user\HouAnxin-AI'
$phase4Experiment = 'phase4-independent-research-01'
& '.\.venv\phase3\Scripts\python.exe' -X utf8 -B -m houanxin.phase4 prepare --name $phase4Experiment
& '.\.venv\phase3\Scripts\python.exe' -X utf8 -B -m houanxin.phase4 train --name $phase4Experiment
& '.\.venv\phase3\Scripts\python.exe' -X utf8 -B -m houanxin.phase4 calibrate --name $phase4Experiment
& '.\.venv\phase3\Scripts\python.exe' -X utf8 -B -m houanxin.phase4 evaluate --name $phase4Experiment
& '.\.venv\phase3\Scripts\python.exe' -X utf8 -B -m houanxin.phase4 report --name $phase4Experiment
```

先用全新名稱加 `prepare --smoke` 完成小型端到端試跑。正式版本固定 480 場（180/60/60/60 主資料＋三種外部情境各 40），20–60 人／場；所有分布與事件為假設。CPU 4 threads。無付費 API、雲端、GPU 或自動資料上傳。

## 資料及可靠性界線

- 固定時間網格與每 episode 首次可見候診快照；標籤在特徵與取樣之後獨立連接。
- 日期、整場、run、患者、種子與軌跡不跨集合；train-only 前處理，calibration 與 test 不用來選參。
- `holdout-seal.json` 在訓練前保存；model-lock／calibration-lock 分階段鎖定；evaluation 目錄已存在即在讀 final test 前拒絕。這是本機流程與完整性保護，不是 OS 權限隔離或對惡意研究者的防護。
- 每次就診等權主要指標；以場次群組 Bootstrap，不能將快照視為獨立患者。
- 90% 場次最大殘差 CQR 需要可交換性；分布轉移下只報實測涵蓋，不保證 90%。所有取消／缺失／未完成標籤維持 null。
- 混合模型使用已知隊列與服務均值；不預知未來插號或暫停長度。規則 v2 使用不同名稱，不覆寫歷史基準。
- 沒有真實醫療資料、臨床準確率、Phase 3 模型升版或 Phase 5 開發。

方法來源：[Shin 2024](https://doi.org/10.1007/s10729-024-09676-5)、[CQR 原論文](https://arxiv.org/abs/1905.03222)、[LightGBM 官方參數](https://lightgbm.readthedocs.io/en/stable/Parameters.html)、[SHAP 特徵相依說明](https://shap.readthedocs.io/en/latest/generated/shap.TreeExplainer.html)。
