/** Public local-demo contracts. No model artifacts, credentials or future labels. */
export type Prediction = {
  status: string;
  minutes: number | null;
  source: string;
  model_version: string | null;
  generated_at: string | null;
  prediction_at: string | null;
  state_version: number;
  previous_minutes: number | null;
  delta_minutes: number | null;
  previous_state_version?: number | null;
  previous_generated_at?: string | null;
  reason: string | null;
};
export type Patient = {
  encounter_id: string;
  ticket: number;
  status: string;
  episode: number;
  priority: number;
  effective_ahead: number | null;
  called_at: string | null;
  checked_in_at: string | null;
  service_started_at: string | null;
  prediction: Prediction;
};
export type Notice = {
  event_id: string;
  event_sequence: number;
  event_type: string;
  occurred_at: string;
  message: string;
};
export type Session = {
  session_id: string;
  run_id: string;
  generation: number;
  clinic_id: string;
  scenario: string;
  state_version: number;
  simulation_time: string;
  generated_at: string;
  expires_at: string;
  control_status: string;
  dispatch_mode: string;
  speed: number;
  opened: boolean;
  closed: boolean;
  paused: boolean;
  current_ticket: number | null;
  active_ticket: number | null;
  waiting_count: number;
  checked_in_count: number;
  overdue_count: number;
  room_ids: string[];
  stream_lag_seconds: number;
  stale: boolean;
  doctor_ids: string[];
  doctor_display: string;
  available_doctors: string[];
  patients: Patient[];
  queue: Patient[];
  notices: Notice[];
  data_origin: 'synthetic';
};
export type Clinic = {
  id: string;
  name: string;
  department: string;
  doctor: string;
  district: string;
  distanceKm: number;
  address: string;
  serviceTags: string[];
  mapX: number;
  mapY: number;
  sessions: Session[];
};
export type EventRecord = {
  run_id: string;
  event_id: string;
  event_sequence: number;
  event_type: string;
  occurred_at: string;
  recorded_at: string;
  encounter_id: string | null;
  received: boolean;
  event_payload?: {
    patient?: { ticket?: number; status?: string };
    room?: { room_id?: string };
  };
  data_origin: 'synthetic';
};
export type ModelStat = {
  mae: number | null;
  hit_3: number | null;
  snapshots: number;
  encounters: number;
};
export type Analysis = {
  run_id: string;
  state_version: number;
  total_snapshots: number;
  observed_snapshots: number;
  matched_snapshots: number;
  metrics: Record<string, ModelStat>;
  history: {
    prediction_id: string;
    ticket: number;
    prediction_at: string;
    outcome_status: string;
    actual_wait_minutes: number | null;
    models: Record<string, { minutes: number; absolute_error: number | null }>;
  }[];
};
export class APIError extends Error {
  constructor(
    message: string,
    public code: string,
    public status: number,
  ) {
    super(message);
  }
}
declare const __HOUANXIN_API_BASE__: string | undefined;
declare const __HOUANXIN_PUBLIC_REVIEWER__: boolean | undefined;
export const PUBLIC_REVIEWER = typeof __HOUANXIN_PUBLIC_REVIEWER__ !== 'undefined' && __HOUANXIN_PUBLIC_REVIEWER__;
export const API_BASE = typeof __HOUANXIN_API_BASE__ !== 'undefined'
  ? __HOUANXIN_API_BASE__ : 'http://127.0.0.1:8765/api';
export const LOCAL_API = API_BASE.startsWith('http://127.0.0.1:');
export async function api<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  if (
    typeof window !== 'undefined' &&
    LOCAL_API && window.location.hostname !== '127.0.0.1'
  ) {
    throw new APIError(
      '請使用本機 127.0.0.1 網址開啟展示系統',
      'LOCAL_ONLY',
      403,
    );
  }
  const response = await fetch(API_BASE + path, {
    ...options,
    credentials: 'include',
    cache: 'no-store',
    signal: options.signal ?? AbortSignal.timeout(LOCAL_API ? 8000 : 65000),
    headers: {
      ...(options.body
        ? {
            'Content-Type': 'application/json',
            'X-HouAnxin-Client': 'houanxin-local-v1',
          }
        : {}),
      ...options.headers,
    },
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as {
      error?: { message?: string; code?: string };
    };
    throw new APIError(
      body.error?.message ?? `服務暫時無法回應（${response.status}）`,
      body.error?.code ?? 'HTTP_ERROR',
      response.status,
    );
  }
  return response.json() as Promise<T>;
}
export function post<T>(path: string, body: unknown) {
  return api<T>(path, { method: 'POST', body: JSON.stringify(body) });
}
export function revision(session: Session) {
  return {
    command_id: crypto.randomUUID(),
    expected_run_id: session.run_id,
    expected_version: session.state_version,
  };
}
/** Freezing a running clock does not select or alter a patient. Refresh only
 * this operation; queue edits and resets must retain their reviewed revision. */
export async function pauseSimulation(session: Session) {
  const latest = await api<Session>(`/sessions/${session.session_id}`);
  if (
    latest.run_id !== session.run_id ||
    latest.session_id !== session.session_id ||
    latest.control_status !== 'running'
  ) {
    throw new APIError(
      '場次或模擬狀態已變更，請重新確認後再暫停',
      'STALE_REVISION',
      409,
    );
  }
  return post(`/simulation/sessions/${session.session_id}/control`, {
    ...revision(latest),
    operation: 'pause',
  });
}
export const padTicket = (ticket: number | null) =>
  ticket === null ? '—' : String(ticket).padStart(3, '0');
export function timeLabel(value?: string | null) {
  if (!value) return '—';
  return new Intl.DateTimeFormat('zh-TW', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
    timeZone: 'Asia/Taipei',
  }).format(new Date(value));
}
export const statusLabels: Record<string, string> = {
  registered: '尚未到院',
  arrived: '尚未報到',
  waiting: '候診中',
  called: '已叫號・請至診間',
  in_service: '看診中',
  completed: '已完成看診',
  overdue: '已過號・請重新報到',
  cancelled: '已取消',
  left: '已離開',
  session_closed: '本場門診已結束',
};
export const sourceLabel = (source: string) =>
  source === 'lightgbm'
    ? 'AI 預測 · LightGBM'
    : source === 'rules_fallback'
      ? '規則式備援'
      : '暫無有效預測';
export function predictionAvailable(
  patient: Patient | undefined,
  session: Session | undefined,
  offline: boolean,
  now: number,
) {
  return (
    !!patient &&
    !!session &&
    !offline &&
    !session.stale &&
    now < Date.parse(session.expires_at) &&
    patient.status === 'waiting' &&
    ['valid', 'fallback'].includes(patient.prediction.status) &&
    patient.prediction.minutes !== null &&
    Number.isFinite(patient.prediction.minutes) &&
    patient.prediction.minutes >= 0 &&
    patient.prediction.state_version === session.state_version
  );
}

/** Display controls mirror legal transitions; the API remains authoritative. */
export function hospitalActions(patient: Patient, session: Session) {
  if (session.closed) return [];
  const actions: { operation: string; label: string; confirm?: boolean }[] = [];
  if (['registered', 'arrived'].includes(patient.status))
    actions.push({ operation: 'check_in', label: '報到' });
  if (patient.status === 'called') {
    if (!session.paused)
      actions.push({ operation: 'start_service', label: '開始看診' });
    actions.push({ operation: 'overdue', label: '登記過號', confirm: true });
  }
  if (patient.status === 'in_service' && !session.paused)
    actions.push({
      operation: 'finish_service',
      label: '結束看診',
      confirm: true,
    });
  if (patient.status === 'overdue')
    actions.push({ operation: 'recheck_in', label: '過號回補' });
  if (['registered', 'arrived', 'waiting', 'overdue'].includes(patient.status))
    actions.push({ operation: 'cancel', label: '取消候診', confirm: true });
  return actions;
}

export function predictionComparison(
  patient: Patient | undefined,
  session: Session | undefined,
  offline: boolean,
  now: number,
) {
  if (!predictionAvailable(patient, session, offline, now)) return null;
  const p = patient!.prediction;
  const comparable =
    p.previous_minutes != null &&
    Number.isFinite(p.previous_minutes) &&
    p.previous_minutes >= 0 &&
    p.previous_state_version != null &&
    p.previous_state_version < p.state_version &&
    p.delta_minutes != null &&
    Number.isFinite(p.delta_minutes) &&
    Math.abs(p.minutes! - p.previous_minutes - p.delta_minutes) < 1e-7;
  return {
    current: p.minutes!,
    previous: comparable ? p.previous_minutes : null,
    delta: comparable ? p.delta_minutes : null,
  };
}

export const eventLabels: Record<string, string> = {
  SESSION_CREATED: '建立門診',
  REGISTERED: '完成掛號',
  ARRIVED: '患者到院',
  CHECKED_IN: '患者報到',
  SESSION_OPENED: '開始門診',
  CALLED: '叫號',
  SERVICE_STARTED: '開始看診',
  SERVICE_COMPLETED: '完成看診',
  OVERDUE: '登記過號',
  RECHECKED_IN: '過號回補',
  PRIORITY_INSERTED: '優先插號',
  CANCELLED: '取消候診',
  DEPARTED: '患者離開',
  WAITING_ENDED: '結束候診',
  DOCTOR_PAUSED: '醫師暫停',
  DOCTOR_RESUMED: '醫師恢復',
  DELAY_ANNOUNCED: '延後開診',
  DOCTOR_CHANGED: '更換醫師',
  MASS_CHECK_IN_COMPLETED: '大量報到完成',
  TRANSMISSION_DELAY_CHANGED: '調整傳輸延遲',
  SESSION_CLOSED: '門診提前結束',
  DISPATCH_MODE_CHANGED: '切換叫號方式',
};
export function eventTarget(event: EventRecord, patients: Patient[]) {
  const patient = patients.find((p) => p.encounter_id === event.encounter_id);
  const ticket = patient?.ticket ?? event.event_payload?.patient?.ticket;
  return ticket != null
    ? `掛號 ${padTicket(ticket)}`
    : (event.event_payload?.room?.room_id ?? '本場門診');
}
export function eventResult(event: EventRecord) {
  if (!event.received) return '等待收件／順序補齊，尚未套用';
  const status = event.event_payload?.patient?.status;
  return status ? (statusLabels[status] ?? status) : '已套用';
}

export function eventBlockedReason(kind: string, session: Session) {
  if (session.stale && kind !== 'transmission_delay')
    return '事件尚在傳輸中，請先推進模擬時間直到資料同步。';
  if (session.closed && kind !== 'transmission_delay')
    return '本場門診已結束，請重設或建立新場次。';
  if (kind === 'delay_open' && session.opened)
    return '已開診；延遲開診適用尚未開診的情境 B。';
  if (kind === 'pause' && session.paused) return '醫師目前已暫停看診。';
  if (kind === 'resume' && !session.paused) return '醫師目前沒有暫停看診。';
  if (kind === 'change_doctor' && session.active_ticket != null)
    return '請先完成看診或登記過號，待診間空閒再更換醫師。';
  return '';
}
