export type QueueStatus =
  | 'reported'
  | 'unreported'
  | 'overdue'
  | 'priority'
  | 'cancelled'
  | 'called'
  | 'in_service'
  | 'completed';

export type Patient = {
  ticket: number;
  status: QueueStatus;
  /** Overdue patients can only return to the queue after explicit recheck-in. */
  recheckedIn?: boolean;
  callCount?: number;
};

export type Clinic = {
  id: string;
  name: string;
  kind: '基層診所' | '地區醫院' | '區域醫院';
  region: '宜蘭縣';
  district: string;
  department: '家醫科' | '骨科' | '耳鼻喉科' | '小兒科';
  doctor: string;
  serviceTags: string[];
  address: string;
  distanceKm: number;
  currentNumber: number;
  patients: Patient[];
  baseServiceMinutes: number;
  recentDurations: number[];
  serviceElapsedMinutes: number;
  variability: number;
  paused: boolean;
  servedToday: number;
  mapX: number;
  mapY: number;
};

export type Prediction = {
  low: number;
  high: number;
  expected: number;
  effectiveAhead: number;
  unreportedAhead: number;
  clockLow: string;
  clockHigh: string;
};

export type QueueRow = Patient & {
  prediction: Prediction;
};

export type TechnicalQueueRow = Patient & {
  prediction: Prediction | null;
};

export type SimulationEvent =
  | 'next'
  | 'arrival'
  | 'cancel'
  | 'overdue'
  | 'priority'
  | 'pause'
  | 'recheck'
  | 'start'
  | 'complete';

const clinicDefinitions: Omit<
  Clinic,
  'patients' | 'recentDurations' | 'serviceElapsedMinutes'
>[] = [
  {
    id: 'green-field',
    name: '雲杉家庭診所',
    kind: '基層診所',
    region: '宜蘭縣',
    district: '宜蘭市',
    department: '家醫科',
    doctor: '林醫師',
    serviceTags: ['一般門診', '慢性病追蹤'],
    address: '宜蘭市城東生活圈',
    distanceKm: 0.8,
    currentNumber: 36,
    baseServiceMinutes: 4.8,
    variability: 1.4,
    paused: false,
    servedToday: 31,
    mapX: 31,
    mapY: 44,
  },
  {
    id: 'peace-united',
    name: '星禾聯合醫院',
    kind: '地區醫院',
    region: '宜蘭縣',
    district: '羅東鎮',
    department: '家醫科',
    doctor: '陳醫師',
    serviceTags: ['整合門診', '無障礙服務'],
    address: '羅東鎮北成生活圈',
    distanceKm: 2.1,
    currentNumber: 52,
    baseServiceMinutes: 5.9,
    variability: 2.1,
    paused: false,
    servedToday: 43,
    mapX: 58,
    mapY: 59,
  },
  {
    id: 'morning-light',
    name: '月灣社區醫院',
    kind: '區域醫院',
    region: '宜蘭縣',
    district: '冬山鄉',
    department: '家醫科',
    doctor: '王醫師',
    serviceTags: ['社區照護', '成人健檢'],
    address: '冬山鄉梅花生活圈',
    distanceKm: 3.4,
    currentNumber: 19,
    baseServiceMinutes: 6.6,
    variability: 2.6,
    paused: false,
    servedToday: 17,
    mapX: 18,
    mapY: 67,
  },
  {
    id: 'clear-heart',
    name: '青霧復健診所',
    kind: '基層診所',
    region: '宜蘭縣',
    district: '礁溪鄉',
    department: '骨科',
    doctor: '蔡醫師',
    serviceTags: ['骨科門診', '復健諮詢'],
    address: '礁溪鄉溫泉生活圈',
    distanceKm: 2.8,
    currentNumber: 27,
    baseServiceMinutes: 7.2,
    variability: 2.4,
    paused: false,
    servedToday: 24,
    mapX: 72,
    mapY: 34,
  },
  {
    id: 'north-star',
    name: '晴芽兒科診所',
    kind: '基層診所',
    region: '宜蘭縣',
    district: '五結鄉',
    department: '小兒科',
    doctor: '許醫師',
    serviceTags: ['兒童門診', '友善候診'],
    address: '五結鄉親河生活圈',
    distanceKm: 4.1,
    currentNumber: 41,
    baseServiceMinutes: 6.1,
    variability: 2.8,
    paused: false,
    servedToday: 35,
    mapX: 82,
    mapY: 50,
  },
  {
    id: 'sunny-river',
    name: '海棠耳鼻喉科',
    kind: '基層診所',
    region: '宜蘭縣',
    district: '蘇澳鎮',
    department: '耳鼻喉科',
    doctor: '周醫師',
    serviceTags: ['耳鼻喉門診', '預約優先'],
    address: '蘇澳鎮港灣生活圈',
    distanceKm: 5.2,
    currentNumber: 63,
    baseServiceMinutes: 4.2,
    variability: 1.9,
    paused: false,
    servedToday: 58,
    mapX: 76,
    mapY: 74,
  },
  {
    id: 'banqiao-care',
    name: '稻光家庭診所',
    kind: '基層診所',
    region: '宜蘭縣',
    district: '員山鄉',
    department: '家醫科',
    doctor: '黃醫師',
    serviceTags: ['家庭醫學', '高齡友善'],
    address: '員山鄉深溝生活圈',
    distanceKm: 7.6,
    currentNumber: 32,
    baseServiceMinutes: 5.2,
    variability: 1.7,
    paused: false,
    servedToday: 28,
    mapX: 45,
    mapY: 72,
  },
  {
    id: 'lanyang-care',
    name: '溪谷康健醫院',
    kind: '區域醫院',
    region: '宜蘭縣',
    district: '壯圍鄉',
    department: '骨科',
    doctor: '吳醫師',
    serviceTags: ['骨科門診', '影像檢查'],
    address: '壯圍鄉濱海生活圈',
    distanceKm: 1.9,
    currentNumber: 46,
    baseServiceMinutes: 7.7,
    variability: 3.1,
    paused: false,
    servedToday: 39,
    mapX: 61,
    mapY: 41,
  },
];

function buildPatients(start: number, count: number, seed: number): Patient[] {
  return Array.from({ length: count }, (_, index) => {
    let status: QueueStatus = 'reported';
    if ((index + seed) % 9 === 4) status = 'unreported';
    if ((index + seed) % 13 === 8) status = 'overdue';
    // Existing preset overdue rows represent patients already in the return queue.
    return { ticket: start + index, status, recheckedIn: status === 'overdue' };
  });
}

function buildDurations(
  base: number,
  variability: number,
  seed: number,
): number[] {
  return Array.from({ length: 6 }, (_, index) =>
    round1(Math.max(2.2, base + Math.sin(index + seed) * variability * 0.72)),
  );
}

export function createInitialClinics(): Clinic[] {
  return clinicDefinitions.map((definition, index) => {
    const recentDurations = buildDurations(
      definition.baseServiceMinutes,
      definition.variability,
      index,
    );

    return {
      ...definition,
      patients: buildPatients(
        definition.currentNumber + 1,
        9 + ((index * 3) % 11),
        index,
      ),
      recentDurations,
      serviceElapsedMinutes:
        definition.baseServiceMinutes * (0.18 + (index % 4) * 0.09),
    };
  });
}

export function average(values: number[]): number {
  return (
    values.reduce((sum, value) => sum + value, 0) / Math.max(values.length, 1)
  );
}

function serviceIntervalForClinic(clinic: Clinic): number {
  return (
    average(clinic.recentDurations) * 0.68 + clinic.baseServiceMinutes * 0.32
  );
}

export function effectiveQueue(clinic: Clinic): Patient[] {
  const priority = clinic.patients.filter(
    (patient) => patient.status === 'priority',
  );
  const reported = clinic.patients
    .filter((patient) => patient.status === 'reported')
    .sort((a, b) => a.ticket - b.ticket);
  const overdue = clinic.patients
    .filter((patient) => patient.status === 'overdue' && patient.recheckedIn === true)
    .sort((a, b) => a.ticket - b.ticket);
  const insertionPoint = Math.min(3, reported.length);
  return [
    ...priority,
    ...reported.slice(0, insertionPoint),
    ...overdue,
    ...reported.slice(insertionPoint),
  ];
}

export function estimateForTicket(
  clinic: Clinic,
  ticket: number,
  referenceTime: Date,
): Prediction {
  const queue = effectiveQueue(clinic);
  const patient = clinic.patients.find(
    (candidate) => candidate.ticket === ticket,
  );
  const queueIndex = queue.findIndex(
    (candidate) => candidate.ticket === ticket,
  );
  const isFutureTicket = !patient || patient.status === 'cancelled';
  const assumedIndex = isFutureTicket
    ? queue.length
    : patient?.status === 'unreported'
      ? queue.filter((candidate) => candidate.ticket < ticket).length
      : Math.max(0, queueIndex);
  const effectiveAhead = Math.max(0, assumedIndex);
  const unreportedAhead = clinic.patients.filter(
    (candidate) =>
      candidate.status === 'unreported' && candidate.ticket < ticket,
  ).length;
  const predictedInterval = serviceIntervalForClinic(clinic);
  const uncertainArrivals = unreportedAhead * 0.42 * predictedInterval;
  const pauseBuffer = clinic.paused ? 13 : 0;
  const completedCurrentService = Math.min(
    clinic.serviceElapsedMinutes,
    predictedInterval * 0.98,
  );
  const expected = Math.max(
    0.5,
    predictedInterval * (effectiveAhead + 0.72) +
      uncertainArrivals +
      pauseBuffer -
      completedCurrentService,
  );
  const spread = Math.max(
    2,
    clinic.variability * Math.sqrt(effectiveAhead + 1) * 0.9 +
      unreportedAhead * 0.75 +
      (clinic.paused ? 5 : 0),
  );
  const lowExact = Math.max(0.5, expected - spread);
  const highExact = Math.max(lowExact + 1.5, expected + spread);
  const low = Math.max(1, Math.floor(lowExact));
  const high = Math.max(low + 2, Math.ceil(highExact));
  return {
    low,
    high,
    expected: round1(expected),
    effectiveAhead,
    unreportedAhead,
    clockLow: addMinutes(referenceTime, lowExact),
    clockHigh: addMinutes(referenceTime, highExact),
  };
}

export function queueRows(clinic: Clinic, referenceTime: Date): QueueRow[] {
  return effectiveQueue(clinic)
    .slice(0, 9)
    .map((patient) => ({
      ...patient,
      prediction: estimateForTicket(clinic, patient.ticket, referenceTime),
    }));
}

export function technicalQueueRows(
  clinic: Clinic,
  referenceTime: Date,
): TechnicalQueueRow[] {
  return [...clinic.patients]
    .sort((a, b) => {
      if (a.status === 'priority' && b.status !== 'priority') return -1;
      if (b.status === 'priority' && a.status !== 'priority') return 1;
      return a.ticket - b.ticket;
    })
    .slice(0, 12)
    .map((patient) => ({
      ...patient,
      prediction:
        !isWaitingForCall(patient)
          ? null
          : estimateForTicket(clinic, patient.ticket, referenceTime),
    }));
}

export function nowRegistrationEstimate(
  clinic: Clinic,
  referenceTime: Date,
): Prediction {
  const nextTicket = Math.max(
    clinic.currentNumber + 1,
    ...clinic.patients.map((patient) => patient.ticket + 1),
  );
  return estimateForTicket(clinic, nextTicket, referenceTime);
}

export function pulseClinic(
  clinic: Clinic,
  elapsedSeconds = 5,
): { clinic: Clinic; message?: string } {
  if (clinic.paused) return { clinic };

  const elapsedMinutes = clamp(elapsedSeconds, 0, 30) / 60;
  const serviceInterval = serviceIntervalForClinic(clinic);
  const serviceElapsedMinutes = clinic.serviceElapsedMinutes + elapsedMinutes;

  if (serviceElapsedMinutes < serviceInterval) {
    return { clinic: { ...clinic, serviceElapsedMinutes } };
  }

  const called = effectiveQueue(clinic)[0];
  if (!called) {
    return {
      clinic: {
        ...clinic,
        patients: finishActivePatients(clinic.patients),
        serviceElapsedMinutes: Math.min(serviceElapsedMinutes, serviceInterval),
      },
    };
  }

  return {
    clinic: {
      ...clinic,
      currentNumber: called.ticket,
      patients: recordCall(clinic.patients, called.ticket),
      recentDurations: [
        ...clinic.recentDurations.slice(-5),
        round1(serviceInterval),
      ],
      serviceElapsedMinutes: Math.max(
        0,
        serviceElapsedMinutes - serviceInterval,
      ),
      servedToday: clinic.servedToday + 1,
    },
    message: `叫號 ${padTicket(called.ticket)}，後續預估已向前更新`,
  };
}

export function simulateEvent(
  clinic: Clinic,
  event: SimulationEvent,
  ticket?: number,
): { clinic: Clinic; message: string } {
  if (event === 'pause') {
    const paused = !clinic.paused;
    return {
      clinic: { ...clinic, paused },
      message: paused
        ? '醫師暫停看診，預測區間已放寬'
        : '醫師恢復看診，已重新計算隊列',
    };
  }

  if (event === 'next') {
    if (clinic.paused) return { clinic, message: '診間暫停中，無法叫下一號' };
    const queue = effectiveQueue(clinic);
    const called = queue[0];
    if (!called) return {
      clinic: { ...clinic, patients: finishActivePatients(clinic.patients) },
      message: '目前沒有可叫號的已報到病患',
    };
    const duration = round1(
      clamp(
        clinic.baseServiceMinutes +
          (Math.random() - 0.5) * clinic.variability * 2,
        2.2,
        14,
      ),
    );
    return {
      clinic: {
        ...clinic,
        currentNumber: called.ticket,
        patients: recordCall(clinic.patients, called.ticket),
        recentDurations: [...clinic.recentDurations.slice(-5), duration],
        serviceElapsedMinutes: 0,
        servedToday: clinic.servedToday + 1,
      },
      message: `叫號 ${padTicket(called.ticket)}，後續預估已向前更新`,
    };
  }

  if (event === 'arrival') {
    const arrival = clinic.patients.find(
      (patient) => patient.status === 'unreported' && (ticket === undefined || patient.ticket === ticket),
    );
    if (!arrival) return { clinic, message: '目前沒有未報到病患可完成報到' };
    return {
      clinic: {
        ...clinic,
        patients: clinic.patients.map((patient) =>
          patient.ticket === arrival.ticket
            ? { ...patient, status: 'reported' }
            : patient,
        ),
      },
      message: `${padTicket(arrival.ticket)} 號完成報到，已加入有效隊列`,
    };
  }

  if (event === 'cancel') {
    const candidates = clinic.patients.filter(
      (patient) =>
        ['reported', 'unreported', 'overdue', 'priority'].includes(patient.status),
    );
    const cancelled = ticket === undefined
      ? candidates[Math.min(3, candidates.length - 1)]
      : candidates.find((patient) => patient.ticket === ticket);
    if (!cancelled) return { clinic, message: '目前沒有可取消的候診號碼' };
    return {
      clinic: {
        ...clinic,
        patients: clinic.patients.map((patient) =>
          patient.ticket === cancelled.ticket
            ? { ...patient, status: 'cancelled' }
            : patient,
        ),
      },
      message: `${padTicket(cancelled.ticket)} 號取消，後續等待時間已縮短`,
    };
  }

  if (event === 'overdue') {
    const overdue = ticket === undefined
      ? effectiveQueue(clinic).find((patient) => patient.status === 'reported')
      : clinic.patients.find((patient) => patient.ticket === ticket &&
          ['reported', 'priority', 'called'].includes(patient.status));
    if (!overdue) return { clinic, message: '目前沒有可標記過號的病患' };
    return {
      clinic: {
        ...clinic,
        patients: clinic.patients.map((patient) =>
          patient.ticket === overdue.ticket
            ? { ...patient, status: 'overdue', recheckedIn: false }
            : patient,
        ),
      },
      message: `${padTicket(overdue.ticket)} 號過號，已依候診規則重新排序`,
    };
  }

  if (event === 'recheck' || event === 'start' || event === 'complete') {
    const candidate = clinic.patients.find((patient) =>
      (ticket === undefined || patient.ticket === ticket) &&
      (event === 'recheck' ? patient.status === 'overdue' && !patient.recheckedIn
        : event === 'start' ? patient.status === 'called'
          : patient.status === 'called' || patient.status === 'in_service'));
    if (!candidate) return { clinic, message: '此號碼目前無法進行該狀態變更' };
    return {
      clinic: { ...clinic, patients: clinic.patients.map((patient) =>
        patient.ticket !== candidate.ticket ? patient
          : event === 'recheck' ? { ...patient, recheckedIn: true }
            : { ...patient, status: event === 'start' ? 'in_service' : 'completed' }) },
      message: event === 'recheck' ? `${padTicket(candidate.ticket)} 號重新報到，已加入過號候補`
        : event === 'start' ? `${padTicket(candidate.ticket)} 號開始看診`
          : `${padTicket(candidate.ticket)} 號已完成看診`,
    };
  }

  const nextTicket =
    Math.max(...clinic.patients.map((patient) => patient.ticket), clinic.currentNumber) + 1;
  return {
    clinic: {
      ...clinic,
      patients: [
        { ticket: nextTicket, status: 'priority' },
        ...clinic.patients,
      ],
    },
    message: `臨時插號 ${padTicket(nextTicket)}，預測區間已重新計算`,
  };
}

/** A ticket is an identifier, never proof that a patient has already been called. */
export function ticketState(clinic: Clinic, ticket: number): QueueStatus | 'unknown' {
  return clinic.patients.find((patient) => patient.ticket === ticket)?.status ?? 'unknown';
}

export function isTicketCalled(clinic: Clinic, ticket: number): boolean {
  return ['called', 'in_service', 'completed'].includes(ticketState(clinic, ticket));
}

function isWaitingForCall(patient: Patient): boolean {
  return patient.status === 'reported' || patient.status === 'priority' ||
    (patient.status === 'overdue' && patient.recheckedIn === true);
}

function finishActivePatients(patients: Patient[]): Patient[] {
  return patients.map((patient) => patient.status === 'called' || patient.status === 'in_service'
    ? { ...patient, status: 'completed' } : patient);
}

function recordCall(patients: Patient[], ticket: number): Patient[] {
  return finishActivePatients(patients).map((patient) => patient.ticket === ticket
    ? { ...patient, status: 'called', callCount: (patient.callCount ?? 0) + 1 }
    : patient);
}

export function ticketPresentation(clinic: Clinic, ticket: number): {
  showEstimate: boolean; label: string; description: string;
} {
  const patient = clinic.patients.find((item) => item.ticket === ticket);
  const status = ticketState(clinic, ticket);
  const descriptions: Record<QueueStatus | 'unknown', string> = {
    reported: '已加入候診隊列', priority: '已加入優先候診隊列',
    unreported: '請先完成報到，報到後才能確認候診順序',
    overdue: patient?.recheckedIn ? '已重新報到，正在等候回補叫號' : '請重新報到後等候回補叫號',
    called: '此號碼已叫號，請留意診間通知', in_service: '此號碼正在看診',
    completed: '此號碼已完成看診', cancelled: '此號碼已取消，不列入候診隊列',
    unknown: '此情境沒有此號碼的叫號紀錄，請確認院所與掛號號碼',
  };
  return { showEstimate: patient ? isWaitingForCall(patient) : false,
    label: status === 'unknown' ? '查無號碼' : statusLabel(status), description: descriptions[status] };
}

export function padTicket(ticket: number): string {
  return String(ticket).padStart(3, '0');
}

export function statusLabel(status: QueueStatus): string {
  if (status === 'called') return '已叫號';
  if (status === 'in_service') return '看診中';
  if (status === 'completed') return '已完成看診';
  if (status === 'cancelled') return '已取消';
  if (status === 'priority') return '臨時插號';
  if (status === 'overdue') return '過號候補';
  if (status === 'unreported') return '尚未報到';
  return '已報到';
}

function addMinutes(referenceTime: Date, minutes: number): string {
  return new Intl.DateTimeFormat('zh-TW', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(new Date(referenceTime.getTime() + minutes * 60_000));
}

function round1(value: number): number {
  return Math.round(value * 10) / 10;
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}
