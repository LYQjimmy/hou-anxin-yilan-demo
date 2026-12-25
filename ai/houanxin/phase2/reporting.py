"""Static, exportable figures from evaluated predictions only."""

from pathlib import Path
import numpy as np

from . import DISCLAIMER
from .evaluation import weights

MODEL_LABELS = {"rules": "原始規則", "random_forest": "Random Forest", "lightgbm": "LightGBM"}
FAMILY_LABELS = {"normal": "正常門診", "unstable": "服務不穩定", "delay": "醫師延誤", "complex": "過號及插號"}


def charts(output, evaluated, importance):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    font = Path("C:/Windows/Fonts/msjh.ttc")
    if font.is_file():
        font_manager.fontManager.addfont(str(font))
        plt.rcParams["font.family"] = font_manager.FontProperties(fname=str(font)).get_name()
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["figure.dpi"] = 140
    output = Path(output)
    output.mkdir()
    palette = ["#697683", "#3182bd", "#00866a"]
    models = list(MODEL_LABELS)
    def save(fig, name):
        fig.text(.5, .015, DISCLAIMER, ha="center", fontsize=8, color="#555555")
        fig.tight_layout(rect=(0, .05, 1, 1))
        fig.savefig(output / f"{name}.png", bbox_inches="tight")
        fig.savefig(output / f"{name}.svg", bbox_inches="tight")
        plt.close(fig)
    for metric, title, ylabel, filename in [("mae", "平均絕對誤差比較", "MAE（分鐘，越低越好）", "01-mae"),
                                           ("hit_3", "正負 3 分鐘命中率", "命中率（%，越高越好）", "02-hit3")]:
        fig, ax = plt.subplots(figsize=(8, 4.5))
        for j, split in enumerate(("test", "ood")):
            values = [evaluated[split]["summary"]["levels"]["encounter"][m][metric] * (100 if metric == "hit_3" else 1) for m in models]
            bars = ax.bar(np.arange(3) + (j - .5) * .36, values, .36, label="時間保留測試" if split == "test" else "獨立情境測試")
            ax.bar_label(bars, fmt="%.1f", padding=3)
        ax.set(xticks=np.arange(3), xticklabels=[MODEL_LABELS[m] for m in models], ylabel=ylabel,
               title=f"{title}（每次就診等權重）")
        ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1))
        save(fig, filename)
    test = evaluated["test"]
    rows, predictions = test["rows"], test["predictions"]
    y = np.array([r["target"]["remaining_wait_minutes"] for r in rows])
    chosen = np.random.default_rng(42).choice(len(y), min(2500, len(y)), replace=False)
    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    for ax, name, color in zip(axes, models, palette):
        p = predictions[name]
        ax.scatter(y[chosen], p[chosen], s=5, alpha=.25, color=color)
        limit = max(float(y.max()), float(p.max()))
        ax.plot([0, limit], [0, limit], "--", color="#777777")
        ax.set(title=MODEL_LABELS[name], xlabel="實際剩餘等待（分鐘）", ylabel="預測等待（分鐘）")
    fig.suptitle("時間保留測試：預測與實際值（固定種子抽樣，非獨立患者）")
    save(fig, "03-predicted-actual")
    fig, ax = plt.subplots(figsize=(9, 4.5))
    families = list(FAMILY_LABELS)
    for j, name in enumerate(models):
        values = [test["groups"].get(f"family/{f}", {}).get("levels", {}).get("encounter", {}).get(name, {}).get("mae", np.nan) for f in families]
        ax.bar(np.arange(4) + (j - 1) * .24, values, .24, color=palette[j], label=MODEL_LABELS[name])
    ax.set(xticks=np.arange(4), xticklabels=[FAMILY_LABELS[f] for f in families], ylabel="MAE（分鐘）",
           title="各情境誤差（時間保留測試、每次就診等權重）")
    ax.legend()
    save(fig, "04-scenario-mae")
    fig, ax = plt.subplots(figsize=(8, 4.5))
    w = weights(rows)
    maximum = max(float(np.abs(p - y).max()) for p in predictions.values())
    bins = np.linspace(0, max(1, maximum), 45)
    for name, color in zip(models, palette):
        ax.hist(np.abs(predictions[name] - y), bins=bins, weights=w, histtype="step", label=MODEL_LABELS[name], color=color, linewidth=1.5)
    ax.set(xlabel="絕對誤差（分鐘）", ylabel="加權比例", title="絕對誤差分布（完整範圍，每次就診等權重）")
    ax.legend()
    save(fig, "05-absolute-error")
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.5))
    m = test["summary"]["levels"]["encounter"]
    x = np.arange(3)
    for key, offset, label in [("underestimate_gt5", -.18, "低估超過 5 分鐘"), ("overestimate_gt5", .18, "高估超過 5 分鐘")]:
        axes[0].bar(x + offset, [100 * m[name][key] for name in models], .36, label=label)
    axes[0].set(xticks=x, xticklabels=[MODEL_LABELS[n] for n in models], ylabel="加權比例（%）", title="低估／高估風險")
    axes[0].legend(fontsize=8)
    axes[1].bar(x, [m[n]["mean_signed_error"] for n in models], color=palette)
    axes[1].axhline(0, color="#777777", linewidth=1)
    axes[1].set(xticks=x, xticklabels=[MODEL_LABELS[n] for n in models], ylabel="預測減實際（分鐘）", title="平均方向偏差")
    save(fig, "06-over-under")
    fig, ax = plt.subplots(figsize=(9, 6))
    pairs = sorted(importance["gain_share"].items(), key=lambda item: item[1])
    ax.barh([key for key, _ in pairs], [100 * value for _, value in pairs], color="#00866a")
    ax.set(xlabel="分裂增益占比（%）", title="LightGBM 特徵重要性（不是因果關係）")
    save(fig, "07-feature-importance")


def metric_table(levels):
    lines = ["| 方法 | MAE 分 | RMSE 分 | ±3 分 | ±5 分 | P90 分 | 低估 >5 分 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for name, m in levels.items():
        lines.append(f"| {MODEL_LABELS[name]} | {m['mae']:.2f} | {m['rmse']:.2f} | {m['hit_3']:.1%} | {m['hit_5']:.1%} | {m['p90_absolute_error']:.2f} | {m['underestimate_gt5']:.1%} |")
    return "\n".join(lines)


def write_report(path, evaluation, manifest, selection, importance, timings, inference, preservation):
    sessions = manifest["sessions"]
    lines = ["# 候安心 Phase 2：合成資料模型實驗", "", DISCLAIMER, "",
             "## 已實作及已測試", "", "使用原 Phase 1 Simulation；僅將原特徵抽取拆出共用 helper，未建立第二套模擬器。",
             "規則基準通過原 24 組 golden 與 16 組狀態／暫停邊界；原公式維持不變。",
             "模型前處理只 fit 訓練集，驗證集選參；選定並保存模型後才開啟 test/ood 標籤評估。沒有 train+validation 重訓。", "",
             "## 資料與隔離", "", "| 集合 | 場次 | 就診總數 | 快照 | 可用標籤 | 日期 |", "|---|---:|---:|---:|---:|---|"]
    for split in ("train", "validation", "test", "ood"):
        records = [r for r in sessions if r["split"] == split]
        days = sorted({r["date"] for r in records})
        lines.append(f"| {split} | {len(records)} | {sum(r['patient_count'] for r in records)} | {sum(r['rows'] for r in records)} | {manifest['outcomes'][split].get('observed', 0)} | {days[0]}–{days[-1]} |")
    lines += ["", "每位患者按固定 180 秒網格動態更新，另取每個候診 episode 首次可見快照（smoke 的間隔見設定）。日期與完整場次隔離，並檢查 run、種子與去識別／時間平移後的軌跡雜湊唯一性。",
              "同一次就診的多個 episode 均留在同一集合。原始未完整列全部保留，只有 eligible_for_training=true 進入點預測比較。",
              "所有分布、機率、每場設定、事件、實際數量與雜湊位於資料目錄 generator-config.json、sessions/ 與 split-manifest.json。",
              "未觀測原因：`" + json_compact(manifest["outcomes"]) + "`", "",
              "## 準確度（每次就診等權重）", "", "時間保留測試：", "", metric_table(evaluation["test"]["summary"]["levels"]["encounter"]), "",
              "獨立情境測試（新醫師 ID、更慢且更不穩定服務、更長暫停及傳輸延遲）：", "", metric_table(evaluation["ood"]["summary"]["levels"]["encounter"]), "",
              "## 快照與場次層級", ""]
    for level, title in (("snapshot", "每列快照等權重"), ("session", "每場等權重，場內每次就診等權重")):
        lines += [title + "：", "", metric_table(evaluation["test"]["summary"]["levels"][level]), ""]
    lines += ["MAE、RMSE、命中率與偏差依指定權重計算；P90 為加權絕對誤差的第 90 百分位。過度低估定義為「實際減預測 >5 分鐘」。首次預測指每次就診第一個可見候診快照，回補後的首次快照屬於動態預測。",
              "所有科別、醫師、等待長度、首次／動態、事件群組的三層指標見 metrics.json。逐就診與逐場次結果另存 JSONL，不把快照誤稱為獨立患者。", "",
              "## 各情境 MAE", "", "| 情境 | 原始規則 | Random Forest | LightGBM |", "|---|---:|---:|---:|"]
    for family, label in FAMILY_LABELS.items():
        group = evaluation["test"]["groups"].get(f"family/{family}")
        if group:
            lines.append("| " + label + " | " + " | ".join(f"{group['levels']['encounter'][m]['mae']:.2f}" for m in MODEL_LABELS) + " |")
    lines += ["", "## 選定參數與效能", "", "```json", json_pretty(selection["selected"]), "```", "",
              "```json", json_pretty(timings), "```", "", "效能為本機實際牆鐘時間；非雲端或正式服務負載測試。批次推論與單筆推論分開記錄，不含 HTTP 延遲。", "",
              "## 特徵依賴", "", "```json", json_pretty(importance), "```", "",
              "模型沒有 clinic_id 輸入。醫師 ID 有 one-hot 特徵，另以驗證集打亂／未知 ID 診斷與 OOD 新醫師評估；重要性不可解釋成因果。", "",
              "## 載入後推論", "", "```json", json_pretty(inference), "```", "",
              "## 研究限制與偏差", "",
              "- 真值完全來自合成 Gamma／lognormal 服務分布與研究排隊政策，尚未驗證真實院所的行為、診療複雜度或網路延遲。這些數值不是臨床準確率。",
              "- 主實驗為單診間。歷史平均是有雜訊的合成先驗；醫師與科別數量有限，沒有病情或真實個資欄位。",
              "- 原規則的掛號排序／回補插入位置與引擎的報到順序不同，可能讓規則不利。比較保持同一快照與目標，但不代表所有排隊政策下的優劣。",
              "- 規則輸入以當時可見患者、近期完成服務、歷史平均與已知暫停建立；沒有近期服務時用歷史平均補六筆，沒有變異數時取 2 分鐘（只影響區間）。這是明列的輸入適配，不是假稱原站每個先驗皆能完整還原。區間並未校準。",
              "- 取消、提前結束、訊息尚未到達等列不進入點預測評分，可能產生存活／選擇偏差；排除數量保留於 manifest。沒有生存模型或臨床效益分析。",
              "- 主測試只有一個時間切分與一個合成主種子；不主張跨真實院所泛化，也未估計信賴區間。OOD 同時變更多項因素，無法分離單一因素效果。",
              "- 同一固定軟體版本與 CPU 設定可重現；不同版本或硬體不保證位元完全一致。訓練／推論時間每次會波動。",
              "- joblib 只供可信的本機產物使用；載入器會檢查特徵契約及套件版本。尚未建立正式模型簽章或 API 權限。", "",
              "## 尚未完成／Phase 3 建議（僅規劃）", "",
              "以獨立 Python API 載入固定版本模型，嚴格驗證 16 欄契約與 data_origin；React 只傳快照／接收預測。先做 loopback 本機整合、超時退回原規則、模型版本與延遲紀錄，再另行核准部署。尚未寫 API、改 UI、部署、push 或合併。", "",
              "Phase 1 副本及既有資料、網站與公開候選版的保護雜湊：`" + json_compact(preservation) + "`。", "",
              "## 可查核技術來源", "",
              "- [LightGBM CPU、deterministic、正則化參數](https://lightgbm.readthedocs.io/en/stable/Parameters.html)",
              "- [RandomForestRegressor 參數](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.RandomForestRegressor.html)",
              "- [前處理與資料洩漏](https://scikit-learn.org/stable/common_pitfalls.html)",
              "- [模型保存與相容性](https://scikit-learn.org/stable/model_persistence.html)"]
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def json_pretty(value):
    import json
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)


def json_compact(value):
    import json
    return json.dumps(value, ensure_ascii=False, allow_nan=False)
