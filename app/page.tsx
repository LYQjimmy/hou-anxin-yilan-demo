'use client';

import {
  Activity,
  AlertTriangle,
  ArrowRight,
  ArrowUpRight,
  BellRing,
  CheckCircle2,
  CirclePause,
  Clock3,
  Cross,
  Database,
  Gauge,
  HeartPulse,
  Info,
  ListFilter,
  LocateFixed,
  Map,
  MapPin,
  Navigation,
  Play,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
  Sparkles,
  TimerReset,
  UserCheck,
  UserMinus,
  UserRoundX,
  Users,
  Zap,
} from 'lucide-react';
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import {
  average,
  createInitialClinics,
  effectiveQueue,
  estimateForTicket,
  nowRegistrationEstimate,
  padTicket,
  pulseClinic,
  queueRows,
  simulateEvent,
  statusLabel,
  technicalQueueRows,
  type Clinic,
  type Prediction,
  type QueueStatus,
  type SimulationEvent,
  type TechnicalQueueRow,
} from '@/lib/simulation';

type ViewMode = 'public' | 'board' | 'technical';

type EventEntry = {
  id: number;
  atSecond: number;
  message: string;
  kind: 'system' | SimulationEvent;
};

type RecalculationSummary = {
  event: SimulationEvent;
  message: string;
  reason: string;
  beforeAhead: number;
  afterAhead: number;
  before: Prediction;
  after: Prediction;
  changeMinutes: number;
  atSecond: number;
};

const SIMULATION_START_MS = Date.parse('2026-09-01T14:30:00+08:00');
const UPDATE_INTERVAL_SECONDS = 5;
const departments: Clinic['department'][] = [
  '家醫科',
  '骨科',
  '耳鼻喉科',
  '小兒科',
];
const districts = [
  '全部鄉鎮',
  '宜蘭市',
  '羅東鎮',
  '冬山鄉',
  '礁溪鄉',
  '五結鄉',
  '蘇澳鎮',
  '員山鄉',
  '壯圍鄉',
];

const timeFormatter = new Intl.DateTimeFormat('zh-TW', {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
  timeZone: 'Asia/Taipei',
});

function simulationDate(second: number): Date {
  return new Date(SIMULATION_START_MS + second * 1_000);
}

function formatSimulationTime(second: number): string {
  return timeFormatter.format(simulationDate(second));
}

function round1(value: number): number {
  return Math.round(value * 10) / 10;
}

function reasonForEvent(event: SimulationEvent, clinic: Clinic): string {
  if (event === 'next') return '完成叫號後，前方有效候診順位向前推進。';
  if (event === 'arrival')
    return '未報到號碼完成報到，有效候診隊列已重新建立。';
  if (event === 'cancel') return '候診號碼取消後，不再列入有效候診隊列。';
  if (event === 'overdue') return '過號號碼移至候補位置，後續順序重新計算。';
  if (event === 'priority')
    return '臨時插號加入前方，後續號碼等待時間向後調整。';
  return clinic.paused
    ? '醫師暫停看診，後續叫號時間加入暫停緩衝。'
    : '醫師恢復看診，移除暫停緩衝並重新計算。';
}

export default function Home() {
  const [clinics, setClinics] = useState(createInitialClinics);
  const [selectedId, setSelectedId] = useState('green-field');
  const [department, setDepartment] = useState<Clinic['department']>('家醫科');
  const [district, setDistrict] = useState('全部鄉鎮');
  const [trackedInput, setTrackedInput] = useState('042');
  const [trackedTicket, setTrackedTicket] = useState(42);
  const [viewMode, setViewMode] = useState<ViewMode>('public');
  const [mapMode, setMapMode] = useState(false);
  const [showInfo, setShowInfo] = useState(false);
  const [simulationSecond, setSimulationSecond] = useState(0);
  const [lastUpdatedSecond, setLastUpdatedSecond] = useState(0);
  const [notice, setNotice] = useState('已載入宜蘭縣模擬候診情境');
  const [recalculation, setRecalculation] =
    useState<RecalculationSummary | null>(null);
  const [eventLog, setEventLog] = useState<EventEntry[]>([
    {
      id: 1,
      atSecond: 0,
      message: '模擬情境已建立，等待第一筆操作事件',
      kind: 'system',
    },
  ]);
  const eventIdRef = useRef(2);
  const simulationSecondRef = useRef(0);
  const clinicsRef = useRef(clinics);
  const selectedIdRef = useRef(selectedId);
  const trackedTicketRef = useRef(trackedTicket);

  const referenceTime = simulationDate(simulationSecond);
  const countdown =
    UPDATE_INTERVAL_SECONDS - (simulationSecond % UPDATE_INTERVAL_SECONDS);
  const selectedClinic =
    clinics.find((clinic) => clinic.id === selectedId) ?? clinics[0];
  const prediction = estimateForTicket(
    selectedClinic,
    trackedTicket,
    referenceTime,
  );
  const rows = queueRows(selectedClinic, referenceTime);
  const technicalRows = technicalQueueRows(selectedClinic, referenceTime);
  const nowEstimate = nowRegistrationEstimate(selectedClinic, referenceTime);
  const isCalled = trackedTicket <= selectedClinic.currentNumber;

  const visibleClinics = useMemo(
    () =>
      clinics.filter(
        (clinic) =>
          clinic.department === department &&
          (district === '全部鄉鎮' || clinic.district === district),
      ),
    [clinics, department, district],
  );

  const addEventEntries = useCallback(
    (
      entries: Array<
        Omit<EventEntry, 'id' | 'atSecond'> & { atSecond?: number }
      >,
    ) => {
      const prepared = entries.map((entry) => ({
        ...entry,
        id: eventIdRef.current++,
        atSecond: entry.atSecond ?? simulationSecond,
      }));
      setEventLog((current) => [...prepared, ...current].slice(0, 10));
    },
    [simulationSecond],
  );

  useEffect(() => {
    const timer = window.setInterval(() => {
      simulationSecondRef.current += 1;
      const nextSecond = simulationSecondRef.current;
      setSimulationSecond(nextSecond);

      if (nextSecond % UPDATE_INTERVAL_SECONDS === 0) {
        const currentClinics = clinicsRef.current;
        const selectedIndex = currentClinics.findIndex(
          (clinic) => clinic.id === selectedIdRef.current,
        );
        const selectedBefore =
          currentClinics[selectedIndex] ?? currentClinics[0];
        const pulseResults = currentClinics.map((clinic) =>
          pulseClinic(clinic, UPDATE_INTERVAL_SECONDS),
        );
        const nextClinics = pulseResults.map((result) => result.clinic);
        const selectedPulse = pulseResults[selectedIndex] ?? pulseResults[0];

        clinicsRef.current = nextClinics;
        setClinics(nextClinics);
        setLastUpdatedSecond(nextSecond);

        if (selectedPulse?.message) {
          const before = estimateForTicket(
            selectedBefore,
            trackedTicketRef.current,
            simulationDate(nextSecond),
          );
          const after = estimateForTicket(
            selectedPulse.clinic,
            trackedTicketRef.current,
            simulationDate(nextSecond),
          );
          setRecalculation({
            event: 'next',
            message: selectedPulse.message,
            reason: reasonForEvent('next', selectedPulse.clinic),
            beforeAhead: before.effectiveAhead,
            afterAhead: after.effectiveAhead,
            before,
            after,
            changeMinutes: round1(after.expected - before.expected),
            atSecond: nextSecond,
          });
          setEventLog((current) => {
            const automaticEntries: EventEntry[] = [
              {
                id: eventIdRef.current++,
                atSecond: nextSecond,
                message: '預測重新計算完成',
                kind: 'system',
              },
              {
                id: eventIdRef.current++,
                atSecond: nextSecond,
                message: selectedPulse.message ?? '',
                kind: 'next',
              },
            ];
            return [...automaticEntries, ...current].slice(0, 10);
          });
          setNotice(`${selectedPulse.message}；預測重新計算完成`);
        } else {
          setNotice('模擬候診進度已同步；無新事件時預估將平滑更新');
        }
      }
    }, 1_000);
    return () => window.clearInterval(timer);
  }, []);

  function selectClinic(clinic: Clinic) {
    const queue = effectiveQueue(clinic);
    const suggestedTicket = Math.max(
      clinic.currentNumber + 1,
      queue[Math.min(5, Math.max(0, queue.length - 1))]?.ticket ??
        clinic.currentNumber + 4,
    );
    selectedIdRef.current = clinic.id;
    trackedTicketRef.current = suggestedTicket;
    setSelectedId(clinic.id);
    setTrackedTicket(suggestedTicket);
    setTrackedInput(padTicket(suggestedTicket));
    setRecalculation(null);
    setNotice(`已選擇 ${clinic.name}・${clinic.department}｜${clinic.doctor}`);
  }

  function searchTicket() {
    const parsed = Number.parseInt(trackedInput, 10);
    if (!Number.isFinite(parsed) || parsed <= 0 || parsed > 999) {
      setNotice('請輸入 001–999 的模擬掛號號碼');
      return;
    }
    trackedTicketRef.current = parsed;
    setTrackedTicket(parsed);
    setRecalculation(null);
    const exists = selectedClinic.patients.some(
      (patient) => patient.ticket === parsed && patient.status !== 'cancelled',
    );
    setNotice(
      exists
        ? `已定位 ${selectedClinic.name} ${padTicket(parsed)} 號並更新候診預估`
        : `此情境沒有 ${padTicket(parsed)} 號，暫以現在加入隊列估算`,
    );
  }

  function handleSimulationEvent(event: SimulationEvent) {
    const before = estimateForTicket(
      selectedClinic,
      trackedTicket,
      referenceTime,
    );
    const result = simulateEvent(selectedClinic, event);
    const after = estimateForTicket(
      result.clinic,
      trackedTicket,
      referenceTime,
    );
    const summary: RecalculationSummary = {
      event,
      message: result.message,
      reason: reasonForEvent(event, result.clinic),
      beforeAhead: before.effectiveAhead,
      afterAhead: after.effectiveAhead,
      before,
      after,
      changeMinutes: round1(after.expected - before.expected),
      atSecond: simulationSecond,
    };

    const nextClinics = clinicsRef.current.map((clinic) =>
      clinic.id === selectedClinic.id ? result.clinic : clinic,
    );
    clinicsRef.current = nextClinics;
    setClinics(nextClinics);
    setLastUpdatedSecond(simulationSecond);
    setRecalculation(summary);
    setNotice(`${result.message}；預測重新計算完成`);
    addEventEntries([
      { message: '預測重新計算完成', kind: 'system' },
      { message: result.message, kind: event },
    ]);
  }

  function resetSimulation() {
    const initialClinics = createInitialClinics();
    clinicsRef.current = initialClinics;
    selectedIdRef.current = 'green-field';
    trackedTicketRef.current = 42;
    setClinics(initialClinics);
    setSelectedId('green-field');
    setTrackedInput('042');
    setTrackedTicket(42);
    simulationSecondRef.current = 0;
    setSimulationSecond(0);
    setLastUpdatedSecond(0);
    setRecalculation(null);
    setEventLog([
      {
        id: 1,
        atSecond: 0,
        message: '模擬情境已重設，等待第一筆操作事件',
        kind: 'system',
      },
    ]);
    eventIdRef.current = 2;
    setNotice('已載入宜蘭縣模擬候診情境');
  }

  return (
    <main className="min-h-screen bg-background text-foreground">
      <div className="simulation-banner">
        <ShieldCheck className="size-3.5 shrink-0" />
        <span>
          競賽概念驗證版｜本網站院所名稱、候診人數與叫號資料皆為模擬資料，用於展示系統架構與即時預測機制，不代表真實醫療資訊。
        </span>
      </div>

      <header className="sticky top-0 z-40 border-b border-border/80 bg-background/92 backdrop-blur-xl">
        <div className="mx-auto flex min-h-18 max-w-[1480px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6 lg:px-9">
          <div className="flex items-center gap-3">
            <span className="brand-mark" aria-hidden="true">
              <Cross className="size-4" strokeWidth={3} />
            </span>
            <div>
              <p className="text-[17px] font-bold tracking-[-0.02em]">候安心</p>
              <p className="text-[11px] tracking-[0.06em] text-muted-foreground">
                宜蘭智慧候診・概念驗證版
              </p>
            </div>
          </div>

          <div className="order-3 w-full justify-center md:order-2 md:flex md:w-auto">
            <nav
              className="mx-auto flex h-10 w-full items-center rounded-lg bg-muted/70 p-1 md:w-auto"
              aria-label="網站模式"
            >
              {(
                [
                  ['public', '民眾查詢'],
                  ['board', '院內看板'],
                  ['technical', '技術展示'],
                ] as const
              ).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  className={`h-8 flex-1 rounded-md px-3.5 text-sm font-semibold transition ${viewMode === value ? 'bg-card text-foreground shadow-sm' : 'text-muted-foreground hover:text-foreground'}`}
                  aria-current={viewMode === value ? 'page' : undefined}
                  onClick={() => setViewMode(value)}
                >
                  {label}
                </button>
              ))}
            </nav>
          </div>

          <div className="order-2 flex items-center gap-2 md:order-3">
            <div className="clock-chip hidden lg:flex">
              <Clock3 className="size-3.5" />
              <span>模擬現在時間</span>
              <strong>{formatSimulationTime(simulationSecond)}</strong>
            </div>
            <Button
              variant="outline"
              className="h-10 rounded-full px-3 sm:px-4"
              aria-expanded={showInfo}
              onClick={() => setShowInfo((value) => !value)}
            >
              <Info data-icon="inline-start" />
              <span className="hidden sm:inline">資料說明</span>
            </Button>
          </div>
        </div>
      </header>

      {showInfo && (
        <section
          className="border-b border-primary/15 bg-primary/7"
          aria-label="模擬資料使用說明"
        >
          <div className="mx-auto grid max-w-[1480px] gap-3 px-5 py-4 text-sm lg:grid-cols-[auto_1fr_auto] lg:items-center lg:px-9">
            <span className="grid size-9 place-items-center rounded-xl bg-primary text-primary-foreground">
              <ShieldCheck className="size-4" />
            </span>
            <div>
              <p className="font-bold">Demo 與真實醫療系統的界線</p>
              <p className="mt-0.5 leading-6 text-muted-foreground">
                本站未串接任何真實院所或患者資料；所有資料均在瀏覽器內建立，只用來驗證候診流程、隊列重建與預測介面。
              </p>
            </div>
            <Badge
              variant="outline"
              className="w-fit border-primary/20 text-primary"
            >
              不提供掛號、診斷或治療建議
            </Badge>
          </div>
        </section>
      )}

      {viewMode === 'public' && (
        <PublicDashboard
          clinics={clinics}
          visibleClinics={visibleClinics}
          selectedClinic={selectedClinic}
          department={department}
          district={district}
          trackedInput={trackedInput}
          trackedTicket={trackedTicket}
          prediction={prediction}
          rows={rows}
          nowEstimate={nowEstimate}
          isCalled={isCalled}
          mapMode={mapMode}
          simulationSecond={simulationSecond}
          lastUpdatedSecond={lastUpdatedSecond}
          countdown={countdown}
          notice={notice}
          setDepartment={setDepartment}
          setDistrict={setDistrict}
          setTrackedInput={setTrackedInput}
          setMapMode={setMapMode}
          selectClinic={selectClinic}
          searchTicket={searchTicket}
          setViewMode={setViewMode}
        />
      )}

      {viewMode === 'board' && (
        <BoardView
          clinic={selectedClinic}
          rows={rows}
          simulationSecond={simulationSecond}
          lastUpdatedSecond={lastUpdatedSecond}
          countdown={countdown}
          setViewMode={setViewMode}
        />
      )}

      {viewMode === 'technical' && (
        <TechnicalView
          clinic={selectedClinic}
          trackedTicket={trackedTicket}
          prediction={prediction}
          technicalRows={technicalRows}
          eventLog={eventLog}
          recalculation={recalculation}
          simulationSecond={simulationSecond}
          lastUpdatedSecond={lastUpdatedSecond}
          handleSimulationEvent={handleSimulationEvent}
          resetSimulation={resetSimulation}
          setViewMode={setViewMode}
        />
      )}

      <footer className="border-t border-border bg-card/80">
        <div className="mx-auto flex max-w-[1480px] flex-col justify-between gap-4 px-5 py-7 text-xs text-muted-foreground sm:flex-row sm:items-center lg:px-9">
          <div>
            <p className="font-semibold text-foreground">
              候安心・2026 智慧創新應用大賽概念驗證版
            </p>
            <p className="mt-1">
              所有院所、候診號碼、事件與預測參數皆為模擬資料。
            </p>
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-2">
            <a
              className="source-link"
              href="https://cht5g.com.tw/index-smart.html"
              target="_blank"
              rel="noreferrer"
            >
              競賽官方資料
            </a>
            <a
              className="source-link"
              href="https://lightgbm.readthedocs.io/en/latest/Parameters.html"
              target="_blank"
              rel="noreferrer"
            >
              LightGBM 官方文件
            </a>
            <a
              className="source-link"
              href="https://hl7.org/fhir/"
              target="_blank"
              rel="noreferrer"
            >
              HL7 FHIR
            </a>
          </div>
        </div>
      </footer>
    </main>
  );
}

type PublicDashboardProps = {
  clinics: Clinic[];
  visibleClinics: Clinic[];
  selectedClinic: Clinic;
  department: Clinic['department'];
  district: string;
  trackedInput: string;
  trackedTicket: number;
  prediction: Prediction;
  rows: ReturnType<typeof queueRows>;
  nowEstimate: Prediction;
  isCalled: boolean;
  mapMode: boolean;
  simulationSecond: number;
  lastUpdatedSecond: number;
  countdown: number;
  notice: string;
  setDepartment: (value: Clinic['department']) => void;
  setDistrict: (value: string) => void;
  setTrackedInput: (value: string) => void;
  setMapMode: (value: boolean) => void;
  selectClinic: (clinic: Clinic) => void;
  searchTicket: () => void;
  setViewMode: (mode: ViewMode) => void;
};

function PublicDashboard(props: PublicDashboardProps) {
  const {
    clinics,
    visibleClinics,
    selectedClinic,
    department,
    district,
    trackedInput,
    trackedTicket,
    prediction,
    rows,
    nowEstimate,
    isCalled,
    mapMode,
    simulationSecond,
    lastUpdatedSecond,
    countdown,
    notice,
    setDepartment,
    setDistrict,
    setTrackedInput,
    setMapMode,
    selectClinic,
    searchTicket,
    setViewMode,
  } = props;
  const activePatients = clinics.reduce(
    (sum, clinic) =>
      sum +
      clinic.patients.filter((patient) => patient.status !== 'cancelled')
        .length,
    0,
  );

  return (
    <div className="mx-auto max-w-[1480px] px-4 py-7 sm:px-6 lg:px-9 lg:py-9">
      <section className="mb-6 flex flex-col justify-between gap-5 xl:flex-row xl:items-end">
        <div>
          <div className="mb-2 flex items-center gap-2 text-xs font-semibold tracking-[0.08em] text-primary">
            <Sparkles className="size-3.5" /> 競賽概念驗證版・宜蘭縣模擬情境
          </div>
          <h1 className="max-w-3xl text-3xl font-extrabold tracking-[-0.045em] sm:text-4xl">
            不是只看叫到幾號，
            <span className="text-primary">而是知道還要等多久。</span>
          </h1>
          <p className="mt-3 max-w-2xl text-sm leading-6 text-muted-foreground">
            比較模擬院所候診狀況，再以院所、門診與掛號號碼查看動態叫號區間。
          </p>
        </div>
        <div className="grid min-w-fit grid-cols-3 overflow-hidden rounded-2xl border border-border bg-card shadow-sm">
          <Metric label="模擬院所" value={String(clinics.length)} suffix="家" />
          <Metric
            label="模擬候診"
            value={String(activePatients)}
            suffix="人"
            bordered
          />
          <Metric label="資料狀態" value="即時模擬" accent />
        </div>
      </section>

      <SimulationClockStrip
        simulationSecond={simulationSecond}
        lastUpdatedSecond={lastUpdatedSecond}
        countdown={countdown}
      />

      <div className="mt-7 grid gap-7 xl:grid-cols-[minmax(0,1.08fr)_minmax(420px,0.92fr)]">
        <section aria-labelledby="nearby-title">
          <div className="mb-4 flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
            <div>
              <p className="eyebrow">SEARCH FACILITIES</p>
              <h2 id="nearby-title" className="section-title">
                搜尋模擬院所
              </h2>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">
                依鄉鎮與科別比較候診時間，不形成院所排名。
              </p>
            </div>
            <Button
              variant="ghost"
              className="w-fit rounded-full text-muted-foreground"
              onClick={() => setMapMode(!mapMode)}
            >
              {mapMode ? (
                <ListFilter data-icon="inline-start" />
              ) : (
                <Map data-icon="inline-start" />
              )}
              {mapMode ? '列表模式' : '院所地圖'}
            </Button>
          </div>

          <Card className="mb-4 rounded-2xl border-border py-4">
            <CardContent className="grid gap-3 sm:grid-cols-2">
              <label className="field-shell">
                <span>宜蘭鄉鎮</span>
                <div className="relative">
                  <LocateFixed className="pointer-events-none absolute left-3.5 top-1/2 z-10 size-4 -translate-y-1/2 text-primary" />
                  <select
                    className="native-select"
                    value={district}
                    onChange={(event) => setDistrict(event.target.value)}
                    aria-label="選擇宜蘭鄉鎮"
                  >
                    {districts.map((item) => (
                      <option key={item} value={item}>
                        {item}
                      </option>
                    ))}
                  </select>
                </div>
              </label>
              <label className="field-shell">
                <span>科別</span>
                <div className="relative">
                  <HeartPulse className="pointer-events-none absolute left-3.5 top-1/2 z-10 size-4 -translate-y-1/2 text-primary" />
                  <select
                    className="native-select"
                    value={department}
                    onChange={(event) =>
                      setDepartment(event.target.value as Clinic['department'])
                    }
                    aria-label="選擇科別"
                  >
                    {departments.map((item) => (
                      <option key={item} value={item}>
                        {item}
                      </option>
                    ))}
                  </select>
                </div>
              </label>
            </CardContent>
          </Card>

          <div className="mb-3 rounded-2xl border border-amber-200/70 bg-amber-50/80 px-4 py-3 text-xs leading-5 text-amber-950">
            候診時間僅供就醫時間安排參考，不代表各院所醫療能力或服務內容相同。
          </div>

          {mapMode ? (
            <SimulationMap
              clinics={clinics}
              selectedId={selectedClinic.id}
              selectClinic={selectClinic}
            />
          ) : visibleClinics.length ? (
            <div className="space-y-3">
              {visibleClinics.map((clinic) => (
                <ClinicCard
                  key={clinic.id}
                  clinic={clinic}
                  active={clinic.id === selectedClinic.id}
                  referenceTime={simulationDate(simulationSecond)}
                  onSelect={() => selectClinic(clinic)}
                />
              ))}
            </div>
          ) : (
            <EmptyResult
              onReset={() => {
                setDistrict('全部鄉鎮');
                setDepartment('家醫科');
              }}
            />
          )}
        </section>

        <section aria-labelledby="my-queue-title" className="min-w-0">
          <div className="mb-4">
            <p className="eyebrow">MY QUEUE</p>
            <h2 id="my-queue-title" className="section-title">
              查詢我的候診
            </h2>
            <p className="mt-1 text-xs leading-5 text-muted-foreground">
              模擬查詢需同時指定院所、門診與掛號號碼。
            </p>
          </div>

          <Card className="mb-4 rounded-3xl border-border shadow-sm">
            <CardContent className="grid gap-3 sm:grid-cols-2">
              <label className="field-shell sm:col-span-2">
                <span>我的院所</span>
                <div className="relative">
                  <MapPin className="pointer-events-none absolute left-3.5 top-1/2 z-10 size-4 -translate-y-1/2 text-primary" />
                  <select
                    className="native-select"
                    value={selectedClinic.id}
                    onChange={(event) => {
                      const clinic = clinics.find(
                        (item) => item.id === event.target.value,
                      );
                      if (clinic) selectClinic(clinic);
                    }}
                    aria-label="選擇我的院所"
                  >
                    {clinics.map((clinic) => (
                      <option key={clinic.id} value={clinic.id}>
                        {clinic.name}
                      </option>
                    ))}
                  </select>
                </div>
              </label>
              <label className="field-shell">
                <span>門診／科別／醫師</span>
                <div className="relative">
                  <HeartPulse className="pointer-events-none absolute left-3.5 top-1/2 z-10 size-4 -translate-y-1/2 text-primary" />
                  <select
                    className="native-select"
                    aria-label="選擇門診"
                    disabled
                  >
                    <option value={selectedClinic.id}>
                      {selectedClinic.department}｜{selectedClinic.doctor}
                    </option>
                  </select>
                </div>
              </label>
              <label className="field-shell" htmlFor="tracked-ticket">
                <span>模擬掛號號碼</span>
                <div className="relative">
                  <Input
                    id="tracked-ticket"
                    aria-label="輸入模擬掛號號碼"
                    inputMode="numeric"
                    value={trackedInput}
                    onChange={(event) =>
                      setTrackedInput(
                        event.target.value.replace(/\D/g, '').slice(0, 3),
                      )
                    }
                    onKeyDown={(event) =>
                      event.key === 'Enter' && searchTicket()
                    }
                    className="h-11 rounded-xl border-border bg-muted/45 pl-10 text-base font-semibold tabular-nums"
                  />
                  <Search className="absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                </div>
              </label>
              <Button
                onClick={searchTicket}
                className="h-11 rounded-xl sm:col-span-2"
              >
                查看我的候診預估 <ArrowUpRight data-icon="inline-end" />
              </Button>
              <p className="sm:col-span-2 flex items-start gap-2 text-xs leading-5 text-muted-foreground">
                <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-primary" />
                本 Prototype
                不實作登入；正式服務應在驗證本人後才顯示個人候診狀態。
              </p>
              <output
                aria-live="polite"
                className="sm:col-span-2 flex items-start gap-2 rounded-xl bg-primary/6 p-3 text-xs font-medium leading-5 text-primary"
              >
                <RefreshCw className="mt-0.5 size-3.5 shrink-0" /> {notice}
              </output>
            </CardContent>
          </Card>

          <QueuePredictionCard
            clinic={selectedClinic}
            trackedTicket={trackedTicket}
            prediction={prediction}
            isCalled={isCalled}
            countdown={countdown}
          />

          <div className="mt-4 grid grid-cols-2 gap-3">
            <div className="rounded-2xl border border-border bg-card p-4">
              <p className="text-[11px] font-semibold text-muted-foreground">
                若現在成功掛號
              </p>
              <p className="mt-1 text-xl font-black tracking-[-0.035em] text-foreground">
                {nowEstimate.low}–{nowEstimate.high} 分鐘
              </p>
              <p className="mt-1 text-[11px] text-muted-foreground">
                情境估算，不代表已取得掛號
              </p>
            </div>
            <button
              type="button"
              className="rounded-2xl border border-border bg-card p-4 text-left transition hover:border-primary/35"
              onClick={() => setViewMode('board')}
            >
              <p className="flex items-center gap-1.5 text-[11px] font-semibold text-muted-foreground">
                <BellRing className="size-3.5" /> 院內看板
              </p>
              <p className="mt-1 flex items-center gap-2 text-sm font-bold text-primary">
                開啟看板模式 <ArrowRight className="size-3.5" />
              </p>
            </button>
          </div>

          <PublicQueuePreview rows={rows} trackedTicket={trackedTicket} />
        </section>
      </div>
    </div>
  );
}

function SimulationClockStrip({
  simulationSecond,
  lastUpdatedSecond,
  countdown,
}: {
  simulationSecond: number;
  lastUpdatedSecond: number;
  countdown: number;
}) {
  return (
    <section className="clock-strip" aria-label="模擬時鐘與資料新鮮度">
      <div>
        <span className="live-dot" />
        <p>模擬現在時間</p>
        <strong>{formatSimulationTime(simulationSecond)}</strong>
      </div>
      <div>
        <RefreshCw className="size-3.5" />
        <p>模擬資料最後更新</p>
        <strong>{formatSimulationTime(lastUpdatedSecond)}</strong>
      </div>
      <div className="clock-strip-next">
        <Clock3 className="size-3.5" />
        <p>下次平滑更新</p>
        <strong>{countdown} 秒</strong>
      </div>
    </section>
  );
}

function ClinicCard({
  clinic,
  active,
  referenceTime,
  onSelect,
}: {
  clinic: Clinic;
  active: boolean;
  referenceTime: Date;
  onSelect: () => void;
}) {
  const estimate = nowRegistrationEstimate(clinic, referenceTime);
  const queueLength = effectiveQueue(clinic).length;
  const tone =
    estimate.high <= 30 ? 'mint' : estimate.high <= 55 ? 'amber' : 'coral';
  return (
    <button
      type="button"
      className="block w-full text-left"
      onClick={onSelect}
      aria-label={`選擇${clinic.name}候診情境`}
      aria-pressed={active}
    >
      <Card className={`clinic-card ${active ? 'clinic-card-active' : ''}`}>
        <CardHeader className="grid-cols-[1fr_auto] gap-4 pb-0 sm:grid-cols-[1fr_auto_auto]">
          <div className="min-w-0">
            <div className="mb-1 flex flex-wrap items-center gap-2">
              <CardTitle className="text-base font-bold sm:text-lg">
                {clinic.name}
              </CardTitle>
              {clinic.paused ? (
                <Badge variant="destructive">暫停</Badge>
              ) : active ? (
                <Badge>目前查看</Badge>
              ) : null}
            </div>
            <CardDescription className="space-y-1">
              <span className="block font-semibold text-foreground/70">
                {clinic.kind}｜{clinic.department}・{clinic.doctor}
              </span>
              <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="flex items-center gap-1">
                  <Navigation className="size-3" /> {clinic.district}・
                  {clinic.distanceKm.toFixed(1)} km
                </span>
              </span>
            </CardDescription>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {clinic.serviceTags.map((tag) => (
                <span key={tag} className="service-tag">
                  {tag}
                </span>
              ))}
            </div>
          </div>
          <div className="hidden min-w-24 border-l border-border pl-5 text-center sm:block">
            <p className="text-[11px] font-medium text-muted-foreground">
              目前叫號
            </p>
            <p className="mt-1 text-xl font-extrabold tabular-nums">
              {padTicket(clinic.currentNumber)}
            </p>
          </div>
          <CardAction className="relative col-auto row-auto self-center justify-self-end">
            <div className={`wait-badge wait-${tone}`}>
              <span>若現在掛號</span>
              <strong>
                {estimate.low}–{estimate.high}
              </strong>
              <small>分鐘</small>
            </div>
          </CardAction>
        </CardHeader>
        <CardContent className="mt-4 flex flex-col justify-between gap-2 border-t border-border/70 pt-3 text-xs text-muted-foreground sm:flex-row sm:items-center">
          <span className="flex items-center gap-1.5">
            <Users className="size-3.5" /> 有效候診 {queueLength} 人
          </span>
          <span className="flex items-center gap-1.5">
            <MapPin className="size-3.5" /> {clinic.address}
          </span>
        </CardContent>
      </Card>
    </button>
  );
}

function QueuePredictionCard({
  clinic,
  trackedTicket,
  prediction,
  isCalled,
  countdown,
}: {
  clinic: Clinic;
  trackedTicket: number;
  prediction: Prediction;
  isCalled: boolean;
  countdown: number;
}) {
  return (
    <Card className="queue-card gap-0 rounded-3xl border-0 bg-[#123a36] py-0 text-white ring-0 shadow-[0_24px_60px_rgba(19,62,57,0.2)]">
      <CardHeader className="border-b border-white/10 px-6 py-5 sm:px-7">
        <div>
          <CardDescription className="text-xs text-white/60">
            {clinic.name}
          </CardDescription>
          <CardTitle className="mt-1 text-lg font-bold text-white">
            {clinic.department}・{clinic.doctor}
          </CardTitle>
        </div>
        <CardAction>
          <Badge className="border-white/10 bg-white/10 text-white">
            <Activity className="size-3" />{' '}
            {clinic.paused ? '診間暫停' : '動態更新中'}
          </Badge>
        </CardAction>
      </CardHeader>
      <CardContent className="px-6 py-7 sm:px-7">
        <div className="grid grid-cols-[1fr_auto] items-center gap-5">
          <div>
            <p className="text-xs font-medium tracking-[0.08em] text-white/55">
              模擬掛號 {padTicket(trackedTicket)}
            </p>
            {isCalled ? (
              <>
                <p className="mt-2 text-3xl font-black">已叫號</p>
                <p className="mt-2 text-sm text-white/65">
                  此號碼已完成叫號，請查看最新隊列
                </p>
              </>
            ) : (
              <>
                <div className="mt-2 flex items-end gap-2">
                  <span className="text-5xl font-black tracking-[-0.05em] tabular-nums">
                    {prediction.low}–{prediction.high}
                  </span>
                  <span className="pb-1.5 text-sm font-semibold text-[#a9ded4]">
                    分鐘
                  </span>
                </div>
                <p className="mt-2 text-sm text-white/65">
                  預估 {prediction.clockLow}–{prediction.clockHigh} 叫號
                </p>
              </>
            )}
          </div>
          <div
            className="number-orbit"
            aria-label={`目前叫號 ${clinic.currentNumber}`}
          >
            <span>目前</span>
            <strong>{padTicket(clinic.currentNumber)}</strong>
          </div>
        </div>
        <div className="mt-7 rounded-2xl bg-white/7 px-4 py-3 text-sm text-white/75">
          前方有效候診{' '}
          <strong className="ml-1 text-white">
            {prediction.effectiveAhead} 人
          </strong>
        </div>
      </CardContent>
      <div className="grid grid-cols-3 border-t border-white/10 bg-black/8 px-3 py-4 text-center">
        <QueueFact
          icon={<Users />}
          label="前方候診"
          value={`${prediction.effectiveAhead} 人`}
        />
        <QueueFact
          icon={<Clock3 />}
          label="近期節奏"
          value={`${average(clinic.recentDurations).toFixed(1)} 分`}
          bordered
        />
        <QueueFact
          icon={<RefreshCw />}
          label="下次更新"
          value={`${countdown} 秒`}
        />
      </div>
    </Card>
  );
}

function PublicQueuePreview({
  rows,
  trackedTicket,
}: {
  rows: ReturnType<typeof queueRows>;
  trackedTicket: number;
}) {
  return (
    <section className="mt-6" aria-labelledby="public-queue-title">
      <div className="mb-3 flex items-end justify-between gap-3">
        <div>
          <p className="eyebrow">PUBLIC QUEUE</p>
          <h3 id="public-queue-title" className="section-title">
            公開候診概況
          </h3>
        </div>
        <Badge variant="outline" className="text-[10px]">
          不顯示個別狀態
        </Badge>
      </div>
      <div className="overflow-hidden rounded-2xl border border-border bg-card shadow-sm">
        {rows.slice(0, 6).map((row) => (
          <div
            key={row.ticket}
            className={`public-queue-row ${row.ticket === trackedTicket ? 'bg-primary/7' : ''}`}
          >
            <strong>{padTicket(row.ticket)}</strong>
            <span>
              約 {row.prediction.low}–{row.prediction.high} 分鐘
            </span>
            <small>
              預估 {row.prediction.clockLow}–{row.prediction.clockHigh}
            </small>
          </div>
        ))}
      </div>
    </section>
  );
}

function BoardView({
  clinic,
  rows,
  simulationSecond,
  lastUpdatedSecond,
  countdown,
  setViewMode,
}: {
  clinic: Clinic;
  rows: ReturnType<typeof queueRows>;
  simulationSecond: number;
  lastUpdatedSecond: number;
  countdown: number;
  setViewMode: (mode: ViewMode) => void;
}) {
  return (
    <div className="board-shell min-h-[calc(100vh-72px)] bg-[#071d1b] px-4 py-7 text-white sm:px-7 lg:p-10">
      <div className="mx-auto max-w-[1480px]">
        <div className="flex flex-col justify-between gap-4 border-b border-white/10 pb-6 lg:flex-row lg:items-end">
          <div>
            <Badge className="mb-3 bg-[#76d1c2] text-[#0e342f]">
              院內看板・模擬資料
            </Badge>
            <h1 className="text-2xl font-black sm:text-4xl">{clinic.name}</h1>
            <p className="mt-2 text-white/55">
              {clinic.kind}｜{clinic.department}・{clinic.doctor}｜
              {clinic.district}
            </p>
          </div>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <div className="grid grid-cols-2 gap-4 rounded-2xl border border-white/10 bg-white/5 px-4 py-3 text-xs">
              <div>
                <p className="text-white/45">模擬現在時間</p>
                <strong className="mt-1 block text-white">
                  {formatSimulationTime(simulationSecond)}
                </strong>
              </div>
              <div>
                <p className="text-white/45">模擬資料最後更新</p>
                <strong className="mt-1 block text-white">
                  {formatSimulationTime(lastUpdatedSecond)}
                </strong>
              </div>
            </div>
            <Button
              variant="outline"
              className="border-white/15 bg-white/8 text-white hover:bg-white/15"
              onClick={() => setViewMode('public')}
            >
              返回民眾查詢
            </Button>
          </div>
        </div>
        <div className="grid gap-7 py-8 xl:grid-cols-[0.72fr_1.28fr]">
          <div className="board-current rounded-[2rem] border border-white/10 bg-white/6 p-7 text-center sm:p-10">
            <p className="text-sm font-bold tracking-[0.18em] text-[#76d1c2]">
              目前叫號
            </p>
            <p className="mt-5 text-[clamp(6rem,17vw,12rem)] font-black leading-none tracking-[-0.08em] tabular-nums">
              {padTicket(clinic.currentNumber)}
            </p>
            <p className="mt-5 text-white/50">模擬資料・{countdown} 秒後同步</p>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {rows.slice(0, 6).map((row, index) => (
              <div
                key={row.ticket}
                className={`board-ticket rounded-3xl border p-5 ${index === 0 ? 'border-[#76d1c2]/50 bg-[#76d1c2]/12' : 'border-white/10 bg-white/5'}`}
              >
                <div className="flex items-start justify-between">
                  <div>
                    <p className="text-xs text-white/45">
                      接下來第 {index + 1} 位
                    </p>
                    <p className="mt-1 text-4xl font-black tabular-nums">
                      {padTicket(row.ticket)}
                    </p>
                  </div>
                  <span className="rounded-full bg-white/8 px-2 py-1 text-[10px] text-white/60">
                    預估區間
                  </span>
                </div>
                <div className="mt-6 flex items-end justify-between gap-3">
                  <div>
                    <p className="text-xs text-white/45">預估叫號</p>
                    <p className="mt-1 text-sm font-semibold">
                      {row.prediction.clockLow}–{row.prediction.clockHigh}
                    </p>
                  </div>
                  <p className="text-2xl font-black text-[#bcebdd]">
                    {row.prediction.low}–{row.prediction.high} 分
                  </p>
                </div>
              </div>
            ))}
          </div>
        </div>
        <div className="flex flex-col justify-between gap-3 rounded-2xl border border-white/10 bg-white/5 p-4 text-sm text-white/55 sm:flex-row sm:items-center">
          <p>
            競賽概念驗證版；看板時間、叫號時間與更新時間皆使用同一套模擬時鐘。
          </p>
          <Button
            variant="outline"
            className="border-white/15 bg-transparent text-white hover:bg-white/10"
            onClick={() => setViewMode('technical')}
          >
            前往技術展示
          </Button>
        </div>
      </div>
    </div>
  );
}

function TechnicalView({
  clinic,
  trackedTicket,
  prediction,
  technicalRows,
  eventLog,
  recalculation,
  simulationSecond,
  lastUpdatedSecond,
  handleSimulationEvent,
  resetSimulation,
  setViewMode,
}: {
  clinic: Clinic;
  trackedTicket: number;
  prediction: Prediction;
  technicalRows: TechnicalQueueRow[];
  eventLog: EventEntry[];
  recalculation: RecalculationSummary | null;
  simulationSecond: number;
  lastUpdatedSecond: number;
  handleSimulationEvent: (event: SimulationEvent) => void;
  resetSimulation: () => void;
  setViewMode: (mode: ViewMode) => void;
}) {
  const recentAverage = average(clinic.recentDurations);
  return (
    <div className="mx-auto min-h-[calc(100vh-72px)] max-w-[1380px] px-4 py-8 sm:px-6 lg:px-9 lg:py-12">
      <div className="flex flex-col justify-between gap-5 lg:flex-row lg:items-end">
        <div>
          <p className="eyebrow">TECHNICAL DEMO</p>
          <h1 className="mt-2 text-3xl font-black tracking-[-0.04em] sm:text-4xl">
            技術展示｜候診事件模擬
          </h1>
          <p className="mt-3 max-w-3xl text-sm leading-6 text-muted-foreground">
            完整狀態只在評審技術展示中呈現，用於說明隊列重建與逐號預測；民眾查詢模式不公開個別報到、過號或插號狀態。
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="clock-chip">
            <Clock3 className="size-3.5" />
            <span>模擬現在時間</span>
            <strong>{formatSimulationTime(simulationSecond)}</strong>
          </div>
          <Button variant="outline" onClick={() => setViewMode('public')}>
            返回民眾查詢
          </Button>
        </div>
      </div>

      <section className="mt-8" aria-labelledby="flow-title">
        <div className="mb-4">
          <p className="eyebrow">PREDICTION FLOW</p>
          <h2 id="flow-title" className="section-title">
            四步驟預測流程
          </h2>
        </div>
        <div className="flow-grid">
          <FlowStep
            index="①"
            icon={<Users />}
            title="建立有效候診隊列"
            detail="依報到、取消、過號與插號規則決定真正排隊順序"
          />
          <FlowStep
            index="②"
            icon={<Gauge />}
            title="預測下一次叫號所需時間"
            detail="結合診間基準、近期服務節奏與時間波動"
          />
          <FlowStep
            index="③"
            icon={<TimerReset />}
            title="依隊列順序逐號累加"
            detail="將每一段叫號間隔沿有效隊列向後累加"
          />
          <FlowStep
            index="④"
            icon={<Activity />}
            title="產生動態預測區間"
            detail="事件發生後重算等待區間與預估叫號時間"
          />
        </div>
        <p className="mt-4 rounded-2xl border border-primary/15 bg-primary/6 px-4 py-3 text-sm leading-6 text-foreground/75">
          後一順位的預估叫號時間不會早於前一順位，以維持候診順序的一致性。
        </p>
      </section>

      <div className="mt-8 grid gap-7 xl:grid-cols-[0.86fr_1.14fr]">
        <section>
          <SectionHeading
            eyebrow="EVENT LAB"
            title="評審技術展示模式"
            detail="操作後立即重建隊列與後續預測"
          />
          <Card className="rounded-3xl border-border shadow-sm">
            <CardHeader>
              <CardTitle className="text-base">候診事件模擬</CardTitle>
              <CardDescription className="leading-6">
                點擊以下模擬事件，可觀察有效候診隊列與後續所有號碼的預估叫號時間如何即時重新計算。
              </CardDescription>
            </CardHeader>
            <CardContent className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              <EventButton
                icon={<Play />}
                label="叫下一號"
                onClick={() => handleSimulationEvent('next')}
              />
              <EventButton
                icon={<UserCheck />}
                label="病患報到"
                onClick={() => handleSimulationEvent('arrival')}
              />
              <EventButton
                icon={<UserMinus />}
                label="取消一位"
                onClick={() => handleSimulationEvent('cancel')}
              />
              <EventButton
                icon={<UserRoundX />}
                label="標記過號"
                onClick={() => handleSimulationEvent('overdue')}
              />
              <EventButton
                icon={<Zap />}
                label="臨時插號"
                onClick={() => handleSimulationEvent('priority')}
              />
              <EventButton
                icon={clinic.paused ? <Play /> : <CirclePause />}
                label={clinic.paused ? '恢復看診' : '醫師暫停'}
                onClick={() => handleSimulationEvent('pause')}
                warning={clinic.paused}
              />
            </CardContent>
            <CardContent className="border-t border-border pt-4">
              <Button
                variant="outline"
                className="w-full rounded-xl"
                onClick={resetSimulation}
              >
                <RotateCcw data-icon="inline-start" /> 重設模擬
              </Button>
            </CardContent>
          </Card>
        </section>
        <RecalculationCard
          recalculation={recalculation}
          trackedTicket={trackedTicket}
        />
      </div>

      <div className="mt-8 grid gap-7 xl:grid-cols-[1.15fr_0.85fr]">
        <section>
          <SectionHeading
            eyebrow="QUEUE STATE"
            title="完整隊列狀態"
            detail="僅供評審理解有效隊列重建"
          />
          <div className="overflow-hidden rounded-3xl border border-border bg-card shadow-sm">
            <div className="technical-queue-head">
              <span>號碼</span>
              <span>完整狀態</span>
              <span>重算後預估</span>
            </div>
            <div className="divide-y divide-border/70">
              {technicalRows.map((row) => (
                <div
                  key={`${row.ticket}-${row.status}`}
                  className="technical-queue-row"
                >
                  <strong className="tabular-nums">
                    {padTicket(row.ticket)}
                  </strong>
                  <div>
                    <StatusBadge status={row.status} />
                    <span className="ml-2 text-[11px] text-muted-foreground">
                      {row.status === 'cancelled'
                        ? '不列入有效隊列'
                        : row.status === 'unreported'
                          ? '等待完成報到'
                          : '參與隊列重建'}
                    </span>
                  </div>
                  {row.prediction ? (
                    <div className="text-right">
                      <strong>
                        {row.prediction.low}–{row.prediction.high} 分
                      </strong>
                      <small>
                        {row.prediction.clockLow}–{row.prediction.clockHigh}
                      </small>
                    </div>
                  ) : (
                    <div className="text-right text-xs text-muted-foreground">
                      已取消・不預測
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </section>
        <section>
          <SectionHeading
            eyebrow="EVENT LOG"
            title="最近事件"
            detail={`模擬資料最後更新 ${formatSimulationTime(lastUpdatedSecond)}`}
          />
          <Card className="rounded-3xl border-border shadow-sm">
            <CardContent className="space-y-3" aria-live="polite">
              {eventLog.map((entry) => (
                <div
                  key={entry.id}
                  className="grid grid-cols-[64px_8px_1fr] items-start gap-2 text-xs"
                >
                  <span className="text-muted-foreground tabular-nums">
                    {formatSimulationTime(entry.atSecond)}
                  </span>
                  <span
                    className={`mt-1 size-2 rounded-full ${entry.kind === 'system' ? 'bg-border' : 'bg-primary'}`}
                  />
                  <span className="leading-5">{entry.message}</span>
                </div>
              ))}
            </CardContent>
          </Card>
        </section>
      </div>

      <div className="mt-8 grid gap-7 lg:grid-cols-[1fr_0.82fr]">
        <Card className="rounded-3xl border-border">
          <CardHeader>
            <CardTitle className="text-xl font-black">
              目前模擬估時參數
            </CardTitle>
            <CardDescription>
              {clinic.name}・{clinic.department}・{clinic.doctor}
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3 sm:grid-cols-2">
            <Parameter
              label="診間基準服務時間"
              value={`${clinic.baseServiceMinutes.toFixed(1)} 分鐘`}
              meter={Math.min(100, clinic.baseServiceMinutes * 10)}
            />
            <Parameter
              label="最近六位平均節奏"
              value={`${recentAverage.toFixed(1)} 分鐘`}
              meter={Math.min(100, recentAverage * 10)}
            />
            <Parameter
              label="服務時間波動"
              value={`± ${clinic.variability.toFixed(1)} 分鐘`}
              meter={clinic.variability * 22}
            />
            <Parameter
              label="未報到不確定性"
              value={`${prediction.unreportedAhead} 人在前方`}
              meter={prediction.unreportedAhead * 18}
            />
            <Parameter
              label="有效隊列長度"
              value={`${effectiveQueue(clinic).length} 人`}
              meter={effectiveQueue(clinic).length * 6}
            />
            <Parameter
              label="目前診次已進行"
              value={`${clinic.serviceElapsedMinutes.toFixed(1)} 分鐘`}
              meter={
                (clinic.serviceElapsedMinutes / clinic.baseServiceMinutes) * 100
              }
            />
          </CardContent>
        </Card>
        <div className="space-y-4">
          <div className="rounded-3xl border border-amber-300/50 bg-amber-50 p-5 text-amber-950">
            <p className="flex items-center gap-2 font-bold">
              <AlertTriangle className="size-4" /> 模型／演算法狀態
            </p>
            <p className="mt-2 text-sm leading-6 text-amber-900/75">
              目前 Prototype
              採模擬參數與規則驗證完整候診預測流程；後續預計使用模擬候診資料訓練
              LightGBM／CatBoost 等模型，並與歷史平均及移動平均等基準方法比較。
            </p>
            <p className="mt-2 text-xs font-semibold text-amber-900/70">
              尚未完成模型訓練，因此不顯示可靠度、MAE、涵蓋率或樣本數。
            </p>
          </div>
          <div className="rounded-3xl border border-border bg-card p-5">
            <p className="flex items-center gap-2 font-bold">
              <ShieldCheck className="size-4 text-primary" /> 公開與技術模式隔離
            </p>
            <p className="mt-2 text-sm leading-6 text-muted-foreground">
              民眾查詢只顯示號碼與預估區間；本頁才呈現報到、未報到、過號、插號及取消等完整狀態。
            </p>
          </div>
          <div className="rounded-3xl border border-border bg-card p-5">
            <p className="flex items-center gap-2 font-bold">
              <Database className="size-4 text-primary" /> 資料來源
            </p>
            <p className="mt-2 text-sm leading-6 text-muted-foreground">
              院所、病患、叫號、事件與估時參數皆由本 Prototype
              在本機模擬建立，沒有串接醫院 API 或真實患者資料。
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

function RecalculationCard({
  recalculation,
  trackedTicket,
}: {
  recalculation: RecalculationSummary | null;
  trackedTicket: number;
}) {
  if (!recalculation)
    return (
      <section>
        <SectionHeading
          eyebrow="RECALCULATION"
          title="最近一次重算結果"
          detail="等待 Event Lab 操作"
        />
        <Card className="grid min-h-[292px] place-items-center rounded-3xl border-dashed border-primary/25 bg-primary/4 text-center">
          <CardContent>
            <TimerReset className="mx-auto size-8 text-primary/45" />
            <p className="mt-3 font-bold">尚未觸發事件</p>
            <p className="mt-1 text-sm text-muted-foreground">
              點擊左側事件後，這裡會顯示隊列與預估的實際前後差異。
            </p>
          </CardContent>
        </Card>
      </section>
    );
  const absoluteChange = Math.abs(recalculation.changeMinutes).toFixed(1);
  const changeText =
    recalculation.changeMinutes < -0.05
      ? `約提前 ${absoluteChange} 分鐘`
      : recalculation.changeMinutes > 0.05
        ? `約延後 ${absoluteChange} 分鐘`
        : '預估區間大致不變';
  return (
    <section>
      <SectionHeading
        eyebrow="RECALCULATION"
        title="最近一次重算結果"
        detail={formatSimulationTime(recalculation.atSecond)}
      />
      <Card className="rounded-3xl border-primary/20 shadow-sm">
        <CardHeader className="border-b border-border/70">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <CheckCircle2 className="size-4 text-primary" />{' '}
              {recalculation.message}
            </CardTitle>
            <CardDescription className="mt-1 leading-5">
              {recalculation.reason}
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent>
          <div className="recalc-ahead">
            <span>前方有效候診</span>
            <strong>
              {recalculation.beforeAhead} 人 <ArrowRight className="size-3.5" />{' '}
              {recalculation.afterAhead} 人
            </strong>
          </div>
          <p className="mt-4 text-xs font-bold text-muted-foreground">
            我的模擬掛號 {padTicket(trackedTicket)}
          </p>
          <div className="mt-2 grid grid-cols-2 gap-3">
            <div className="rounded-2xl bg-muted/55 p-4">
              <span>原預估</span>
              <strong>
                {recalculation.before.low}–{recalculation.before.high} 分
              </strong>
              <small>
                {recalculation.before.clockLow}–{recalculation.before.clockHigh}
              </small>
            </div>
            <div className="rounded-2xl bg-primary/8 p-4">
              <span>新預估</span>
              <strong className="text-primary">
                {recalculation.after.low}–{recalculation.after.high} 分
              </strong>
              <small>
                {recalculation.after.clockLow}–{recalculation.after.clockHigh}
              </small>
            </div>
          </div>
          <div className="mt-3 rounded-2xl border border-primary/15 px-4 py-3 text-sm">
            <span className="text-muted-foreground">預估變化</span>
            <strong className="ml-2 text-primary">{changeText}</strong>
          </div>
        </CardContent>
      </Card>
    </section>
  );
}

function SimulationMap({
  clinics,
  selectedId,
  selectClinic,
}: {
  clinics: Clinic[];
  selectedId: string;
  selectClinic: (clinic: Clinic) => void;
}) {
  return (
    <div className="simulation-map relative min-h-[520px] overflow-hidden rounded-3xl border border-border bg-[#e8f1e9] shadow-sm">
      <div className="absolute left-5 top-5 z-10 rounded-2xl border border-white/70 bg-white/90 p-3 shadow-lg backdrop-blur">
        <p className="text-xs font-bold">宜蘭縣模擬院所分布</p>
        <p className="mt-0.5 text-[11px] text-muted-foreground">
          位置與距離皆為情境資料
        </p>
      </div>
      {clinics.map((clinic) => (
        <button
          key={clinic.id}
          type="button"
          className={`map-marker ${clinic.id === selectedId ? 'map-marker-active' : ''}`}
          style={{ left: `${clinic.mapX}%`, top: `${clinic.mapY}%` }}
          onClick={() => selectClinic(clinic)}
          aria-label={`查看${clinic.name}`}
        >
          <MapPin className="size-4" />
          <span>{clinic.name}</span>
        </button>
      ))}
      <div className="map-river" />
      <div className="map-road map-road-a" />
      <div className="map-road map-road-b" />
      <div className="map-road map-road-c" />
    </div>
  );
}

function Metric({
  label,
  value,
  suffix,
  accent,
  bordered,
}: {
  label: string;
  value: string;
  suffix?: string;
  accent?: boolean;
  bordered?: boolean;
}) {
  return (
    <div
      className={`px-3 py-3 text-center sm:px-5 ${bordered ? 'border-x border-border' : ''}`}
    >
      <p className="text-[10px] font-medium tracking-[0.05em] text-muted-foreground">
        {label}
      </p>
      <p
        className={`mt-0.5 text-lg font-extrabold ${accent ? 'text-primary' : ''}`}
      >
        {value}
        {suffix && (
          <span className="ml-0.5 text-[11px] font-medium text-muted-foreground">
            {suffix}
          </span>
        )}
      </p>
    </div>
  );
}

function QueueFact({
  icon,
  label,
  value,
  bordered,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  bordered?: boolean;
}) {
  return (
    <div className={bordered ? 'border-x border-white/10' : ''}>
      <div className="flex items-center justify-center gap-1 text-white/45">
        {icon}
        <span className="text-[10px]">{label}</span>
      </div>
      <p className="mt-1 text-xs font-semibold text-white/85">{value}</p>
    </div>
  );
}

function StatusBadge({ status }: { status: QueueStatus }) {
  const classes: Record<QueueStatus, string> = {
    reported: 'bg-primary/10 text-primary',
    unreported: 'bg-slate-100 text-slate-600',
    overdue: 'bg-amber-100 text-amber-800',
    priority: 'bg-rose-100 text-rose-700',
    cancelled: 'bg-zinc-100 text-zinc-500 line-through',
  };
  return (
    <span
      className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ${classes[status]}`}
    >
      {statusLabel(status)}
    </span>
  );
}

function SectionHeading({
  eyebrow,
  title,
  detail,
}: {
  eyebrow: string;
  title: string;
  detail: string;
}) {
  return (
    <div className="mb-4 flex flex-col justify-between gap-1 sm:flex-row sm:items-end">
      <div>
        <p className="eyebrow">{eyebrow}</p>
        <h2 className="section-title">{title}</h2>
      </div>
      <p className="text-xs text-muted-foreground">{detail}</p>
    </div>
  );
}

function EventButton({
  icon,
  label,
  onClick,
  warning,
}: {
  icon: ReactNode;
  label: string;
  onClick: () => void;
  warning?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`event-button ${warning ? 'event-button-warning' : ''}`}
    >
      <span>{icon}</span>
      <strong>{label}</strong>
    </button>
  );
}

function EmptyResult({ onReset }: { onReset: () => void }) {
  return (
    <div className="grid min-h-72 place-items-center rounded-3xl border border-dashed border-border bg-card/60 p-6 text-center">
      <div>
        <MapPin className="mx-auto size-7 text-muted-foreground" />
        <p className="mt-3 font-bold">這組條件沒有符合的模擬院所</p>
        <p className="mt-1 text-sm text-muted-foreground">
          換一個鄉鎮或科別即可繼續。
        </p>
        <Button variant="outline" className="mt-4" onClick={onReset}>
          清除篩選
        </Button>
      </div>
    </div>
  );
}

function FlowStep({
  index,
  icon,
  title,
  detail,
}: {
  index: string;
  icon: ReactNode;
  title: string;
  detail: string;
}) {
  return (
    <div className="flow-step">
      <div className="flex items-center justify-between">
        <span className="grid size-10 place-items-center rounded-2xl bg-primary/10 text-primary">
          {icon}
        </span>
        <span className="text-2xl font-black text-primary/25">{index}</span>
      </div>
      <h3 className="mt-5 font-black">{title}</h3>
      <p className="mt-2 text-sm leading-6 text-muted-foreground">{detail}</p>
    </div>
  );
}

function Parameter({
  label,
  value,
  meter,
}: {
  label: string;
  value: string;
  meter: number;
}) {
  return (
    <div className="rounded-2xl border border-border bg-muted/25 p-4">
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs text-muted-foreground">{label}</span>
        <strong>{value}</strong>
      </div>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-muted">
        <div
          className="h-full rounded-full bg-foreground/25"
          style={{ width: `${Math.min(100, Math.max(5, meter))}%` }}
        />
      </div>
    </div>
  );
}
