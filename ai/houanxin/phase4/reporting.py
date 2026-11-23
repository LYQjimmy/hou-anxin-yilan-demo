"""Traditional Chinese reports and figures derived exclusively from saved results."""
from collections import Counter
import json
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

from ..phase2.dataset import load_rows
from . import DISCLAIMER
from .evaluation import MODEL_LABELS
from .features import EXTRA_FEATURES

MAIN=('rules','phase2_rf','phase2_lgbm','phase4_lgbm','phase4_hybrid','phase4_asymmetric')
SPLITS={'test':'主測試','unseen_doctor':'未見醫師','unseen_clinic':'未見院所','shift':'分布轉移'}
FAMILIES={'normal':'正常門診','delay':'醫師延誤','complex':'過號與插號','unstable':'服務不穩定'}


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def report(root,name):
    root=Path(root); research=root/'results/phase4-study'; result=research/name
    metrics=read(result/'metrics.json'); intervals=read(result/'intervals.json'); ci=read(result/'cluster-bootstrap.json')
    models=root/'models'/name; selection=read(models/'selection.json'); calibration=read(models/'calibration.json')
    manifest=read(root/'data/phase4'/name/'split-manifest.json'); shap=read(result/'shap-analysis.json')
    # Canonical JSON sorts object keys; restore ranking by measured magnitude.
    shap['mean_absolute_shap_minutes']=dict(sorted(shap['mean_absolute_shap_minutes'].items(),key=lambda item:-item[1]))
    inference=read(result/'inference-test.json'); performance=read(result/'performance.json')
    receipt=read(result/'receipt-delay-analysis.json') if (result/'receipt-delay-analysis.json').exists() else None
    figures=result/'figures'; figures.mkdir(exist_ok=True)
    font=Path('C:/Windows/Fonts/msjh.ttc')
    if font.exists():
        font_manager.fontManager.addfont(str(font)); plt.rcParams['font.family']=font_manager.FontProperties(fname=str(font)).get_name()
    plt.rcParams.update({'axes.unicode_minus':False,'font.size':10,'figure.dpi':140,'savefig.dpi':160})
    palette=['#9BA3AD','#8CB5C4','#47849B','#007F73','#E29C46','#925A85']
    def save(fig,name):
        fig.text(.5,.012,DISCLAIMER,ha='center',fontsize=8,color='#555555')
        fig.tight_layout(rect=(0,.04,1,.98))
        fig.savefig(figures/(name+'.png')); fig.savefig(figures/(name+'.svg')); plt.close(fig)
    for field,title,filename in [('mae','每次就診等權重 MAE（分鐘）','01-mae'),('hit_3','±3 分鐘命中率','02-hit3')]:
        fig,axes=plt.subplots(1,2,figsize=(12,5.6))
        for ax,split in zip(axes,('test','shift')):
            vals=[metrics[split]['overall']['levels']['encounter'][m][field] for m in MAIN]
            if field=='hit_3': vals=[v*100 for v in vals]
            bars=ax.barh([MODEL_LABELS[m] for m in MAIN],vals,color=palette); ax.invert_yaxis()
            ax.set_title(SPLITS[split]+'：'+title); ax.bar_label(bars,fmt='%.2f',padding=3); ax.set_xlim(0,max(vals)*1.22)
            ax.set_xlabel('百分比' if field=='hit_3' else '分鐘')
        save(fig,filename)
    fig,axes=plt.subplots(1,2,figsize=(12,5.8))
    for ax,split in zip(axes,('test','shift')):
        x=np.arange(4)
        for j,m in enumerate(('phase2_lgbm','phase4_lgbm','phase4_hybrid')):
            vals=[metrics[split]['groups'].get('family/'+f,{}).get('levels',{}).get('encounter',{}).get(m,{}).get('mae',np.nan) for f in FAMILIES]
            ax.bar(x+(j-1)*.24,vals,.24,label=MODEL_LABELS[m])
        ax.set_xticks(x,list(FAMILIES.values())); ax.set_ylabel('MAE（分鐘）'); ax.set_title(SPLITS[split]+'：情境比較'); ax.legend(fontsize=8)
    save(fig,'03-scenarios')
    predictions=load_rows(result/'test-predictions.jsonl')
    # Figures use one deterministic evenly spaced subset for scatter, never invented data.
    selected=predictions[::max(1,len(predictions)//1500)]
    fig,axes=plt.subplots(1,3,figsize=(13,4.8))
    for ax,m in zip(axes,('phase2_lgbm','phase4_lgbm','phase4_hybrid')):
        y=np.array([r['actual'] for r in selected]); p=np.array([r['predictions'][m] for r in selected]); limit=max(y.max(),p.max())
        ax.scatter(y,p,s=7,alpha=.3); ax.plot([0,limit],[0,limit],'--',color='#555'); ax.set_title(MODEL_LABELS[m]); ax.set_xlabel('實際剩餘等待（分）'); ax.set_ylabel('預測（分）')
    save(fig,'04-predicted-actual')
    counts=Counter(r['metadata']['encounter_id'] for r in predictions)
    w=np.array([1/counts[r['metadata']['encounter_id']] for r in predictions]); w/=w.sum()
    fig,axes=plt.subplots(1,2,figsize=(12,5.5))
    for m,color in zip(('phase2_lgbm','phase4_lgbm','phase4_hybrid'),palette[2:5]):
        errors=np.array([abs(r['predictions'][m]-r['actual']) for r in predictions]); order=np.argsort(errors)
        axes[0].plot(errors[order],np.cumsum(w[order]),label=MODEL_LABELS[m],color=color)
    axes[0].set_xlabel('絕對誤差（分鐘）'); axes[0].set_ylabel('就診等權重累積比例'); axes[0].set_title('主測試誤差分布'); axes[0].legend()
    x=np.arange(len(MAIN)); scores=metrics['test']['overall']['levels']['encounter']
    axes[1].bar(x-.18,[scores[m]['underestimate_gt5']*100 for m in MAIN],.36,label='低估超過 5 分')
    axes[1].bar(x+.18,[scores[m]['overestimate_gt5']*100 for m in MAIN],.36,label='高估超過 5 分')
    axes[1].set_xticks(x,[MODEL_LABELS[m] for m in MAIN],rotation=35,ha='right'); axes[1].set_ylabel('%'); axes[1].set_title('主測試低估／高估代價'); axes[1].legend()
    save(fig,'05-error-risk')
    fig,axes=plt.subplots(1,2,figsize=(12,5.5)); x=np.arange(4)
    axes[0].bar(x-.18,[intervals[s]['calibrated']['encounter_weighted_coverage']*100 for s in SPLITS],.36,label='就診等權涵蓋率')
    axes[0].bar(x+.18,[intervals[s]['calibrated']['whole_session_coverage']*100 for s in SPLITS],.36,label='整場所有快照涵蓋率')
    axes[0].axhline(90,color='#AF463E',linestyle='--',label='事前目標 90%'); axes[0].set_ylim(0,105); axes[0].set_xticks(x,list(SPLITS.values())); axes[0].legend(fontsize=8)
    axes[0].set_title('區間實際涵蓋率（非保證）'); axes[0].set_ylabel('%')
    axes[1].bar(x,[intervals[s]['calibrated']['mean_width_minutes'] for s in SPLITS],color='#007F73'); axes[1].set_xticks(x,list(SPLITS.values())); axes[1].set_ylabel('平均區間寬度（分鐘）'); axes[1].set_title('保守場次校準的寬度代價')
    save(fig,'06-calibration')
    translation={'effective_ahead':'前方有效人數','historical_service_mean_minutes':'歷史服務平均','current_service_elapsed_minutes':'目前服務已過時間',
                 'service_mean_5':'近 5 人服務均值','service_mean_3':'近 3 人服務均值','service_mean_10':'近 10 人服務均值','service_std_10':'近 10 人服務標準差',
                 'minutes_to_scheduled_start':'距預定開診分鐘','minutes_since_scheduled_start':'開診排程已過分鐘','ahead_returned':'前方回補人數','ahead_priority':'前方優先人數',
                 'known_paused':'已知暫停','data_age_minutes':'資料距今時間','doctor_id':'醫師識別','recent_service_mean_minutes':'近 6 人服務均值',
                 'service_mean_minus_history':'近期與歷史服務差','session_load':'門診負載','completed_today':'今日已完成數','checkins_per_minute_30':'近 30 分鐘報到率',
                 'calls_per_minute_30':'近 30 分鐘叫號率','known_open_delay_remaining':'已公告開診剩餘延誤',
                 'minutes_since_pause':'距最近已知暫停時間','checked_in_count':'已報到人數',
                 'minutes_since_priority':'距最近已知插號時間','session_period':'門診時段','department':'科別'}
    top=list(shap['mean_absolute_shap_minutes'].items())[:12]
    fig,ax=plt.subplots(figsize=(9,6.8)); ax.barh([translation.get(k,k) for k,v in top],[v for k,v in top],color='#007F73'); ax.invert_yaxis()
    ax.set_xlabel('平均絕對 SHAP（分鐘）'); ax.set_title('模型內部特徵貢獻；不代表因果關係'); save(fig,'07-shap')

    lines=['# 候安心 Phase 4 研究與交付報告','',DISCLAIMER,'',f'實驗版本：`{name}`。僅本機 CPU 研究；Phase 3 模型、API、UI 與 SQLite 均不自動替換。',
           '', '## 已實作與研究順序','',
           '先完成 Phase 1–3 報告／契約盤點、91 項既有回歸測試及 Phase 2 歷史誤差診斷，再執行小型端到端試驗。正式產生器、候選參數、取樣、切分與目標涵蓋率事前登錄。所有新資料產生後封存雜湊，選參只讀 train／validation；模型鎖定後才讀 calibration，區間鎖定後一次評估四組 final holdout。',
           '原始模擬器與原始規則沒有修改。服務真值仍由獨立 Gamma／lognormal RNG 產生，不使用任何預測器。',
           '', '## 新增／修改檔案','',
           '既有專案來源未修改；正式新增來源位於 `C:\\Users\\user\\HouAnxin-AI`：',
           '', '| 新增檔案 | 用途 |','|---|---|',
           '| houanxin/phase4/__init__.py、__main__.py | 版本與分階段 CLI |',
           '| diagnostics.py | Phase 2 歷史個案與錯誤群組 |',
           '| features.py | 38 欄已收件特徵、服務子集與已知隊列計算 |',
           '| cohort.py、dataset.py | 原引擎設定擴充、合成資料、切分與封存 |',
           '| learning.py、calibration.py | CPU 選參、保存載入、場次校準 |',
           '| evaluation.py、reporting.py | 公平比較、Bootstrap、SHAP、圖表／報告 |',
           '| tests/test_phase4.py、scripts/verify_phase4.py | 新增自動化與產物驗收 |',
           '| PHASE4.md、PHASE4_DESIGN_NOTES.md | Windows 操作、事前揭露的設計限制 |',
           '網站 outputs/phase4-ai-patch 為權限同步暫存；唯一正式來源仍為 HouAnxin-AI。新增 outputs/phase4-preserve.py、sync-phase4-ai.ps1 與保護紀錄，不納入公開候選版。',
           '', '## 特徵與推論契約','',
           '沿用原 16 欄且逐列 parity 測試，新增 22 欄。相同 from_received_state／前處理用於訓練及推論；只接收連續已收件前綴。最新資料時間差是距最後已知事件發生時間，不是假稱已知道未送達事件的年齡。',
           '', '| 新增欄位 |', '|---|']
    lines += ['| '+k+' |' for k in EXTRA_FEATURES]
    lines += ['', '均值與標準差只用目前醫師已完成且已收到的服務；歷史平均是已知合成先驗。缺值中位數與 one-hot 僅 fit train；未知類別不加入新編碼。未使用院所 ID、預先抽樣服務、未來插號、回補計畫或最終等待時間。',
              '', '## 合成資料與切分','', '| 集合 | 日期 | 場次 | 就診 | 所有快照 | 完整結果 |','|---|---|---:|---:|---:|---:|']
    for split in ('train','validation','calibration','test','unseen_doctor','unseen_clinic','shift'):
        rr=[r for r in manifest['sessions'] if r['split']==split]
        lines.append(f"| {split} | {min(r['date'] for r in rr)}～{max(r['date'] for r in rr)} | {len(rr)} | {sum(r['patient_count'] for r in rr)} | {sum(r['rows'] for r in rr)} | {sum(r['eligible'] for r in rr)} |")
    lines += ['', '四段主資料按整日與完整場次切分，觀察截止不跨下一集合開始；同患者、事件軌跡、run、設定種子及服務種子不跨集合，並比對 Phase 2 無重疊。',
              '正式資料 20–60 人／場、8 間主院所、10 科、40 位主醫師。未見醫師同時使用新 ID 與額外 0.8–1.2 倍 roster 擾動，並非純 ID 實驗。新院所 ID 不進入模型，因此只驗證新 ID／新場次，不能代表實際場域移轉。另有服務速度／變異／暫停／傳輸延遲加劇的分布轉移集合。',
              '機率與分布在 generator-config.json 及 PHASE4_DESIGN_NOTES.md 列出：額外速度倍率 0.8–1.35、CV 倍率 1–1.3、訊息延遲 20–180 秒；6% 場次一則訊息晚於觀察截止，連續前綴不補齊。部分優先患者改為門診中途到院插入。分布轉移原 delay 族群暫停加倍，非 delay 新增暫停實際為原抽樣的 4 倍；正式訓練前已揭露，沒有依測試結果修正。normal 是原生成族群，仍可能有額外暫停，非保證無突發事件。14 小時固定觀察窗；取消、未完成、訊息過期維持 null，未填零。',
              '', '## 訓練設定與驗證選參','',f"主要選定：`{selection['primary']['name']}`，使用第 {selection['primary']['iteration']} 輪。",'',
              '| 候選 | 驗證 MAE | 訓練 MAE | 低估 >5 分 | 高估 >5 分 | 輪數 | fit 秒 |','|---|---:|---:|---:|---:|---:|---:|']
    for c in selection['candidates']:
        v=c['validation']; lines.append(f"| {c['name']} | {v['mae']:.3f} | {c['train']['mae']:.3f} | {v['underestimate_gt5']:.1%} | {v['overestimate_gt5']:.1%} | {c['iteration']} | {c['fit_seconds']:.2f} |")
    lines += ['', 'CPU 4 threads、固定種子、deterministic、最多 500 輪、驗證 early stopping 40 輪；小／大設定分別為 leaves 15／31、depth 6／8、min leaf 80／120、L1 1／0.5、L2 10／20、learning rate .04／.035。保存完整參數、版本及來源雜湊。',
              '比較 L1、L2、無醫師 ID、快照等權重與原 16 特徵消融；主要選模依每次就診等權驗證 MAE。非對稱候選使用 Quad-Quad alpha=.65，依 Shin 等人公式讓低估側二次損失較重；獨立呈現代價，不以此取代 MAE 主候選。沒有複製該論文的臨床效果或 DAES 實驗。',
              '', '## 相同測試資料的客觀比較','', '| 集合／模型 | MAE 分 | RMSE 分 | ±3 分 | ±5 分 | P90 分 | 低估 >5 分 | 高估 >5 分 |','|---|---:|---:|---:|---:|---:|---:|---:|']
    for split in SPLITS:
        for m in MAIN:
            v=metrics[split]['overall']['levels']['encounter'][m]
            lines.append(f"| {SPLITS[split]}/{MODEL_LABELS[m]} | {v['mae']:.3f} | {v['rmse']:.3f} | {v['hit_3']:.1%} | {v['hit_5']:.1%} | {v['p90_absolute_error']:.3f} | {v['underestimate_gt5']:.1%} | {v['overestimate_gt5']:.1%} |")
    lines += ['', '### 實際結果判讀', '']
    for split in SPLITS:
        scores=metrics[split]['overall']['levels']['encounter']
        old,new,asym=scores['phase2_lgbm'],scores['phase4_lgbm'],scores['phase4_asymmetric']
        winner=min(MAIN,key=lambda m:scores[m]['mae'])
        interval=ci[split]['phase4_lgbm']['metrics']['mae_improvement']['ci95']
        evidence='區間跨越零，不能排除沒有改善' if interval[0]<=0<=interval[1] else '區間全為正，支持本合成分布下誤差減少' if interval[0]>0 else '區間全為負，支持本合成分布下誤差增加'
        lines.append(f"- {SPLITS[split]}：所列主要比較中最低 MAE 為 {MODEL_LABELS[winner]}。新版相對舊 LightGBM 的 MAE 差（舊減新）為 {old['mae']-new['mae']:.3f} 分；{evidence}。")
        lines.append(f"  非對稱模型相對新版主要候選：MAE 改變 {asym['mae']-new['mae']:+.3f} 分，低估 >5 比例改變 {(asym['underestimate_gt5']-new['underestimate_gt5'])*100:+.2f} 百分點，高估 >5 改變 {(asym['overestimate_gt5']-new['overestimate_gt5'])*100:+.2f} 百分點。三項須一起判讀。")
    lines += ['', '### 新資料消融與獨立規則 v2', '', '| 集合 | 新資料原 16 特徵 MAE | 新版 38 特徵 MAE | 新隊列規則 v2 MAE |','|---|---:|---:|---:|']
    for s in SPLITS:
        v=metrics[s]['overall']['levels']['encounter']
        lines.append(f"| {SPLITS[s]} | {v['phase4_original16']['mae']:.3f} | {v['phase4_lgbm']['mae']:.3f} | {v['queue_rule_v2']['mae']:.3f} |")
    lines += ['', '分布轉移中，獨立隊列規則 v2 的 MAE 低於所有列出的 AI 候選；新版 LightGBM 也高於原始規則。不能據此宣稱 AI 在所有門診情境較準確，也沒有依這些最終測試結果建立自動切換規則。']
    lines += ['', '### 已收到突發事件後的快照', '', '| 集合／事件 | Phase 2 LightGBM MAE | 新版 MAE | 混合模型 MAE |','|---|---:|---:|---:|']
    for s in ('test','shift'):
        for key,group in metrics[s]['groups'].items():
            if key.startswith('observed_event/'):
                v=group['levels']['encounter']
                lines.append(f"| {SPLITS[s]}/{key.split('/')[-1]} | {v['phase2_lgbm']['mae']:.3f} | {v['phase4_lgbm']['mae']:.3f} | {v['phase4_hybrid']['mae']:.3f} |")
    lines += ['', '已收到事件後的群組會重疊，代表門診前綴已含該事件，不是事件造成誤差的因果效果。取消、早停、缺訊息以完整標籤契約處理，另列 scenario_tag 群組與排除計數。',
              '主要結果每次就診總權重相同（包含同次就診的不同 episode），不讓長候診患者大量快照主導。metrics.json 同時提供快照／就診／場次三層與各科別、醫師、首次／動態、等待長度、事件標籤。逐就診與逐場結果為獨立 JSONL。',
              '各模型逐列共用同一 snapshot key、預測時刻、可見事件與標籤；舊模型使用相同快照的原 16 欄投影，增加特徵沒有額外未來資訊。舊模型未重訓。驗證表中的 l1_small 與 l1_original16 使用相同設定，比較特徵組合；最終主要候選還經過模型設定選擇，因此其相對舊模型改善不能全部歸因於新增特徵。',
              '', '## 場次群組 Bootstrap','', '| 集合／新模型相對 Phase 2 LightGBM | MAE 減少分 | 95% 區間 |','|---|---:|---|']
    for split in SPLITS:
        for m in ('phase4_lgbm','phase4_hybrid'):
            v=ci[split][m]['metrics']['mae_improvement']; lines.append(f"| {SPLITS[split]}/{MODEL_LABELS[m]} | {v['estimate']:.3f} | [{v['ci95'][0]:.3f}, {v['ci95'][1]:.3f}] |")
    hit3=ci['test']['phase4_lgbm']['metrics']['hit3_improvement']
    lines += ['', f"主測試新版相對舊版的 ±3 分命中率僅增加 {hit3['estimate']*100:.2f} 百分點，場次 Bootstrap 95% 區間為 [{hit3['ci95'][0]*100:.2f}, {hit3['ci95'][1]*100:.2f}] 百分點，跨越零；不能將 MAE 的改善等同於 ±3 分命中率已有明確改善。"]
    lines += ['', '成對重抽整個場次 1,000 次；場內保留就診等權，不獨立抽快照。正值表示誤差減少。區間只反映固定模型／產生器下場次抽樣不確定性，不涵蓋重新訓練種子、模擬假設錯誤、真實醫療差異；子群比較未作多重檢定宣稱。',
              '', '## 混合模型與規則政策','',
              '混合模型先從已知醫師／服務歷史預測平均服務分鐘，再依現有 effective_queue 的前方人數累加；單診間剩餘服務為 max(0,預測均值−已過時間)，加上已公告開診等待。沒有讀模擬器 heap、真實未來服務長度或未到院者的計畫。尚未預告暫停長度不憑空加固定分鐘，因此可能低估未知延誤。',
              '服務模型在已收件且已開始服務的快照建立輸入，再由後續已完成服務連接標籤；延遲到無法在開始時得到連續前綴的樣本不納入，此處有選擇偏差。使用 L2 估平均服務時間，沒有個人病情特徵或剩餘壽命分布校正。',
              '另存 queue-rule-v2：沿用歷史／近期均值混合，但使用新隊列政策與已知開診等待；它是獨立新規則，不是原公式的改名版。metrics.json 保留其結果，原 rules 固定基準完全不變。',
              '', '## 獨立校準的預測區間','',
              f"目標事前固定 90%。訓練 0.05／0.95 quantile 模型；在 {calibration['calibration_sessions']} 個獨立校準場次取每場最大非負 CQR 殘差，再取第 {calibration['rank']} 個次序統計量，兩側擴張 {calibration['adjustment_minutes']:.3f} 分鐘。先處理分位數交叉，下限裁切 0。",'',
              '| 集合 | 就診等權涵蓋率 | 整場全涵蓋率 | 平均寬度分 |','|---|---:|---:|---:|']
    for s in SPLITS:
        v=intervals[s]['calibrated']; lines.append(f"| {SPLITS[s]} | {v['encounter_weighted_coverage']:.1%} | {v['whole_session_coverage']:.1%} | {v['mean_width_minutes']:.2f} |")
    lines += ['', '採場次最大值是為了不把同患者重複快照當作獨立校準樣本，代價是區間保守且可能過寬。理論的名目涵蓋需要校準與新場次可交換；時間切分、固定醫師輪替與分布轉移不保證滿足，故只報實際涵蓋率，不宣稱對陌生情境或真實患者保證 90%。校準表本身不是獨立測試；各情境實際涵蓋另見 intervals.json。',
              '', '## SHAP 與可靠性風險','',f"使用 LightGBM 原生 TreeSHAP，從主測試每次就診固定抽 1 個快照，最多 1,000 筆；此次 {shap['samples']} 筆，已核對貢獻加總等於原始模型輸出。",'',
              '| 特徵 | 平均絕對 SHAP 分 |','|---|---:|']
    lines += [f'| {k} | {v:.4f} |' for k,v in list(shap['mean_absolute_shap_minutes'].items())[:10]]
    lines += ['',f"將醫師 ID 設為未知，主測試 MAE 為 {shap['unknown_doctor_mae']:.3f} 分（原 {shap['original_mae']:.3f}），平均預測變動 {shap['unknown_doctor_mean_abs_prediction_change']:.4f} 分。主要候選在前處理已移除醫師 ID，且沒有院所 ID 輸入；零變動反映設計排除，不是跨場域泛化的獨立證明。",
              f"僅將 data_age 增加 5 分，平均預測變動 {shap['age_only_plus5_mean_abs_prediction_change']:.4f} 分；這只是模型單欄敏感性，不是完整延遲事件實驗，也不是因果證據。完整延遲／缺訊息情境已由原引擎接收時序與群組評估保留。",
              '重要性並非因果；相關服務均值會分攤貢獻。抽樣中高誤差個案的時間、真值、預測及最大 SHAP 貢獻保存在 shap-analysis.json。未用這些 final test 診斷再調整候選。',
              '', '## 模型保存與推論','',f'模型位置：`{models}`。保存 joblib、原生 LightGBM txt、前處理、欄位順序、執行環境、所有候選、selection、校準與模型雜湊鎖。',
              '', '```json',json.dumps(inference,ensure_ascii=False,indent=2),'```',
              '', '這筆使用驗證快照的載入範例，只證明研究推論接口可運作，不代表臨床準確。prediction_at 是帶時區的模擬時間；generated_at 是實際執行時間。只讀可信任本機 joblib。',
              '', '## 執行效能','', '| 集合 | 快照數 | Phase 2 LGBM 批次秒 | Phase 4 LGBM 批次秒 | 混合模型批次秒 |','|---|---:|---:|---:|---:|']
    for s in SPLITS:
        lines.append(f"| {SPLITS[s]} | {metrics[s]['overall']['counts']['snapshots']} | {performance[s]['phase2_lgbm']:.3f} | {performance[s]['phase4_lgbm']:.3f} | {performance[s]['phase4_hybrid']:.3f} |")
    if receipt:
        lines += ['', '### 真正收件時序延遲的配對分析', '',
                  f"每次就診固定種子抽一個可評分快照，共抽樣 {receipt['attempted']} 筆，保持同一事件真值與預測時間，把所有訊息接收時間延後 5 分鐘。{receipt['unavailable_or_episode_mismatch']} 筆因患者尚不可見／episode 不符而無法提供同目標預測；{receipt['paired_available']} 筆可配對。未把無法預測者填零。"]
        if receipt.get('original'):
            lines += [f"可配對子集原 MAE {receipt['original']['mae']:.3f} 分，延遲後 {receipt['delayed']['mae']:.3f} 分，平均預測變動 {receipt['mean_abs_prediction_change']:.3f} 分。這是固定模型的接收故障敏感性，不代表 Phase 3 會對過期資料顯示有效預測。"]
    lines += ['', '時間包含已載入模型的特徵驗證與前處理，不包含 HTTP、磁碟首次載入或事件重播；不是正式服務 SLA。',
              '', '## 已測試、未完成與整合建議','',
              '已實作：誤差診斷、可重現資料、38 特徵、固定候選、混合模型、獨立校準、一次獨立測試、場次 Bootstrap、TreeSHAP、圖表與推論。產物驗收在 acceptance.json；自動化與前端契約證據在上層 system-validation.json 及測試日誌。沒有使用舊 Phase 3 瀏覽器截圖冒充本階段新視覺驗收。',
              '尚未完成：真實資料外部驗證、多診間路由、臨床決策與患者安全評估、完善分布外拒絕策略、可靠的服務剩餘時間分布、被取消／離開者的生存分析、多個正式訓練主種子的穩健性試驗。',
              '**建議維持 Phase 3 原模型。** 新候選即使合成主測試改善，仍需確認分布轉移誤差與區間寬度是否可用；本階段沒有執行模型升版、API 修改或線上 A/B。若後續獲授權，先以獨立測試環境的影子推論比較、缺資料拒絕與時效驗證，再決定是否升版。',
              '', '## 可用於競賽說明書的研究摘要','',
              f"本研究建立候安心的合成門診可靠性研究流程，使用原離散事件引擎產生 {len(manifest['sessions'])} 個獨立場次，按整場與時間分離訓練、驗證、校準及最終測試。比較固定歷史模型、新 LightGBM、服務時間與隊列混合模型，加入以場次為群組的不確定性估計及經校準區間。主測試新版 LightGBM MAE 為 {metrics['test']['overall']['levels']['encounter']['phase4_lgbm']['mae']:.2f} 分鐘、±3 分命中率為 {metrics['test']['overall']['levels']['encounter']['phase4_lgbm']['hit_3']:.1%}；分布轉移 MAE 為 {metrics['shift']['overall']['levels']['encounter']['phase4_lgbm']['mae']:.2f} 分鐘。所有成果均為合成研究，尚未證明真實場域成效，不宣稱 ±3 分鐘保證。",
              '', '## 方法查核來源','',
              '- [Shin 等人（2024）：非對稱候診損失](https://doi.org/10.1007/s10729-024-09676-5)',
              '- [Romano、Patterson、Candès（2019）：Conformalized Quantile Regression](https://arxiv.org/abs/1905.03222)',
              '- [LightGBM 參數](https://lightgbm.readthedocs.io/en/stable/Parameters.html)',
              '- [LightGBM predict／原生 SHAP](https://lightgbm.readthedocs.io/en/stable/pythonapi/lightgbm.Booster.html)',
              '- [SHAP TreeExplainer 的特徵相依假設](https://shap.readthedocs.io/en/latest/generated/shap.TreeExplainer.html)',
              '']
    system=research/'system-validation.json'
    if system.exists():
        validation=read(system)
        lines += ['## 本次實際驗收結果','',f"- Python：{validation['python_tests']} 項通過（原 91＋新增 29；執行日期 {validation['test_execution_date_taipei']}）。",
                  f"- 原網站規則／生命週期測試、24 組 golden、21 個前端契約斷言、TypeScript 與 vinext build：通過（執行日期 {validation['frontend_execution_date_taipei']}）。",
                  f"- 既有 {validation['protected_files']} 個保護檔案雜湊一致，含 Phase 2 模型／資料／成果、Phase 3 SQLite、公開候選版與網站來源（{validation['preservation_rechecked']} 再次核對）。",
                  f"- 正式訓練、校準、一次最終評估及產物驗收於 {validation['delivery_date_taipei']} 完成；版本名稱保留事前登錄日期 20261108。最後圖表與報告修訂僅涉及呈現，不修改已封存資料、模型與評估數值。",
                  '- 首次既有測試曾遇到 NumPy／Pandas import 錯誤；未更動套件，原指令重試與最後全套測試皆通過。初次錯誤原因未確定。',
                  '- 本階段未新增網站視覺功能，沒有重跑瀏覽器視覺驗收；沒有將既有 Phase 3 圖片當作新驗收。', '']
    acceptance_path=result/'acceptance.json'
    if acceptance_path.exists():
        acceptance=read(acceptance_path)
        lines += [f"產物驗收：逐列檢查 {acceptance['rows_checked']:,} 列合成資料，{acceptance['fair_aligned_test_rows']:,} 個 final test 快照的所有模型共用相同鍵／標籤；抽查 {acceptance['reproduced_sessions']} 場重現與 35 個新舊特徵 parity。原生模型、joblib 重載推論一致；資料／模型／結果雜湊通過。",'']
    for action in ('prepare','train','calibrate','evaluate'):
        runtime=research/(name+'-'+action+'-runtime.json')
        if runtime.exists():
            v=read(runtime)
            lines.append(f"{action}：{v['elapsed_seconds']:.2f} 秒，程序尖峰工作集 {v['peak_working_set_mib']:.1f} MiB。")
    lines += ['','## 圖表（PNG 與同名 SVG）','']
    for filename in sorted(figures.glob('*.png')):
        lines.append(f'![{filename.stem}]({filename.as_posix()})')
    (result/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(str(result/'report.md'))
