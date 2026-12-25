'use client';

import { useState } from 'react';
import {
  AuthGate,
  ErrorBanner,
  Header,
  Panel,
  Selection,
  SessionStrip,
  useCatalog,
  usePrivateResource,
  useSelection,
} from '@/components/phase3/shared';
import {
  api,
  PUBLIC_REVIEWER,
  padTicket,
  predictionComparison,
  pauseSimulation,
  eventBlockedReason,
  eventLabels,
  eventTarget,
  eventResult,
  sourceLabel,
  post,
  revision,
  statusLabels,
  timeLabel,
  type Analysis,
  type EventRecord,
} from '@/lib/phase3-api';

const eventTypes = [
  ['delay_open', '醫師延遲開診'],
  ['pause', '醫師臨時離開'],
  ['resume', '醫師恢復看診'],
  ['priority', '特殊患者優先插入'],
  ['overdue', '患者過號'],
  ['recheck_in', '過號重新報到'],
  ['mass_check_in', '大量患者報到'],
  ['close', '門診提前結束'],
  ['transmission_delay', '資料傳輸延遲'],
  ['change_doctor', '臨時更換醫師'],
];
const scenarios = { A: '正常門診', B: '醫師臨時延誤', C: '過號與優先插號' };
const metricLabel: Record<string, string> = {
  lightgbm: 'LightGBM',
  random_forest: 'Random Forest',
  rules: '原始規則 v1',
};

function SimulationWorkspace() {
  const catalog = useCatalog();
  const selection = useSelection(catalog.clinics);
  const { session, clinic } = selection;
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [confirmReset, setConfirmReset] = useState<{
    session: string;
    run: string;
    version: number;
  } | null>(null);
  const [watchTicket, setWatchTicket] = useState(42);
  const [pendingEvent, setPendingEvent] = useState<{
    session: string;
    run: string;
    version: number;
    body: Record<string, unknown>;
    label: string;
  } | null>(null);
  const [scenario, setScenario] = useState('A');
  const [seed, setSeed] = useState('42');
  const [step, setStep] = useState('60');
  const [kind, setKind] = useState('pause');
  const [minutes, setMinutes] = useState('5');
  const [seconds, setSeconds] = useState('30');
  const [encounter, setEncounter] = useState('');
  const [doctor, setDoctor] = useState('');
  const analysis = usePrivateResource<Analysis>(
    session ? `/simulation/sessions/${session.session_id}/analysis` : null,
    session?.state_version,
  );
  const events = usePrivateResource<{ events: EventRecord[] }>(
    session ? `/simulation/sessions/${session.session_id}/events` : null,
    session?.state_version,
  );
  const unavailable =
    busy ||
    !!catalog.error ||
    !session ||
    catalog.now >= Date.parse(session.expires_at);
  const targets =
    session?.patients.filter((p) =>
      kind === 'overdue'
        ? p.status === 'called'
        : kind === 'recheck_in'
          ? p.status === 'overdue'
          : p.status === 'waiting',
    ) ?? [];
  const selectedPatient =
    targets.find((p) => p.encounter_id === encounter) ?? targets[0];
  const unreported =
    session?.patients.filter((p) =>
      ['registered', 'arrived'].includes(p.status),
    ) ?? [];
  const selectedDoctor = session?.available_doctors.includes(doctor)
    ? doctor
    : (session?.available_doctors.find(
        (d) => !session.doctor_ids.includes(d),
      ) ?? session?.available_doctors[0]);
  const numbers =
    analysis.data?.run_id === session?.run_id ? analysis.data : undefined;
  const watched =
    session?.patients.find((p) => p.ticket === watchTicket) ??
    session?.queue.at(-1) ??
    session?.patients[0];
  const comparison = predictionComparison(
    watched,
    session,
    !!catalog.error,
    catalog.now,
  );
  const blocked = session ? eventBlockedReason(kind, session) : '';

  async function perform(work: () => Promise<unknown>, success: string) {
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const result = await work();
      setMessage(typeof result === 'string' ? result : success);
    } catch (err) {
      setError(err instanceof Error ? err.message : '操作失敗');
    } finally {
      await catalog.refresh();
      setBusy(false);
    }
  }
  function control(operation: string, values: Record<string, unknown> = {}) {
    if (!session) return;
    void perform(
      () =>
        operation === 'pause'
          ? pauseSimulation(session)
          : post(`/simulation/sessions/${session.session_id}/control`, {
              ...revision(session),
              operation,
              ...values,
            }),
      '模擬控制已儲存。',
    );
  }
  function inject(event: React.FormEvent) {
    event.preventDefault();
    if (!session) return;
    const values: Record<string, unknown> = {};
    if (['priority', 'overdue', 'recheck_in'].includes(kind))
      values.encounter_id = selectedPatient?.encounter_id;
    if (kind === 'delay_open') values.minutes = Number(minutes);
    if (kind === 'transmission_delay') values.seconds = Number(seconds);
    if (kind === 'mass_check_in')
      values.encounter_ids = unreported.map((p) => p.encounter_id);
    if (kind === 'change_doctor') values.doctor_id = selectedDoctor;
    const body = { ...revision(session), kind, ...values };
    if (['close', 'change_doctor'].includes(kind)) {
      setPendingEvent({
        session: session.session_id,
        run: session.run_id,
        version: session.state_version,
        body,
        label: eventTypes.find(([id]) => id === kind)![1],
      });
      return;
    }
    submitEvent(session.session_id, body);
  }
  function submitEvent(sessionId: string, body: Record<string, unknown>) {
    void perform(
      () => post(`/simulation/sessions/${sessionId}/events`, body),
      '事件已注入，後端已依更新狀態重新產生預測。',
    );
  }
  function create(event: React.FormEvent) {
    event.preventDefault();
    if (!clinic) return;
    void perform(async () => {
      const result = await post<{ session_id: string }>(
        '/simulation/sessions',
        {
          command_id: crypto.randomUUID(),
          clinic_id: clinic.id,
          scenario,
          seed: Number(seed),
        },
      );
      selection.setSessionId(result.session_id);
    }, '已建立獨立的合成門診場次。');
  }
  async function exportRun() {
    if (!session) return;
    await perform(async () => {
      const data = await api(
        `/simulation/sessions/${session.session_id}/export`,
      );
      const url = URL.createObjectURL(
        new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }),
      );
      const link = document.createElement('a');
      link.href = url;
      link.download = `houanxin-${session.run_id}.json`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }, '實驗資料已匯出，內含合成事件與預測紀錄，請保存在私有研究目錄。');
  }
  return (
    <>
      <p className="eyebrow">模擬展示 · 模擬資料</p>
      <h1>候安心｜智慧門診模擬控制中心</h1>
      <p className="p3-subtitle">
        由 Python
        推進時間與門診事件，再使用保存的模型重新推論。此處的分析來自本次互動模擬。
      </p>
      <ErrorBanner message={catalog.error} />
      <Selection clinics={catalog.clinics} {...selection} />
      {!session && !catalog.error && (
        <p className="p3-message" role="status">
          正在載入模擬場次…
        </p>
      )}
      {session && (
        <>
          <SessionStrip session={session} />
          {(session.stale || catalog.now >= Date.parse(session.expires_at)) && (
            <p className="p3-error" role="alert">
              資料尚未同步或已過期，暫停顯示有效 AI
              預測。若為傳輸延遲，可單步推進時鐘等待收件。
            </p>
          )}
          <div className="p3-metrics p3-overview">
            <div className="p3-metric">
              <small>目前叫號</small>
              <strong>{padTicket(session.current_ticket)}</strong>
              <small>
                {session.waiting_count} 人有效候診 ·{' '}
                {session.overdue_count ?? 0} 人過號
              </small>
            </div>
            <div className="p3-metric">
              <small>門診狀態</small>
              <strong className="!text-xl">
                {session.closed
                  ? '門診已結束'
                  : session.paused
                    ? '醫師暫停'
                    : session.opened
                      ? '已開診'
                      : '等待開診'}
              </strong>
              <small>{session.notices[0]?.message ?? '目前沒有門診通知'}</small>
            </div>
            <div className="p3-metric">
              <small>指定患者預測狀態</small>
              <strong className="!text-xl">
                {comparison
                  ? sourceLabel(watched!.prediction.source)
                  : '暫無有效預測'}
              </strong>
              <small>
                掛號 {padTicket(watched?.ticket ?? null)} · 狀態版本{' '}
                {session.state_version}
              </small>
            </div>
          </div>
          <Panel title="AI 預測變化" className="p3-comparison">
            <div className="p3-comparison-heading">
              <label>
                觀察患者
                <select
                  aria-label="觀察患者"
                  value={watched?.ticket ?? ''}
                  onChange={(e) => setWatchTicket(Number(e.target.value))}
                >
                  {session.patients.map((p) => (
                    <option key={p.encounter_id} value={p.ticket}>
                      {padTicket(p.ticket)} · {statusLabels[p.status]}
                    </option>
                  ))}
                </select>
              </label>
              <p className="p3-muted">
                原本預測 → 注入事件 → 後端更新 → 最新預測
                <br />
                比較值來自資料庫，同一就診階段與模型；重新整理仍可查閱。
              </p>
            </div>
            <div className="p3-metrics" aria-live="polite">
              <div className="p3-metric">
                <small>更新前預估</small>
                <strong data-testid="prediction-before">
                  {comparison?.previous == null
                    ? '—'
                    : `${comparison.previous.toFixed(1)} 分`}
                </strong>
                <small>
                  {comparison?.previous == null
                    ? '尚無可比較的前一筆'
                    : `版本 ${watched?.prediction.previous_state_version} · ${timeLabel(watched?.prediction.previous_generated_at)}`}
                </small>
              </div>
              <div className="p3-metric">
                <small>更新後預估</small>
                <strong data-testid="prediction-after">
                  {comparison ? `${comparison.current.toFixed(1)} 分` : '—'}
                </strong>
                <small>
                  {comparison
                    ? sourceLabel(watched!.prediction.source)
                    : watched
                      ? statusLabels[watched.status]
                      : '尚未選擇患者'}
                </small>
              </div>
              <div className="p3-metric">
                <small>預測變化</small>
                <strong data-testid="prediction-delta">
                  {comparison?.delta == null
                    ? '—'
                    : `${comparison.delta > 0 ? '+' : ''}${comparison.delta.toFixed(1)} 分`}
                </strong>
                <small>
                  {comparison?.delta === 0
                    ? '已重新推論，數值維持相同'
                    : '正值為增加，負值為減少'}
                </small>
              </div>
            </div>
            <p className="p3-muted mt-4">
              最近已套用事件：
              {session.notices[0]
                ? `${session.notices[0].message} · ${timeLabel(session.notices[0].occurred_at)}（模擬時間）`
                : '尚無事件'}
              。這是前後觀察，不代表單一事件的因果效果。
            </p>
            <p className="p3-model-meta">
              模型版本：
              {comparison
                ? watched?.prediction.model_version
                : '目前無有效模型結果'}
              <br />
              預測產生時間：{timeLabel(watched?.prediction.generated_at)} ·
              預測時點（模擬）：{timeLabel(watched?.prediction.prediction_at)}
            </p>
            {!comparison && (
              <p className="p3-message">
                {catalog.error
                  ? '服務連線中斷，請恢復連線後再比較。'
                  : session.stale
                    ? '資料傳輸中，收到完整事件前不顯示候診預估。'
                    : (watched?.prediction.reason ??
                      '患者不在有效候診流程或資料不足。')}
              </p>
            )}
          </Panel>
          <Panel title="模擬時鐘與叫號">
            <div className="p3-actions">
              <button
                className="p3-button"
                disabled={
                  unavailable ||
                  session.control_status === 'running' ||
                  session.closed
                }
                onClick={() => control('start', { dispatch_mode: 'automatic' })}
              >
                啟動自動模擬
              </button>
              <button
                className="p3-button secondary"
                disabled={unavailable || session.control_status !== 'running'}
                onClick={() => control('pause')}
              >
                暫停模擬
              </button>
              <button
                className="p3-button secondary"
                disabled={
                  unavailable ||
                  session.control_status === 'running' ||
                  session.closed
                }
                onClick={() => control('resume')}
              >
                恢復模擬
              </button>
              <button
                className="p3-button secondary"
                disabled={unavailable}
                onClick={() =>
                  control('mode', {
                    dispatch_mode:
                      session.dispatch_mode === 'manual'
                        ? 'automatic'
                        : 'manual',
                  })
                }
              >
                {session.dispatch_mode === 'manual'
                  ? '切換自動叫號'
                  : '切換手動叫號'}
              </button>
              <button
                className="p3-button danger"
                disabled={unavailable}
                onClick={() =>
                  setConfirmReset({
                    session: session.session_id,
                    run: session.run_id,
                    version: session.state_version,
                  })
                }
              >
                重新開始
              </button>
            </div>
            {confirmReset && (
              <div className="p3-message">
                <p className="mb-3">
                  僅重設目前選取的 {clinic?.name}、情境 {session.scenario}
                  。舊執行紀錄仍保存在資料庫，其他場次不受影響。
                </p>
                <button
                  className="p3-button danger"
                  disabled={
                    unavailable ||
                    confirmReset.session !== session.session_id ||
                    confirmReset.run !== session.run_id ||
                    confirmReset.version !== session.state_version
                  }
                  onClick={() => {
                    setConfirmReset(null);
                    control('reset');
                  }}
                >
                  確認重新開始此場次
                </button>
                <button
                  className="p3-button secondary ml-2"
                  onClick={() => setConfirmReset(null)}
                >
                  取消重設
                </button>
                {(confirmReset.session !== session.session_id ||
                  confirmReset.run !== session.run_id ||
                  confirmReset.version !== session.state_version) && (
                  <p role="alert" className="mt-3">
                    場次或狀態已改變，請取消後重新確認。建議先暫停模擬時鐘。
                  </p>
                )}
              </div>
            )}
            <div className="p3-actions mt-5">
              {[1, 5, 10].map((speed) => (
                <button
                  key={speed}
                  aria-pressed={session.speed === speed}
                  className={`p3-button ${session.speed === speed ? '' : 'secondary'}`}
                  disabled={unavailable}
                  onClick={() => control('speed', { speed })}
                >
                  {speed} 倍速度
                </button>
              ))}
              <label>
                單步秒數
                <input
                  className="!w-28"
                  aria-label="單步秒數"
                  type="number"
                  min="1"
                  max="600"
                  value={step}
                  onChange={(e) => setStep(e.target.value)}
                />
              </label>
              <button
                className="p3-button secondary"
                disabled={unavailable || session.control_status === 'running'}
                onClick={() => control('step', { seconds: Number(step) })}
              >
                單步推進
              </button>
              <button
                className="p3-button secondary"
                disabled={unavailable || session.control_status === 'running'}
                onClick={() => control('step')}
              >
                推進至下一事件
              </button>
            </div>
            <p className="p3-muted mt-4">
              暫停模擬會凍結時間；醫師暫停則保留時鐘運行。加速只改變模擬時間，不改寫
              AI 預測。開始自動模擬會立即依有效隊列叫號。
            </p>
          </Panel>
          {message && (
            <p className="p3-message" role="status">
              {message}
            </p>
          )}
          {error && (
            <p className="p3-error" role="alert">
              {error}
            </p>
          )}
          {pendingEvent && (
            <section
              className="p3-confirm"
              role="alertdialog"
              aria-modal="false"
              aria-labelledby="event-confirm-title"
            >
              <h2 id="event-confirm-title">確認{pendingEvent.label}</h2>
              <p>
                操作會寫入目前模擬場次並重新推論。提前結束門診會終止尚未完成的候診流程。
              </p>
              {(pendingEvent.session !== session.session_id ||
                pendingEvent.run !== session.run_id ||
                pendingEvent.version !== session.state_version) && (
                <p role="alert">場次或狀態已更新，請取消並重新選擇事件。</p>
              )}
              <div className="p3-actions">
                <button
                  className="p3-button danger"
                  disabled={
                    unavailable ||
                    pendingEvent.session !== session.session_id ||
                    pendingEvent.run !== session.run_id ||
                    pendingEvent.version !== session.state_version
                  }
                  onClick={() => {
                    const pending = pendingEvent;
                    setPendingEvent(null);
                    submitEvent(pending.session, pending.body);
                  }}
                >
                  確認注入事件
                </button>
                <button
                  className="p3-button secondary"
                  onClick={() => setPendingEvent(null)}
                >
                  取消注入
                </button>
              </div>
            </section>
          )}
          <div className="p3-columns">
            <Panel title="突發事件">
              <form className="p3-form" onSubmit={inject}>
                <label>
                  事件類型
                  <select
                    aria-label="事件類型"
                    value={kind}
                    onChange={(e) => {
                      setKind(e.target.value);
                      setEncounter('');
                    }}
                  >
                    {eventTypes.map(([id, label]) => (
                      <option key={id} value={id}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
                {['priority', 'overdue', 'recheck_in'].includes(kind) && (
                  <label>
                    指定患者
                    <select
                      aria-label="指定患者"
                      value={selectedPatient?.encounter_id ?? ''}
                      onChange={(e) => setEncounter(e.target.value)}
                    >
                      {targets.map((p) => (
                        <option key={p.encounter_id} value={p.encounter_id}>
                          {padTicket(p.ticket)} · {statusLabels[p.status]}
                        </option>
                      ))}
                    </select>
                    {targets.length === 0 && (
                      <span>目前沒有符合狀態的患者。</span>
                    )}
                  </label>
                )}
                {kind === 'delay_open' && (
                  <label>
                    延後分鐘
                    <input
                      aria-label="延後分鐘"
                      type="number"
                      min="1"
                      max="60"
                      value={minutes}
                      onChange={(e) => setMinutes(e.target.value)}
                      required
                    />
                    <span>僅適用尚未開診的場次，例如情境 B。</span>
                  </label>
                )}
                {kind === 'transmission_delay' && (
                  <label>
                    後續事件傳輸延遲（秒）
                    <input
                      aria-label="傳輸延遲秒數"
                      type="number"
                      min="0"
                      max="300"
                      value={seconds}
                      onChange={(e) => setSeconds(e.target.value)}
                      required
                    />
                    <span>
                      設定 0 恢復即時傳輸；已排定的收件時間不會被改寫。
                    </span>
                  </label>
                )}
                {kind === 'mass_check_in' && (
                  <p className="p3-muted">
                    一次報到目前所有尚未報到的患者：
                    {unreported.map((p) => padTicket(p.ticket)).join('、') ||
                      '無'}
                    （{unreported.length} 人）。
                  </p>
                )}
                {kind === 'change_doctor' && (
                  <label>
                    替換醫師
                    <select
                      aria-label="替換醫師"
                      value={selectedDoctor ?? ''}
                      onChange={(e) => setDoctor(e.target.value)}
                    >
                      {session.available_doctors.map((d) => (
                        <option key={d}>{d}</option>
                      ))}
                    </select>
                    <span>須待診間空閒才可更換。</span>
                  </label>
                )}
                {kind === 'close' && (
                  <p className="p3-muted">
                    未完成候診者會標記為場次結束；不會把未觀測到的等待時間填成零。
                  </p>
                )}
                <button
                  className="p3-button"
                  disabled={
                    unavailable ||
                    !!blocked ||
                    (['priority', 'overdue', 'recheck_in'].includes(kind) &&
                      !selectedPatient) ||
                    (kind === 'mass_check_in' && !unreported.length)
                  }
                >
                  注入事件
                </button>
                {blocked && (
                  <p className="p3-muted" role="status">
                    {blocked}
                  </p>
                )}
              </form>
            </Panel>
            <Panel title="建立預設展示情境">
              {PUBLIC_REVIEWER ? <p className="p3-muted">請從上方選擇情境 A、B、C。公開體驗共用指定的合成門診，可在模擬控制區重設當前場次；每次重設均保留先前實驗紀錄。</p> : <form className="p3-form" onSubmit={create}>
                <label>
                  展示情境
                  <select
                    aria-label="展示情境"
                    value={scenario}
                    onChange={(e) => setScenario(e.target.value)}
                  >
                    {Object.entries(scenarios).map(([key, label]) => (
                      <option key={key} value={key}>
                        Scenario {key}：{label}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  固定亂數種子
                  <input
                    aria-label="固定亂數種子"
                    type="number"
                    min="0"
                    max="2147483647"
                    step="1"
                    value={seed}
                    onChange={(e) => setSeed(e.target.value)}
                    required
                  />
                </label>
                <p className="p3-muted">
                  在 {clinic?.name}{' '}
                  新增獨立場次。重設同一場次會重現相同服務時間；不同場次保有獨立亂數軌跡。所有參數均為展示假設。
                </p>
                <button className="p3-button secondary" disabled={unavailable}>
                  建立場次
                </button>
              </form>}
              <div className="p3-actions mt-5">
                <button
                  className="p3-button secondary"
                  disabled={unavailable}
                  onClick={() =>
                    void perform(async () => {
                      const result = await api<{
                        consistent: boolean;
                        events: number;
                      }>(
                        `/simulation/sessions/${session.session_id}/replay-check`,
                      );
                      if (!result.consistent) throw new Error('重播狀態不一致');
                      return `重播 ${result.events} 個事件，最終狀態一致。`;
                    }, '事件重播檢查完成，狀態一致。')
                  }
                >
                  驗證事件重播
                </button>
                <button
                  className="p3-button secondary"
                  disabled={unavailable}
                  onClick={() => void exportRun()}
                >
                  匯出實驗資料
                </button>
              </div>
            </Panel>
          </div>
          <Panel title="本次互動模擬分析">
            <p className="p3-muted mb-4">
              僅使用已實際叫號且事件已收到的完整結果。MAE 與 ±3
              分鐘命中率對每位就診患者等權，並在 LightGBM
              與原始規則皆有預測的相同快照上比較；未叫號時不顯示實際等待或誤差。
            </p>
            {analysis.error && <p className="p3-error">{analysis.error}</p>}
            {analysis.loading && (
              <p role="status" className="p3-muted">
                正在同步已觀測結果與預測紀錄…
              </p>
            )}
            <div className="p3-metrics">
              {Object.entries(numbers?.metrics ?? {}).map(([name, stat]) => (
                <div className="p3-metric" key={name}>
                  <small>{metricLabel[name]}</small>
                  <strong>
                    {stat.mae === null
                      ? '待觀測'
                      : `${stat.mae.toFixed(2)} 分鐘`}
                  </strong>
                  <small>
                    MAE · ±3 分鐘命中率{' '}
                    {stat.hit_3 === null
                      ? '—'
                      : `${(stat.hit_3 * 100).toFixed(1)}%`}
                  </small>
                  <small>
                    {stat.encounters} 位就診 · {stat.snapshots} 個已觀測快照
                  </small>
                </div>
              ))}
            </div>
            <p className="p3-muted my-4">
              已觀測 {numbers?.observed_snapshots ?? 0}／
              {numbers?.total_snapshots ?? 0} 個快照；公平比較使用{' '}
              {numbers?.matched_snapshots ?? 0} 個快照。以下為最近 30 筆預測。
            </p>
            <div className="p3-table-wrap">
              <table className="p3-table">
                <thead>
                  <tr>
                    <th>掛號</th>
                    <th>預測時間（模擬）</th>
                    <th>AI 等待</th>
                    <th>原始規則</th>
                    <th>實際等待</th>
                    <th>AI 絕對誤差</th>
                    <th>結果</th>
                  </tr>
                </thead>
                <tbody>
                  {numbers?.history.map((row) => (
                    <tr key={row.prediction_id}>
                      <td>{padTicket(row.ticket)}</td>
                      <td>{timeLabel(row.prediction_at)}</td>
                      <td>{row.models.lightgbm?.minutes.toFixed(2) ?? '—'}</td>
                      <td>{row.models.rules?.minutes.toFixed(2) ?? '—'}</td>
                      <td>{row.actual_wait_minutes?.toFixed(2) ?? '—'}</td>
                      <td>
                        {row.models.lightgbm?.absolute_error?.toFixed(2) ?? '—'}
                      </td>
                      <td>
                        {row.outcome_status === 'observed'
                          ? '已完整觀測'
                          : row.outcome_status === 'pending'
                            ? '等待實際叫號'
                            : '結果不完整'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="p3-muted mt-4">
              單位：分鐘。原始規則保留 Phase 2
              的歷史排序政策，與目前模擬器排序不完全相同。此頁不混用 Phase 2
              固定測試集數據，也不因當次結果切換主要模型。
            </p>
          </Panel>
          <Panel title="模擬事件紀錄">
            {events.error && <p className="p3-error">{events.error}</p>}
            {events.loading && (
              <p role="status" className="p3-muted">
                正在同步事件時間軸…
              </p>
            )}
            <div className="p3-table-wrap p3-history">
              <table className="p3-table">
                <thead>
                  <tr>
                    <th>順序</th>
                    <th>事件</th>
                    <th>患者／診間</th>
                    <th>實際發生時間</th>
                    <th>系統收件時間</th>
                    <th>狀態</th>
                  </tr>
                </thead>
                <tbody>
                  {events.data?.events
                    .filter((e) => e.run_id === session.run_id)
                    .map((e) => (
                      <tr key={e.event_id}>
                        <td>{e.event_sequence}</td>
                        <td title={e.event_type}>
                          {eventLabels[e.event_type] ?? e.event_type}
                        </td>
                        <td>{eventTarget(e, session.patients)}</td>
                        <td>{timeLabel(e.occurred_at)}</td>
                        <td>{timeLabel(e.recorded_at)}</td>
                        <td>{eventResult(e)}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          </Panel>
          <p className="p3-muted">
            本實驗使用合成門診資料，尚未經真實醫療場域驗證。陌生醫師、資料不足或不同情境可能產生較大誤差；AI
            輸出不具備 ±3 分鐘保證。
          </p>
        </>
      )}
    </>
  );
}

export default function SimulationPage() {
  return (
    <>
      <Header title="智慧門診模擬控制中心" />
      <main className="p3-main">
        <AuthGate role="simulation">
          <SimulationWorkspace />
        </AuthGate>
      </main>
    </>
  );
}
