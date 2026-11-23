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
  padTicket,
  hospitalActions,
  eventLabels,
  eventTarget,
  eventResult,
  post,
  predictionAvailable,
  revision,
  statusLabels,
  sourceLabel,
  timeLabel,
  type EventRecord,
  type Patient,
} from '@/lib/phase3-api';

function HospitalWorkspace() {
  const catalog = useCatalog();
  const selection = useSelection(catalog.clinics);
  const { session } = selection;
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [confirmation, setConfirmation] = useState<{
    operation: string;
    patient: Patient;
    run: string;
    version: number;
  } | null>(null);
  const history = usePrivateResource<{ events: EventRecord[] }>(
    session ? `/hospital/sessions/${session.session_id}/history` : null,
    session?.state_version,
  );
  const unavailable =
    busy ||
    !!catalog.error ||
    !session ||
    session.stale ||
    catalog.now >= Date.parse(session.expires_at);
  async function command(operation: string, encounter_id?: string) {
    if (!session) return;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await post(`/hospital/sessions/${session.session_id}/commands`, {
        ...revision(session),
        operation,
        ...(encounter_id ? { encounter_id } : {}),
      });
      setMessage('操作已儲存，患者端將自動同步。');
    } catch (err) {
      setError(err instanceof Error ? err.message : '操作失敗');
    } finally {
      await catalog.refresh();
      setBusy(false);
    }
  }
  function patientActions(p: Patient) {
    if (!session) return null;
    return hospitalActions(p, session).map(({ operation, label, confirm }) => (
      <button
        key={operation}
        className={`p3-button ${operation === 'cancel' ? 'danger' : 'secondary'}`}
        disabled={
          unavailable ||
          (!!session?.paused &&
            ['start_service', 'finish_service'].includes(operation))
        }
        onClick={() =>
          confirm
            ? setConfirmation({
                operation,
                patient: p,
                run: session.run_id,
                version: session.state_version,
              })
            : void command(operation, p.encounter_id)
        }
      >
        {label}
      </button>
    ));
  }
  return (
    <>
        <p className="eyebrow">模擬展示 · 模擬資料</p>
      <h1>候安心｜醫院門診管理系統</h1>
      <p className="p3-subtitle">
        報到、叫號與看診狀態同步至患者端。所有操作都會保存至共享模擬資料庫。
      </p>
      <ErrorBanner message={catalog.error} />
      <Selection clinics={catalog.clinics} {...selection} />
      {!session && !catalog.error && (
        <p className="p3-message" role="status">
          正在載入門診與患者隊列…
        </p>
      )}
      {session && (
        <>
          <SessionStrip session={session} />
          {(session.stale || catalog.now >= Date.parse(session.expires_at)) && (
            <p className="p3-error">
              資料尚未同步或已過期，管理操作與有效預測暫停顯示。傳輸延遲時，請在模擬中心推進時間直到資料收到。
            </p>
          )}
          <Panel title="目前門診">
            <div className="p3-clinic-heading">
              <strong>
                {selection.clinic?.name} · {selection.clinic?.department}
              </strong>
              <span>
                {session.room_ids?.join('、')} · {session.doctor_display}（
                {session.doctor_ids.join('、')}）
              </span>
            </div>
            <div className="p3-metrics p3-dashboard-metrics">
              <div className="p3-metric">
                <small>目前叫號</small>
                <strong data-testid="hospital-current-ticket">
                  {padTicket(session.current_ticket)}
                </strong>
              </div>
              <div className="p3-metric">
                <small>已報到（本場累計）</small>
                <strong data-testid="hospital-checked-in">
                  {session.checked_in_count ?? '—'}{' '}
                  <small className="!inline">人</small>
                </strong>
              </div>
              <div className="p3-metric">
                <small>目前過號</small>
                <strong data-testid="hospital-overdue">
                  {session.overdue_count ?? '—'}{' '}
                  <small className="!inline">人</small>
                </strong>
              </div>
              <div className="p3-metric">
                <small>門診狀態</small>
                <strong className="!text-xl">
                  {session.closed
                    ? '門診結束'
                    : session.paused
                      ? '醫師暫停'
                      : session.opened
                        ? '已開診'
                        : '尚未開診'}
                </strong>
              </div>
              <div className="p3-metric">
                <small>有效候診</small>
                <strong>
                  {session.waiting_count} <small className="!inline">人</small>
                </strong>
              </div>
              <div className="p3-metric">
                <small>叫號方式</small>
                <strong className="!text-xl">
                  {session.dispatch_mode === 'automatic'
                    ? '自動模擬'
                    : '手動叫號'}
                </strong>
              </div>
            </div>
            <div className="p3-actions mt-5">
              <button
                className="p3-button"
                disabled={
                  unavailable ||
                  !!session.active_ticket ||
                  session.paused ||
                  session.closed ||
                  !session.opened ||
                  !session.waiting_count
                }
                onClick={() => void command('call_next')}
              >
                叫下一號
              </button>
              <button
                className="p3-button secondary"
                disabled={unavailable || session.closed}
                onClick={() =>
                  void command(session.paused ? 'resume' : 'pause')
                }
              >
                {session.paused ? '恢復門診' : '暫停門診'}
              </button>
            </div>
            <p className="p3-muted mt-3">
              操作叫號後請開始看診，或登記過號。手動完成看診前，需由模擬控制中心推進時鐘至少
              1 秒。管理操作會切換為手動叫號。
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
          {confirmation && (
            <section
              className="p3-confirm"
              role="alertdialog"
              aria-modal="false"
              aria-labelledby="hospital-confirm-title"
            >
              <h2 id="hospital-confirm-title">
                確認
                {confirmation.operation === 'cancel'
                  ? '取消候診'
                  : confirmation.operation === 'overdue'
                    ? '登記過號'
                    : '結束看診'}
                ：掛號 {padTicket(confirmation.patient.ticket)}
              </h2>
              <p>
                這項操作會寫入目前門診紀錄，並同步更新患者端。
                {confirmation.operation === 'cancel'
                  ? '取消後不會被視為完成看診。'
                  : '請先核對患者目前狀態。'}
              </p>
              {(confirmation.run !== session.run_id ||
                confirmation.version !== session.state_version) && (
                <p role="alert">
                  場次或狀態已更新，請取消此確認並重新選擇操作。
                </p>
              )}
              <div className="p3-actions">
                <button
                  className="p3-button danger"
                  disabled={
                    unavailable ||
                    confirmation.run !== session.run_id ||
                    confirmation.version !== session.state_version
                  }
                  onClick={() => {
                    const c = confirmation;
                    setConfirmation(null);
                    void command(c.operation, c.patient.encounter_id);
                  }}
                >
                  確認操作
                </button>
                <button
                  className="p3-button secondary"
                  onClick={() => setConfirmation(null)}
                >
                  返回隊列
                </button>
              </div>
            </section>
          )}
          <Panel title="患者報到與候診隊列">
            <div className="p3-table-wrap">
              <table className="p3-table">
                <thead>
                  <tr>
                    <th>掛號</th>
                    <th>報到狀態</th>
                    <th>候診狀態</th>
                    <th>前方有效人數</th>
                    <th>預估等待</th>
                    <th>管理操作</th>
                  </tr>
                </thead>
                <tbody>
                  {session.patients.map((p) => (
                    <tr
                      key={p.encounter_id}
                      data-testid={`patient-${p.ticket}`}
                    >
                      <td>
                        <strong>{padTicket(p.ticket)}</strong>
                        {p.priority > 0 && (
                          <span className="p3-tag ml-2">優先</span>
                        )}
                      </td>
                      <td>
                        {p.checked_in_at ? (
                          <>
                            <span className="p3-tag">已報到</span>
                            <small className="p3-cell-meta">
                              {timeLabel(p.checked_in_at)}
                            </small>
                          </>
                        ) : (
                          '未報到'
                        )}
                      </td>
                      <td>
                        <span className={`p3-status status-${p.status}`}>
                          {statusLabels[p.status] ?? p.status}
                        </span>
                      </td>
                      <td>{p.effective_ahead ?? '—'}</td>
                      <td>
                        {predictionAvailable(
                          p,
                          session,
                          !!catalog.error,
                          catalog.now,
                        )
                          ? `${p.prediction.minutes!.toFixed(1)} 分鐘`
                          : '—'}
                        <small className="p3-cell-meta">
                          {predictionAvailable(
                            p,
                            session,
                            !!catalog.error,
                            catalog.now,
                          )
                            ? sourceLabel(p.prediction.source)
                            : (p.prediction.reason ?? '目前無有效預測')}
                        </small>
                      </td>
                      <td>
                        <div className="p3-actions">{patientActions(p)}</div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
          <Panel title="操作與事件歷史">
            {history.error && <p className="p3-error">{history.error}</p>}
            {history.loading && (
              <p role="status" className="p3-muted">
                正在同步操作紀錄…
              </p>
            )}
            <div className="p3-table-wrap p3-history">
              <table className="p3-table">
                <thead>
                  <tr>
                    <th>事件時間（模擬）</th>
                    <th>事件</th>
                    <th>患者／診間</th>
                    <th>操作結果</th>
                    <th>患者最新狀態</th>
                  </tr>
                </thead>
                <tbody>
                  {history.data?.events
                    .filter((e) => e.run_id === session.run_id)
                    .map((e) => {
                      const target = session.patients.find(
                        (p) => p.encounter_id === e.encounter_id,
                      );
                      return (
                        <tr key={e.event_id}>
                          <td>{timeLabel(e.occurred_at)}</td>
                          <td title={e.event_type}>
                            #{e.event_sequence}{' '}
                            {eventLabels[e.event_type] ?? e.event_type}
                          </td>
                          <td>{eventTarget(e, session.patients)}</td>
                          <td>{eventResult(e)}</td>
                          <td>{target ? statusLabels[target.status] : '—'}</td>
                        </tr>
                      );
                    })}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      )}
    </>
  );
}

export default function HospitalPage() {
  return (
    <>
      <Header title="醫院門診管理系統" />
      <main className="p3-main">
        <AuthGate role="hospital">
          <HospitalWorkspace />
        </AuthGate>
      </main>
    </>
  );
}
