'use client';

import { useState } from 'react';
import {
  ArrowUpRight,
  Clock3,
  HeartPulse,
  Info,
  MapPin,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import {
  Header,
  ErrorBanner,
  Panel,
  useCatalog,
  useSelection,
} from '@/components/phase3/shared';
import {
  padTicket,
  predictionAvailable,
  sourceLabel,
  statusLabels,
  timeLabel,
  type Clinic,
} from '@/lib/phase3-api';

export default function Home() {
  const catalog = useCatalog();
  const selection = useSelection(catalog.clinics);
  const { clinic, session } = selection;
  const workspaceSearch = session
    ? `?${new URLSearchParams({ clinic: session.clinic_id, session: session.session_id })}`
    : '';
  const [department, setDepartment] = useState('家醫科');
  const [district, setDistrict] = useState('全部鄉鎮');
  const [input, setInput] = useState('042');
  const [ticket, setTicket] = useState(42);
  const [notice, setNotice] = useState('請選擇院所並輸入掛號號碼');
  const [mapMode, setMapMode] = useState(false);
  const [showInfo, setShowInfo] = useState(false);
  const patient = session?.patients.find((p) => p.ticket === ticket);
  const prediction = patient?.prediction;
  const valid = predictionAvailable(
    patient,
    session,
    !!catalog.error,
    catalog.now,
  );
  const stale =
    !!catalog.error ||
    !!session?.stale ||
    (!!session && catalog.now >= Date.parse(session.expires_at));
  const visible = catalog.clinics.filter(
    (c) =>
      c.department === department &&
      (district === '全部鄉鎮' || c.district === district),
  );

  function selectClinic(next: Clinic) {
    selection.chooseClinic(next.id);
    setDepartment(next.department);
    const nextPatient =
      next.sessions[0]?.queue[
        Math.min(5, Math.max(0, next.sessions[0].queue.length - 1))
      ] ?? next.sessions[0]?.patients[0];
    if (nextPatient) {
      setInput(padTicket(nextPatient.ticket));
      setTicket(nextPatient.ticket);
    }
    setNotice(`已選擇 ${next.name} · ${next.department}`);
  }
  function search(event: React.FormEvent) {
    event.preventDefault();
    if (!/^\d{1,3}$/.test(input.trim()) || Number(input) < 1) {
      setNotice('請輸入 001–999 的完整掛號號碼');
      return;
    }
    setTicket(Number(input));
    setNotice(
      session?.patients.some((p) => p.ticket === Number(input))
        ? '已取得此掛號號碼的候診狀態'
        : '此場次查無這個掛號號碼',
    );
  }

  return (
    <main className="min-h-screen bg-background text-foreground">
      <Header
        patient
        controls={
          <button
            className="p3-button secondary"
            onClick={() => setShowInfo(!showInfo)}
            aria-expanded={showInfo}
          >
            <Info size={16} className="inline mr-2" />
            使用提醒
          </button>
        }
      />
      <div className="p3-main">
        {showInfo && (
          <Panel title="使用提醒">
            <p className="p3-muted">
              所有院所、醫師與患者資料均為合成資料，不能作為真實就醫依據。AI
              預測是單一等待時間估計，尚未建立經校準的預測區間，也不保證誤差在
              ±3 分鐘內。若 AI 無法處理資料，會明確顯示規則式備援或資料不足。
            </p>
          </Panel>
        )}
        <div className="flex flex-wrap items-center justify-between gap-5 mb-7">
          <div>
            <p className="eyebrow flex items-center gap-2">
              <Sparkles size={16} />
              宜蘭智慧候診
            </p>
            <p className="p3-subtitle mt-3">
              選擇院所與科別，比較候診時間；輸入掛號號碼後即可查看即時預估。
            </p>
          </div>
          <div className="clock-strip">
            <div>
              <Clock3 size={18} />
              <p>模擬現在時間</p>
              <strong>{timeLabel(session?.simulation_time)}</strong>
            </div>
            <div>
              <RefreshCw size={17} />
              <p>資料取得時間</p>
              <strong>{timeLabel(session?.generated_at)}</strong>
            </div>
          </div>
        </div>
        <ErrorBanner message={catalog.error} />
        {!clinic && !catalog.error && (
          <p role="status" className="p3-muted">
            正在連線到候診服務…
          </p>
        )}
        <div className="p3-patient-grid">
          <section aria-label="院所列表">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="eyebrow">FIND YOUR CLINIC</p>
                <h1>附近院所候診動態</h1>
              </div>
              <button
                className="p3-button secondary"
                onClick={() => setMapMode(!mapMode)}
              >
                {mapMode ? '列表檢視' : '地圖檢視'}
              </button>
            </div>
            <div className="p3-filter" aria-label="科別篩選">
              {['家醫科', '骨科', '耳鼻喉科', '小兒科'].map((d) => (
                <button
                  className={d === department ? 'active' : ''}
                  key={d}
                  onClick={() => setDepartment(d)}
                >
                  {d}
                </button>
              ))}
            </div>
            <label className="max-w-64 mb-5">
              所在鄉鎮
              <select
                aria-label="鄉鎮篩選"
                value={district}
                onChange={(e) => setDistrict(e.target.value)}
              >
                {[
                  '全部鄉鎮',
                  ...new Set(catalog.clinics.map((c) => c.district)),
                ].map((d) => (
                  <option key={d}>{d}</option>
                ))}
              </select>
            </label>
            {mapMode && (
              <div className="p3-map" aria-label="院所位置示意圖">
                {visible.map((c) => (
                  <button
                    style={{ left: `${c.mapX}%`, top: `${c.mapY}%` }}
                    key={c.id}
                    onClick={() => selectClinic(c)}
                  >
                    {c.name}
                  </button>
                ))}
                <span>宜蘭縣位置示意 · 非實際導航地圖</span>
              </div>
            )}
            <div className="p3-clinic-grid">
              {visible.map((c) => {
                const s = c.id === clinic?.id ? session : c.sessions[0];
                const last = s?.queue.at(-1);
                const available = predictionAvailable(
                  last,
                  s,
                  !!catalog.error,
                  catalog.now,
                );
                return (
                  <button
                    key={c.id}
                    className={`p3-clinic ${clinic?.id === c.id ? 'selected' : ''}`}
                    onClick={() => {
                      if (c.id !== clinic?.id) selectClinic(c);
                    }}
                  >
                    <div className="flex justify-between gap-2">
                      <span className="p3-tag">{c.department}</span>
                      <span className="p3-muted">{c.district}</span>
                    </div>
                    <h3>{c.name}</h3>
                    <p>{s?.doctor_display ?? c.doctor} · 上午門診</p>
                    <p>
                      <MapPin size={13} className="inline mr-1" />
                      {c.address}
                    </p>
                    <div className="p3-estimate">
                      {available
                        ? `約 ${last!.prediction.minutes!.toFixed(1)}`
                        : '—'}{' '}
                      <small>
                        {available
                          ? '分鐘'
                          : s?.closed
                            ? '門診已結束'
                            : '暫無有效預估'}
                      </small>
                    </div>
                    <p>
                      已報到隊尾預估 · 目前叫號{' '}
                      {padTicket(s?.current_ticket ?? null)}
                    </p>
                    <p>
                      {s?.waiting_count ?? 0} 人候診 · 示意距離 {c.distanceKm}{' '}
                      km
                    </p>
                    <div className="flex flex-wrap gap-2 mt-4">
                      {c.serviceTags.map((tag) => (
                        <span key={tag} className="p3-tag">
                          {tag}
                        </span>
                      ))}
                    </div>
                  </button>
                );
              })}
            </div>
            {visible.length === 0 && clinic && (
              <p className="p3-muted">這個鄉鎮目前沒有符合科別的展示院所。</p>
            )}
          </section>
          <aside aria-label="候診查詢">
            <h2 className="section-title">查詢候診時間</h2>
            <p className="p3-muted mb-4">
              選擇院所，並輸入掛號號碼查看預估等待時間。
            </p>
            <section className="p3-panel">
              <form className="p3-query" onSubmit={search}>
                <label>
                  我的院所
                  <select
                    aria-label="我的院所"
                    value={clinic?.id ?? ''}
                    onChange={(e) => {
                      const next = catalog.clinics.find(
                        (c) => c.id === e.target.value,
                      );
                      if (next) selectClinic(next);
                    }}
                  >
                    {catalog.clinics.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  門診／科別／醫師
                  <div className="field-control">
                    <HeartPulse size={18} />
                    {clinic
                      ? `${clinic.department}｜${session?.doctor_display ?? clinic.doctor}`
                      : '載入中'}
                  </div>
                </label>
                <label>
                  門診場次
                  <select
                    aria-label="門診場次"
                    value={session?.session_id ?? ''}
                    onChange={(e) => selection.setSessionId(e.target.value)}
                  >
                    {clinic?.sessions.map((s, i) => (
                      <option key={s.session_id} value={s.session_id}>
                        上午診 · 場次 {i + 1} · 情境 {s.scenario}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  掛號號碼
                  <input
                    aria-label="掛號號碼"
                    inputMode="numeric"
                    maxLength={3}
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                  />
                </label>
                <button className="p3-button" disabled={!session}>
                  查看候診預估時間{' '}
                  <ArrowUpRight size={17} className="inline ml-2" />
                </button>
                <p className="p3-muted">
                  <ShieldCheck size={16} className="inline mr-1" />
                  此處僅使用合成就診識別碼，不含真實患者個資。
                </p>
                <p role="status" className="p3-message !m-0">
                  {notice}
                </p>
              </form>
            </section>
            <section className="p3-prediction" aria-label="我的候診預估">
              <div className="p3-prediction-head">
                <p>{clinic?.name ?? '候診查詢'}</p>
                <h2>
                  {clinic?.department} ·{' '}
                  {session?.doctor_display ?? clinic?.doctor}
                </h2>
              </div>
              <div className="p3-prediction-body">
                <p className="p3-prediction-meta">掛號 {padTicket(ticket)}</p>
                {valid ? (
                  <>
                    <div
                      className="p3-prediction-value"
                      data-testid="patient-wait"
                    >
                      {prediction!.minutes!.toFixed(1)}
                      <small>分鐘</small>
                    </div>
                    <p className="p3-prediction-meta">
                      預估距離下一次叫號的剩餘等待時間
                    </p>
                  </>
                ) : (
                  <p
                    className="p3-prediction-state"
                    data-testid="patient-state"
                  >
                    {stale
                      ? '資料同步中・暫無有效預估'
                      : patient
                        ? (statusLabels[patient.status] ?? patient.status)
                        : '查無此掛號號碼'}
                  </p>
                )}
                {!valid && patient?.status === 'waiting' && !stale && (
                  <p className="p3-prediction-meta">
                    {prediction?.reason ?? '資料不足，暫無法產生有效預測'}
                  </p>
                )}
                <div className="p3-prediction-info">
                  <span>
                    目前叫號{' '}
                    <strong data-testid="current-ticket">
                      {padTicket(session?.current_ticket ?? null)}
                    </strong>
                  </span>
                  <span>
                    前方有效人數{' '}
                    <strong>{patient?.effective_ahead ?? '—'}</strong>
                  </span>
                </div>
                <p className="p3-prediction-meta">
                  {valid ? sourceLabel(prediction!.source) : '暫無有效預測'} ·
                  合成資料
                </p>
                {valid && (
                  <>
                    <p className="p3-prediction-meta">
                      模型版本：{prediction!.model_version}
                    </p>
                    <p className="p3-prediction-meta">
                      預測時間：{timeLabel(prediction!.prediction_at)}（模擬）
                    </p>
                    <p className="p3-prediction-meta">
                      產生時間：{timeLabel(prediction!.generated_at)}（臺灣時間）
                    </p>
                    {prediction!.delta_minutes !== null &&
                      prediction!.delta_minutes !== undefined && (
                        <p className="p3-prediction-meta">
                          較上次 {prediction!.delta_minutes > 0 ? '+' : ''}
                          {prediction!.delta_minutes.toFixed(1)} 分鐘
                        </p>
                      )}
                    {prediction!.reason && (
                      <p className="p3-notification">{prediction!.reason}</p>
                    )}
                  </>
                )}
                <p className="p3-prediction-meta">
                  最近同步：{timeLabel(session?.generated_at)} · 狀態版本{' '}
                  {session?.state_version ?? '—'}
                </p>
                {session?.notices.slice(0, 2).map((n) => (
                  <p className="p3-notification" key={n.event_id}>
                    {timeLabel(n.occurred_at)}　{n.message}
                  </p>
                ))}
              </div>
            </section>
            <Panel title="候診隊列">
              <p className="p3-muted mb-3">
                依有效候診順序顯示；號碼大小不代表已叫號。
              </p>
              <div className="p3-table-wrap">
                <table className="p3-table">
                  <thead>
                    <tr>
                      <th>掛號</th>
                      <th>狀態</th>
                      <th>前方人數</th>
                    </tr>
                  </thead>
                  <tbody>
                    {session?.queue.slice(0, 8).map((p) => (
                      <tr key={p.encounter_id}>
                        <td>{padTicket(p.ticket)}</td>
                        <td>{p.priority ? '優先候診' : '候診中'}</td>
                        <td>{p.effective_ahead}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {session?.queue.length === 0 && (
                <p className="p3-muted mt-3">目前沒有有效候診患者。</p>
              )}
            </Panel>
          </aside>
        </div>
        <footer className="p3-footer">
          <span>
            候安心 · 宜蘭智慧候診｜合成資料展示，尚未經真實醫療場域驗證
          </span>
          <span>
            <a href={`/hospital${workspaceSearch}`}>醫院管理</a>　·　
            <a href={`/simulation${workspaceSearch}`}>模擬控制</a>
          </span>
        </footer>
      </div>
    </main>
  );
}
