"""Retrospective diagnosis ONLY; future-event annotations never enter X."""
from collections import Counter, defaultdict
import json
from pathlib import Path

from ..phase2.dataset import load_rows, write_json, file_hash
from ..phase2.rules import observed_inputs, effective_queue as legacy_queue
from ..replay import apply_event, empty_state, effective_queue, ordered_events
from ..schemas import parse_time
from . import DISCLAIMER


def diagnose(root, output):
    root, output = Path(root), Path(output)
    output.mkdir(parents=True, exist_ok=False)
    data = root / 'data/phase2/phase2-study-20261107'
    results = root / 'results/phase2-study-20261107'
    report = {}
    for split in ('test', 'ood'):
        predictions = load_rows(results / f'{split}-predictions.jsonl')
        rows = [r for r in load_rows(data / f'{split}.jsonl') if r['eligible_for_training']]
        if len(rows) != len(predictions):
            raise AssertionError('Historical prediction alignment')
        counts = Counter(r['metadata']['encounter_id'] for r in rows)
        groups, cases, session = defaultdict(lambda: [0., 0., 0., 0., 0]), [], None
        for row, p in zip(rows, predictions):
            meta, f = row['metadata'], row['features']
            if meta != p['metadata'] or row['target']['remaining_wait_minutes'] != p['actual_wait_minutes']:
                raise AssertionError('Historical row mismatch')
            if session != meta['session_id']:
                session = meta['session_id']
                events = ordered_events(load_rows(data / 'sessions' / session / 'events.jsonl'))
                state, index = empty_state(), 0
            while index < meta['known_event_sequence']:
                apply_event(state, events[index]); index += 1
            actual = p['actual_wait_minutes']
            pred = p['predicted_minutes']['lightgbm']
            error = pred - actual
            moment, called = parse_time(meta['prediction_at']), parse_time(row['target']['next_called_at'])
            queue = effective_queue(state)
            old = legacy_queue(observed_inputs(state, f))
            ticket = state['patients'][meta['encounter_id']]['ticket']
            legacy_ahead = next(i for i, x in enumerate(old) if x['ticket'] == ticket)
            mismatch = legacy_ahead != f['effective_ahead']
            stale = index < len(events) and parse_time(events[index].occurred_at) <= moment < parse_time(events[index].recorded_at)
            future_types = sorted({e.event_type for e in events[index:]
                                   if moment < parse_time(e.occurred_at) <= called and e.event_type in
                                   {'DOCTOR_PAUSED', 'PRIORITY_INSERTED', 'RECHECKED_IN', 'OVERDUE', 'DOCTOR_CHANGED'}})
            durations = [c['active_service_minutes'] for c in state['completions']]
            abrupt = len(durations) >= 6 and abs(sum(durations[-3:])/3 - sum(durations[-6:-3])/3) > f['historical_service_mean_minutes'] * .5
            tags = ['overall', 'family/' + meta['family'], 'clinic/' + meta['clinic_id'], 'doctor/' + meta['doctor_id']]
            tags += ['scenario/' + t for t in meta['tags']]
            for flag, yes in [('queue_policy_mismatch', mismatch), ('received_gap', stale), ('not_open', not state['session']['opened']),
                              ('future_disruption_before_call', bool(future_types)), ('recent_speed_shift', abrupt),
                              ('returned_patient', meta['queue_episode'] > 1)]:
                tags.append(flag + '/' + str(yes))
            weight = 1 / counts[meta['encounter_id']]
            for tag in tags:
                g = groups[tag]; g[0] += weight; g[1] += weight*abs(error)
                g[2] += weight*(error < -5); g[3] += weight*(error > 5); g[4] += 1
            cases.append({'metadata': meta, 'actual': actual, 'predicted': pred, 'signed_error': error,
                          'absolute_error': abs(error), 'effective_ahead': f['effective_ahead'], 'legacy_ahead': legacy_ahead,
                          'queue_policy_mismatch': mismatch, 'received_gap': stale, 'not_open': not state['session']['opened'],
                          'recent_speed_shift': abrupt, 'retrospective_future_disruptions': future_types})
        selected = sorted(cases, key=lambda x: -x['absolute_error'])[:20]
        under = sorted((c for c in cases if c['signed_error'] < -5), key=lambda x: x['signed_error'])[:10]
        report[split] = {'rows': len(rows), 'encounters': len(counts),
                        'groups': {k: {'effective_encounter_weight': g[0], 'mae': g[1]/g[0], 'under_gt5': g[2]/g[0],
                                       'over_gt5': g[3]/g[0], 'snapshots': g[4]} for k, g in sorted(groups.items())},
                        'largest_errors': selected, 'largest_underestimates': under,
                        'input_hashes': {str(p): file_hash(p) for p in (data/f'{split}.jsonl', results/f'{split}-predictions.jsonl')}}
    write_json(output/'diagnosis.json', report)
    lines = ['# Phase 2 誤差原因診斷（訓練前）', '', DISCLAIMER, '',
             '本報告只重用已公開於本地的歷史測試預測；不是新的獨立驗證，不重新選擇 Phase 2 模型。',
             '組別權重沿用整體每次就診等權重再在組內正規化。各標籤會重疊，不能相加或視為因果比例。', '',
             '| 歷史集合／群組 | MAE 分 | 低估 >5 分 | 高估 >5 分 | 快照 |', '|---|---:|---:|---:|---:|']
    for split, result in report.items():
        for tag in ('overall', 'family/normal', 'family/delay', 'family/complex', 'family/unstable',
                    'queue_policy_mismatch/True', 'received_gap/True', 'not_open/True',
                    'future_disruption_before_call/True', 'recent_speed_shift/True', 'returned_patient/True'):
            if tag in result['groups']:
                g = result['groups'][tag]
                lines.append(f"| {split}/{tag} | {g['mae']:.3f} | {g['under_gt5']:.1%} | {g['over_gt5']:.1%} | {g['snapshots']} |")
    lines += ['', '## 原因判讀', '',
        '- A 複雜關係：單靠殘差無法判定模型學不會；用新增特徵與固定驗證集的消融比較，不能斷言是演算法上限。',
        '- B 分布不足：既有 OOD 同時改變速度、變異、暫停與醫師 ID；需新的分離情境，不能將差異全歸因於陌生醫師。',
        '- C 特徵不足：16 欄未含預定開診倒數、已觀測事件頻率、前方回補／優先人數。未開診分組是檢查此限制的證據，但不是加入特徵後必然改善的保證。',
        '- D 隊列規則：逐快照對照原規則排序與引擎 effective_queue，mismatch 群組為直接證據；原規則保留不改公式。',
        '- E 延遲：received_gap 指實際已發生但連續前綴尚未收到，診斷可查實際軌跡，模型不可使用此事後旗標。',
        '- F 未來突發事件：只在診斷標註預測至叫號間的事件，不加入 X。這些事件仍需預測其風險，不能要求點估計預知每次發生。',
        '- 近期速度突變以已完成最近 3 位與前 3 位均值差超過歷史平均一半定義。單次隨機長服務仍可能無可用前兆。',
        '- 未取得完整叫號結果的患者在原點預測評估中排除；此選擇偏差持續存在。', '', '## 最大誤差個案', '',
        '| 集合／就診 | 預測時間 | 真值分 | 預測分 | 誤差分 | 事後突發事件 |', '|---|---|---:|---:|---:|---|']
    for split, result in report.items():
        for c in result['largest_errors'][:5]:
            lines.append(f"| {split}/{c['metadata']['encounter_id']} | {c['metadata']['prediction_at']} | {c['actual']:.2f} | {c['predicted']:.2f} | {c['signed_error']:.2f} | {','.join(c['retrospective_future_disruptions']) or '無'} |")
    lines += ['', '完整個案、低估個案、各院所／醫師與事件群組數值見 diagnosis.json。', '',
              '方法參考：[Shin 等人（2024）](https://doi.org/10.1007/s10729-024-09676-5)。本研究不借用其醫院資料或準確率。']
    (output/'report.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    return {s: r['groups']['overall'] for s, r in report.items()}
