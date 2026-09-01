'use client';

import {
  Activity,
  AlertTriangle,
  ArrowRight,
  ArrowUpRight,
  BellRing,
  Bot,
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
  Phone,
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
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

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
  type Clinic,
  type QueueStatus,
  type SimulationEvent,
} from '@/lib/simulation';

type ViewMode = 'public' | 'board' | 'engine';
type EventEntry = {
  id: number;
  time: string;
  message: string;
  kind: 'system' | SimulationEvent;
};

const stableInitialTime = new Date('2026-09-01T10:30:00+08:00');
const departments: Clinic['department'][] = ['家醫科', '骨科', '耳鼻喉科', '小兒科'];
const districts = ['全部鄉鎮', '宜蘭市', '羅東鎮', '冬山鄉', '礁溪鄉', '五結鄉', '蘇澳鎮', '員山鄉', '壯圍鄉'];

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
  const [referenceTime, setReferenceTime] = useState(stableInitialTime);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [countdown, setCountdown] = useState(5);
  const [notice, setNotice] = useState('已載入宜蘭縣模擬候診資料');
  const [eventLog, setEventLog] = useState<EventEntry[]>([
    {
      id: 1,
      time: '10:30:00',
      message: '模擬資料已建立，等待第一筆事件',
      kind: 'system',
    },
  ]);
  const selectedIdRef = useRef(selectedId);
  const pulseCountRef = useRef(0);
  const eventIdRef = useRef(2);

  const selectedClinic = clinics.find((clinic) => clinic.id === selectedId) ?? clinics[0];
  const prediction = estimateForTicket(selectedClinic, trackedTicket, referenceTime);
  const rows = queueRows(selectedClinic, referenceTime);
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

  const pushEvent = useCallback((message: string, kind: EventEntry['kind'] = 'system') => {
    const now = new Date();
    setEventLog((entries) => [
      {
        id: eventIdRef.current++,
        time: now.toLocaleTimeString('zh-TW', { hour12: false }),
        message,
        kind,
      },
      ...entries,
    ].slice(0, 7));
    setNotice(message);
  }, []);

  useEffect(() => {
    selectedIdRef.current = selectedId;
  }, [selectedId]);

  useEffect(() => {
    const now = new Date();
    setReferenceTime(now);
    setLastUpdated(now);

    const secondTimer = window.setInterval(() => {
      setCountdown((value) => (value <= 1 ? 5 : value - 1));
    }, 1_000);

    const updateTimer = window.setInterval(() => {
      pulseCountRef.current += 1;
      const shouldAutoCall = pulseCountRef.current % 4 === 0;
      setClinics((currentClinics) =>
        currentClinics.map((clinic) => {
          if (clinic.id === selectedIdRef.current && shouldAutoCall && !clinic.paused) {
            return simulateEvent(clinic, 'next').clinic;
          }
          return pulseClinic(clinic).clinic;
        }),
      );
      const updateTime = new Date();
      setReferenceTime(updateTime);
      setLastUpdated(updateTime);
      setCountdown(5);
      if (shouldAutoCall) {
        pushEvent('接收自動叫號事件，已重建有效隊列', 'next');
      } else {
        setNotice('近期叫號節奏已更新，預估區間重新計算');
      }
    }, 5_000);

    return () => {
      window.clearInterval(secondTimer);
      window.clearInterval(updateTimer);
    };
  }, [pushEvent]);

  function selectClinic(clinic: Clinic) {
    const suggestedTicket = Math.max(
      clinic.currentNumber + 1,
      effectiveQueue(clinic)[Math.min(5, Math.max(0, effectiveQueue(clinic).length - 1))]?.ticket ??
        clinic.currentNumber + 4,
    );
    setSelectedId(clinic.id);
    setTrackedTicket(suggestedTicket);
    setTrackedInput(padTicket(suggestedTicket));
    pushEvent(`已切換至${clinic.name}`, 'system');
  }

  function searchTicket() {
    const parsed = Number.parseInt(trackedInput, 10);
    if (!Number.isFinite(parsed) || parsed <= 0 || parsed > 999) {
      setNotice('請輸入 001–999 的模擬掛號號碼');
      return;
    }
    setTrackedTicket(parsed);
    const exists = selectedClinic.patients.some((patient) => patient.ticket === parsed);
    pushEvent(
      exists
        ? `已定位 ${padTicket(parsed)} 號並更新候診預估`
        : `查無既有號碼；暫以「現在加入隊列」情境估算 ${padTicket(parsed)} 號`,
      'system',
    );
  }

  function handleSimulationEvent(event: SimulationEvent) {
    const result = simulateEvent(selectedClinic, event);
    setClinics((current) =>
      current.map((clinic) => (clinic.id === selectedClinic.id ? result.clinic : clinic)),
    );
    const now = new Date();
    setReferenceTime(now);
    setLastUpdated(now);
    setCountdown(5);
    pushEvent(result.message, event);
  }

  function resetSimulation() {
    const reset = createInitialClinics();
    setClinics(reset);
    setSelectedId('green-field');
    setTrackedInput('042');
    setTrackedTicket(42);
    setReferenceTime(new Date());
    setLastUpdated(new Date());
    pushEvent('模擬已重設為初始情境', 'system');
  }

  return (
    <main className="min-h-screen bg-background text-foreground">
      <div className="simulation-banner">此網站為模擬用</div>
      <header className="sticky top-0 z-40 border-b border-border/80 bg-background/92 backdrop-blur-xl">
        <div className="mx-auto flex min-h-18 max-w-[1480px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6 lg:px-9">
          <div className="flex items-center gap-3">
            <span className="brand-mark" aria-hidden="true">
              <Cross className="size-4" strokeWidth={3} />
            </span>
            <div>
              <div className="flex items-center gap-2">
                <p className="text-[17px] font-bold tracking-[-0.02em]">候安心</p>
                <Badge className="border-primary/15 bg-primary/8 text-[10px] text-primary shadow-none">
                  PROTOTYPE
                </Badge>
              </div>
              <p className="text-[11px] tracking-[0.06em] text-muted-foreground">宜蘭智慧候診模擬</p>
            </div>
          </div>

          <div className="order-3 w-full justify-center md:order-2 md:flex md:w-auto">
            <nav className="mx-auto flex h-10 w-full items-center rounded-lg bg-muted/70 p-1 md:w-auto" aria-label="主要畫面">
              {([
                ['public', '民眾查詢'],
                ['board', '院內看板'],
                ['engine', '預測引擎'],
              ] as const).map(([value, label]) => (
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
            <div className="hidden items-center gap-2 text-xs text-muted-foreground xl:flex">
              <span className="live-dot" />
              <span>下次更新 {countdown}s</span>
            </div>
            <Button
              variant="outline"
              className="h-10 rounded-full px-3 sm:px-4"
              aria-expanded={showInfo}
              onClick={() => setShowInfo((value) => !value)}
            >
              <ShieldCheck data-icon="inline-start" />
              <span className="hidden sm:inline">資料說明</span>
            </Button>
          </div>
        </div>
      </header>

      {showInfo && (
        <section className="border-b border-primary/15 bg-primary/7" aria-label="模擬資料說明">
          <div className="mx-auto grid max-w-[1480px] gap-3 px-5 py-4 text-sm lg:grid-cols-[auto_1fr_auto] lg:items-center lg:px-9">
            <span className="grid size-9 place-items-center rounded-xl bg-primary text-primary-foreground">
              <Info className="size-4" />
            </span>
            <div>
              <p className="font-bold">本網站所有院所、地址、醫師、掛號病患與預測參數均為模擬生成</p>
              <p className="mt-0.5 leading-6 text-muted-foreground">
                僅展示候診隊列與動態估時機制；沒有串接真實醫院、不提供掛號、診斷、治療建議，也不是醫療決策工具。
              </p>
            </div>
            <Badge variant="outline" className="w-fit border-primary/20 text-primary">宜蘭縣模擬場域</Badge>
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
            referenceTime={referenceTime}
            lastUpdated={lastUpdated}
            countdown={countdown}
            notice={notice}
            eventLog={eventLog}
            setDepartment={setDepartment}
            setDistrict={setDistrict}
            setTrackedInput={setTrackedInput}
            setMapMode={setMapMode}
            selectClinic={selectClinic}
            searchTicket={searchTicket}
            handleSimulationEvent={handleSimulationEvent}
            resetSimulation={resetSimulation}
            setViewMode={setViewMode}
          />
      )}

      {viewMode === 'board' && (
          <BoardView
            clinic={selectedClinic}
            rows={rows}
            countdown={countdown}
            lastUpdated={lastUpdated}
            handleSimulationEvent={handleSimulationEvent}
            setViewMode={setViewMode}
          />
      )}

      {viewMode === 'engine' && (
          <EngineView clinic={selectedClinic} prediction={prediction} setViewMode={setViewMode} />
      )}

      <footer className="border-t border-border bg-card/80">
        <div className="mx-auto flex max-w-[1480px] flex-col justify-between gap-4 px-5 py-7 text-xs text-muted-foreground sm:flex-row sm:items-center lg:px-9">
          <div>
            <p className="font-semibold text-foreground">候安心・競賽原型</p>
            <p className="mt-1">所有展示資料均為模擬生成，不代表任何真實宜蘭醫療院所。</p>
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-2">
            <a className="source-link" href="https://cht5g.com.tw/index-smart.html" target="_blank" rel="noreferrer">競賽官方資料</a>
            <a className="source-link" href="https://lightgbm.readthedocs.io/en/latest/Parameters.html" target="_blank" rel="noreferrer">LightGBM 官方文件</a>
            <a className="source-link" href="https://hl7.org/fhir/" target="_blank" rel="noreferrer">HL7 FHIR</a>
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
  prediction: ReturnType<typeof estimateForTicket>;
  rows: ReturnType<typeof queueRows>;
  nowEstimate: ReturnType<typeof nowRegistrationEstimate>;
  isCalled: boolean;
  mapMode: boolean;
  referenceTime: Date;
  lastUpdated: Date | null;
  countdown: number;
  notice: string;
  eventLog: EventEntry[];
  setDepartment: (value: Clinic['department']) => void;
  setDistrict: (value: string) => void;
  setTrackedInput: (value: string) => void;
  setMapMode: (value: boolean) => void;
  selectClinic: (clinic: Clinic) => void;
  searchTicket: () => void;
  handleSimulationEvent: (event: SimulationEvent) => void;
  resetSimulation: () => void;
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
    referenceTime,
    lastUpdated,
    countdown,
    notice,
    eventLog,
    setDepartment,
    setDistrict,
    setTrackedInput,
    setMapMode,
    selectClinic,
    searchTicket,
    handleSimulationEvent,
    resetSimulation,
    setViewMode,
  } = props;

  return (
    <div className="mx-auto max-w-[1480px] px-4 py-7 sm:px-6 lg:px-9 lg:py-9">
      <section className="mb-6 flex flex-col justify-between gap-5 xl:flex-row xl:items-end">
        <div>
          <div className="mb-2 flex items-center gap-2 text-xs font-semibold tracking-[0.08em] text-primary">
            <Sparkles className="size-3.5" /> 宜蘭縣・智慧候診模擬場域
          </div>
          <h1 className="max-w-3xl text-3xl font-extrabold tracking-[-0.045em] sm:text-4xl">
            不是只看叫到幾號，
            <span className="text-primary">而是知道還要等多久。</span>
          </h1>
          <p className="mt-3 max-w-2xl text-sm leading-6 text-muted-foreground">
            比較宜蘭各院所的模擬候診狀況，或輸入掛號號碼查看動態叫號區間。
          </p>
        </div>
        <div className="grid min-w-fit grid-cols-3 overflow-hidden rounded-2xl border border-border bg-card shadow-sm">
          <Metric label="模擬院所" value={String(clinics.length)} suffix="家" />
          <Metric label="模擬候診者" value={String(clinics.reduce((sum, clinic) => sum + clinic.patients.length, 0))} suffix="人" bordered />
          <Metric label="資料狀態" value="即時" accent />
        </div>
      </section>

      <section className="mb-7 rounded-3xl border border-border bg-card p-4 shadow-sm lg:p-5">
        <div className="grid gap-3 lg:grid-cols-[1fr_1fr_1.35fr_auto]">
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
                {districts.map((item) => <option key={item} value={item}>{item}</option>)}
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
                onChange={(event) => setDepartment(event.target.value as Clinic['department'])}
                aria-label="選擇科別"
              >
                {departments.map((item) => <option key={item} value={item}>{item}</option>)}
              </select>
            </div>
          </label>
          <label className="field-shell">
            <span>我的模擬掛號號碼</span>
            <div className="relative">
              <Input
                aria-label="輸入模擬掛號號碼"
                inputMode="numeric"
                value={trackedInput}
                onChange={(event) => setTrackedInput(event.target.value.replace(/\D/g, '').slice(0, 3))}
                onKeyDown={(event) => event.key === 'Enter' && searchTicket()}
                className="h-11 rounded-xl border-border bg-muted/45 pl-10 text-base font-semibold tabular-nums"
              />
              <Search className="absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            </div>
          </label>
          <Button onClick={searchTicket} className="mt-auto h-11 rounded-xl px-5 shadow-[0_8px_20px_color-mix(in_oklch,var(--primary),transparent_78%)]">
            查看候診預估 <ArrowUpRight data-icon="inline-end" />
          </Button>
        </div>
        <div className="mt-3 flex flex-col justify-between gap-2 text-xs text-muted-foreground sm:flex-row sm:items-center">
          <p className="flex items-center gap-2">
            <ShieldCheck className="size-3.5 text-primary" /> 不蒐集姓名、電話、身分證或病歷。
          </p>
          <output aria-live="polite" className="flex items-center gap-1.5 font-medium text-primary">
            <RefreshCw className="size-3.5" /> {notice}
          </output>
        </div>
      </section>

      <div className="grid gap-7 xl:grid-cols-[minmax(0,1.16fr)_minmax(400px,0.84fr)]">
        <section aria-labelledby="nearby-title">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <p className="eyebrow">YILAN CARE</p>
              <h2 id="nearby-title" className="section-title">院所候診概況</h2>
            </div>
            <Button variant="ghost" className="rounded-full text-muted-foreground" onClick={() => setMapMode(!mapMode)}>
              {mapMode ? <ListFilter data-icon="inline-start" /> : <Map data-icon="inline-start" />}
              {mapMode ? '列表模式' : '模擬地圖'}
            </Button>
          </div>

          {mapMode ? (
            <SimulationMap clinics={clinics} selectedId={selectedClinic.id} selectClinic={selectClinic} />
          ) : visibleClinics.length ? (
            <div className="space-y-3">
              {visibleClinics.map((clinic) => (
                <ClinicCard
                  key={clinic.id}
                  clinic={clinic}
                  active={clinic.id === selectedClinic.id}
                  referenceTime={referenceTime}
                  onSelect={() => selectClinic(clinic)}
                />
              ))}
            </div>
          ) : (
            <EmptyResult onReset={() => { setDistrict('全部鄉鎮'); setDepartment('家醫科'); }} />
          )}
        </section>

        <section aria-labelledby="my-queue-title">
          <div className="mb-4 flex items-end justify-between">
            <div>
              <p className="eyebrow">MY QUEUE</p>
              <h2 id="my-queue-title" className="section-title">我的候診預估</h2>
            </div>
            <span className="text-[11px] text-muted-foreground">
              {lastUpdated ? `${lastUpdated.toLocaleTimeString('zh-TW', { hour12: false })} 更新` : '準備更新'}
            </span>
          </div>
          <QueuePredictionCard
            clinic={selectedClinic}
            trackedTicket={trackedTicket}
            prediction={prediction}
            isCalled={isCalled}
            countdown={countdown}
          />
          <div className="mt-4 grid grid-cols-2 gap-3">
            <div className="rounded-2xl border border-border bg-card p-4">
              <p className="text-[11px] font-semibold text-muted-foreground">若現在成功掛號</p>
              <p className="mt-1 text-xl font-black tracking-[-0.035em] text-foreground">{nowEstimate.low}–{nowEstimate.high} 分鐘</p>
              <p className="mt-1 text-[11px] text-muted-foreground">不代表已取得掛號號碼</p>
            </div>
            <button type="button" className="rounded-2xl border border-border bg-card p-4 text-left transition hover:border-primary/35" onClick={() => setViewMode('board')}>
              <p className="flex items-center gap-1.5 text-[11px] font-semibold text-muted-foreground"><BellRing className="size-3.5" /> 院內看板</p>
              <p className="mt-1 flex items-center gap-2 text-sm font-bold text-primary">開啟看板模式 <ArrowRight className="size-3.5" /></p>
            </button>
          </div>
        </section>
      </div>

      <div className="mt-9 grid gap-7 xl:grid-cols-[minmax(0,1fr)_minmax(430px,0.72fr)]">
        <section>
          <SectionHeading eyebrow="LIVE QUEUE" title="有效候診隊列" detail="取消、過號與插號後會立即重排" />
          <div className="overflow-hidden rounded-3xl border border-border bg-card shadow-sm">
            <div className="queue-table-head grid grid-cols-[62px_1fr_90px_90px] gap-3 px-4 py-3 text-[11px] font-bold text-muted-foreground sm:grid-cols-[76px_1fr_110px_120px] sm:px-5">
              <span>號碼</span><span>隊列狀態</span><span>還要等</span><span>預估叫號</span>
            </div>
            <div className="divide-y divide-border/70">
              {rows.map((row, index) => (
                <div key={`${row.ticket}-${row.status}`} className={`grid grid-cols-[62px_1fr_90px_90px] items-center gap-3 px-4 py-3.5 text-sm sm:grid-cols-[76px_1fr_110px_120px] sm:px-5 ${row.ticket === trackedTicket ? 'bg-primary/7' : ''}`}>
                  <span className="font-black tabular-nums">{padTicket(row.ticket)}</span>
                  <div>
                    <StatusBadge status={row.status} />
                    <span className="ml-2 hidden text-xs text-muted-foreground sm:inline">第 {index + 1} 順位</span>
                  </div>
                  <span className="font-bold tabular-nums">{row.prediction.low}–{row.prediction.high} 分</span>
                  <span className="text-xs font-medium text-muted-foreground tabular-nums">{row.prediction.clockLow}–{row.prediction.clockHigh}</span>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section>
          <SectionHeading eyebrow="EVENT LAB" title="即時事件模擬台" detail="點一下即可看到全站預估重算" />
          <Card className="rounded-3xl border-border shadow-sm">
            <CardContent className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              <EventButton icon={<Play />} label="叫下一號" onClick={() => handleSimulationEvent('next')} />
              <EventButton icon={<UserCheck />} label="病患報到" onClick={() => handleSimulationEvent('arrival')} />
              <EventButton icon={<UserMinus />} label="取消一位" onClick={() => handleSimulationEvent('cancel')} />
              <EventButton icon={<UserRoundX />} label="模擬過號" onClick={() => handleSimulationEvent('overdue')} />
              <EventButton icon={<Zap />} label="臨時插號" onClick={() => handleSimulationEvent('priority')} />
              <EventButton icon={selectedClinic.paused ? <Play /> : <CirclePause />} label={selectedClinic.paused ? '恢復看診' : '醫師暫停'} onClick={() => handleSimulationEvent('pause')} warning={selectedClinic.paused} />
            </CardContent>
            <CardContent className="border-t border-border pt-4">
              <div className="mb-3 flex items-center justify-between">
                <p className="text-xs font-bold">最近事件</p>
                <Button variant="ghost" size="sm" onClick={resetSimulation}><RotateCcw data-icon="inline-start" /> 重設</Button>
              </div>
              <div className="space-y-2.5" aria-live="polite">
                {eventLog.slice(0, 4).map((entry) => (
                  <div key={entry.id} className="grid grid-cols-[58px_8px_1fr] items-start gap-2 text-xs">
                    <span className="text-muted-foreground tabular-nums">{entry.time.slice(0, 5)}</span>
                    <span className={`mt-1 size-2 rounded-full ${entry.kind === 'system' ? 'bg-border' : 'bg-primary'}`} />
                    <span className="leading-5">{entry.message}</span>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </section>
      </div>

      <section className="mt-9 rounded-3xl border border-dashed border-primary/25 bg-primary/5 p-5 sm:p-6">
        <div className="grid gap-5 lg:grid-cols-[auto_1fr_auto] lg:items-center">
          <span className="grid size-11 place-items-center rounded-2xl bg-primary text-primary-foreground"><Database className="size-5" /></span>
          <div>
            <h2 className="font-bold">這是可控制的模擬，不是真實醫療資料</h2>
            <p className="mt-1 max-w-4xl text-sm leading-6 text-muted-foreground">
              網站依「有效隊列 → 服務間隔估計 → 逐號累加 → 動態區間」計算，保證後一順位不會比前一順位更早；目前數值用規則與隨機參數展示，尚未宣稱為完成訓練的 LightGBM 成果。
            </p>
          </div>
          <Button variant="outline" className="rounded-xl" onClick={() => setViewMode('engine')}>查看計算方式 <ArrowUpRight data-icon="inline-end" /></Button>
        </div>
      </section>
    </div>
  );
}

function ClinicCard({ clinic, active, referenceTime, onSelect }: { clinic: Clinic; active: boolean; referenceTime: Date; onSelect: () => void }) {
  const estimate = nowRegistrationEstimate(clinic, referenceTime);
  const queueLength = effectiveQueue(clinic).length;
  const tone = estimate.high <= 30 ? 'mint' : estimate.high <= 55 ? 'amber' : 'coral';
  return (
    <button type="button" className="block w-full text-left" onClick={onSelect} aria-pressed={active}>
      <Card className={`clinic-card ${active ? 'clinic-card-active' : ''}`}>
        <CardHeader className="grid-cols-[1fr_auto] gap-4 pb-0 sm:grid-cols-[1fr_auto_auto]">
          <div>
            <div className="mb-1 flex flex-wrap items-center gap-2">
              <CardTitle className="text-base font-bold sm:text-lg">{clinic.name}</CardTitle>
              {clinic.paused ? <Badge variant="destructive">暫停</Badge> : active ? <Badge>目前查看</Badge> : null}
            </div>
            <CardDescription className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span>{clinic.department}・{clinic.doctor}</span>
              <span className="flex items-center gap-1"><Navigation className="size-3" /> {clinic.district}・{clinic.distanceKm.toFixed(1)} km</span>
            </CardDescription>
          </div>
          <div className="hidden min-w-24 border-l border-border pl-5 text-center sm:block">
            <p className="text-[11px] font-medium text-muted-foreground">目前叫號</p>
            <p className="mt-1 text-xl font-extrabold tabular-nums">{padTicket(clinic.currentNumber)}</p>
          </div>
          <CardAction className="relative col-auto row-auto self-center justify-self-end">
            <div className={`wait-badge wait-${tone}`}><span>若現在掛號</span><strong>{estimate.low}–{estimate.high}</strong><small>分鐘</small></div>
          </CardAction>
        </CardHeader>
        <CardContent className="mt-4 flex items-center justify-between border-t border-border/70 pt-3 text-xs text-muted-foreground">
          <span className="flex items-center gap-1.5"><Users className="size-3.5" /> 有效候診 {queueLength} 人</span>
          <span className="flex items-center gap-1.5"><MapPin className="size-3.5" /> {clinic.address}</span>
        </CardContent>
      </Card>
    </button>
  );
}

function QueuePredictionCard({ clinic, trackedTicket, prediction, isCalled, countdown }: { clinic: Clinic; trackedTicket: number; prediction: ReturnType<typeof estimateForTicket>; isCalled: boolean; countdown: number }) {
  return (
    <Card className="queue-card gap-0 rounded-3xl border-0 bg-[#123a36] py-0 text-white ring-0 shadow-[0_24px_60px_rgba(19,62,57,0.2)]">
      <CardHeader className="border-b border-white/10 px-6 py-5 sm:px-7">
        <div>
          <CardDescription className="text-xs text-white/60">{clinic.name}</CardDescription>
          <CardTitle className="mt-1 text-lg font-bold text-white">{clinic.department}・{clinic.doctor}</CardTitle>
        </div>
        <CardAction><Badge className="border-white/10 bg-white/10 text-white"><Activity className="size-3" /> {clinic.paused ? '診間暫停' : '動態更新中'}</Badge></CardAction>
      </CardHeader>
      <CardContent className="px-6 py-7 sm:px-7">
        <div className="grid grid-cols-[1fr_auto] items-center gap-5">
          <div>
            <p className="text-xs font-medium tracking-[0.08em] text-white/55">掛號 {padTicket(trackedTicket)}</p>
            {isCalled ? (
              <><p className="mt-2 text-3xl font-black">已叫號</p><p className="mt-2 text-sm text-white/65">請依現場指示辦理；此為模擬訊息</p></>
            ) : (
              <><div className="mt-2 flex items-end gap-2"><span className="text-5xl font-black tracking-[-0.05em] tabular-nums">{prediction.low}–{prediction.high}</span><span className="pb-1.5 text-sm font-semibold text-[#a9ded4]">分鐘</span></div><p className="mt-2 text-sm text-white/65">預估 {prediction.clockLow}–{prediction.clockHigh} 叫號</p></>
            )}
          </div>
          <div className="number-orbit" aria-label={`目前叫號 ${clinic.currentNumber}`}><span>目前</span><strong>{padTicket(clinic.currentNumber)}</strong></div>
        </div>
        <div className="mt-7">
          <div className="mb-2 flex justify-between text-[11px] text-white/55"><span>前方有效候診 {prediction.effectiveAhead} 人</span><span>可靠度 {prediction.reliability}%</span></div>
          <div className="h-2 overflow-hidden rounded-full bg-white/10"><div className="h-full rounded-full bg-gradient-to-r from-[#76d1c2] to-[#c9f1de] transition-all duration-700" style={{ width: `${prediction.reliability}%` }} /></div>
        </div>
      </CardContent>
      <div className="grid grid-cols-3 border-t border-white/10 bg-black/8 px-3 py-4 text-center">
        <QueueFact icon={<Users />} label="有效隊列" value={`${effectiveQueue(clinic).length} 人`} />
        <QueueFact icon={<Clock3 />} label="近期節奏" value={`${average(clinic.recentDurations).toFixed(1)} 分`} bordered />
        <QueueFact icon={<RefreshCw />} label="下次更新" value={`${countdown} 秒`} />
      </div>
    </Card>
  );
}

function BoardView({ clinic, rows, countdown, lastUpdated, handleSimulationEvent, setViewMode }: { clinic: Clinic; rows: ReturnType<typeof queueRows>; countdown: number; lastUpdated: Date | null; handleSimulationEvent: (event: SimulationEvent) => void; setViewMode: (mode: ViewMode) => void }) {
  return (
    <div className="board-shell min-h-[calc(100vh-72px)] bg-[#071d1b] px-4 py-7 text-white sm:px-7 lg:p-10">
      <div className="mx-auto max-w-[1480px]">
        <div className="flex flex-col justify-between gap-4 border-b border-white/10 pb-6 sm:flex-row sm:items-center">
          <div><Badge className="mb-3 bg-[#76d1c2] text-[#0e342f]">院內看板・模擬</Badge><h1 className="text-2xl font-black sm:text-4xl">{clinic.name}</h1><p className="mt-2 text-white/55">{clinic.department}・{clinic.doctor}｜{clinic.district}</p></div>
          <div className="flex items-center gap-3"><div className="text-right text-xs text-white/45"><p>{lastUpdated?.toLocaleTimeString('zh-TW', { hour12: false }) ?? '準備中'} 更新</p><p className="mt-1">{countdown} 秒後同步</p></div><Button variant="outline" className="border-white/15 bg-white/8 text-white hover:bg-white/15" onClick={() => setViewMode('public')}>返回民眾查詢</Button></div>
        </div>
        <div className="grid gap-7 py-8 xl:grid-cols-[0.72fr_1.28fr]">
          <div className="board-current rounded-[2rem] border border-white/10 bg-white/6 p-7 text-center sm:p-10">
            <p className="text-sm font-bold tracking-[0.18em] text-[#76d1c2]">目前叫號</p><p className="mt-5 text-[clamp(6rem,17vw,12rem)] font-black leading-none tracking-[-0.08em] tabular-nums">{padTicket(clinic.currentNumber)}</p><p className="mt-5 text-white/50">請留意叫號，實際順序以現場為準</p>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {rows.slice(0, 6).map((row, index) => <div key={row.ticket} className={`board-ticket rounded-3xl border p-5 ${index === 0 ? 'border-[#76d1c2]/50 bg-[#76d1c2]/12' : 'border-white/10 bg-white/5'}`}><div className="flex items-start justify-between"><div><p className="text-xs text-white/45">接下來第 {index + 1} 位</p><p className="mt-1 text-4xl font-black tabular-nums">{padTicket(row.ticket)}</p></div><StatusBadge status={row.status} dark /></div><div className="mt-6 flex items-end justify-between"><p className="text-white/45">預估等待</p><p className="text-2xl font-black text-[#bcebdd]">{row.prediction.low}–{row.prediction.high} 分</p></div></div>)}
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/10 bg-white/5 p-4"><p className="text-sm text-white/55">展示模式可直接觸發事件，觀察看板是否同步更新。</p><div className="flex flex-wrap gap-2"><Button onClick={() => handleSimulationEvent('next')} className="bg-[#76d1c2] text-[#0d332e] hover:bg-[#98dfd2]"><Play data-icon="inline-start" /> 叫下一號</Button><Button variant="outline" className="border-white/15 bg-transparent text-white hover:bg-white/10" onClick={() => handleSimulationEvent('priority')}><Zap data-icon="inline-start" /> 臨時插號</Button><Button variant="outline" className="border-white/15 bg-transparent text-white hover:bg-white/10" onClick={() => handleSimulationEvent('pause')}>{clinic.paused ? <Play data-icon="inline-start" /> : <CirclePause data-icon="inline-start" />} {clinic.paused ? '恢復' : '暫停'}</Button></div></div>
      </div>
    </div>
  );
}

function EngineView({ clinic, prediction, setViewMode }: { clinic: Clinic; prediction: ReturnType<typeof estimateForTicket>; setViewMode: (mode: ViewMode) => void }) {
  const recentAverage = average(clinic.recentDurations);
  return (
    <div className="mx-auto min-h-[calc(100vh-72px)] max-w-[1280px] px-4 py-8 sm:px-6 lg:px-9 lg:py-12">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end"><div><p className="eyebrow">SIMULATION ENGINE</p><h1 className="mt-2 text-3xl font-black tracking-[-0.04em] sm:text-4xl">候診預測與隊列模擬引擎</h1><p className="mt-3 max-w-3xl text-sm leading-6 text-muted-foreground">依照最新版討論，不讓模型逐號獨立猜時間；先重建順序，再估每段叫號間隔並依序累加。</p></div><Button variant="outline" onClick={() => setViewMode('public')}>返回查詢頁</Button></div>
      <div className="mt-9 grid gap-3 md:grid-cols-4">
        <FlowStep index="01" icon={<Users />} title="有效隊列" detail="納入報到、取消、過號與插號規則" />
        <FlowStep index="02" icon={<Gauge />} title="間隔估計" detail="近期節奏、診間基準與波動參數" />
        <FlowStep index="03" icon={<TimerReset />} title="依序累加" detail="確保後面號碼不早於前面號碼" />
        <FlowStep index="04" icon={<Activity />} title="動態區間" detail="距離越近、資訊越完整，區間越窄" />
      </div>
      <div className="mt-8 grid gap-7 lg:grid-cols-[1fr_0.8fr]">
        <Card className="rounded-3xl border-border">
          <CardHeader><CardTitle className="text-xl font-black">目前模擬參數</CardTitle><CardDescription>{clinic.name}・{clinic.department}</CardDescription></CardHeader>
          <CardContent className="grid gap-3 sm:grid-cols-2">
            <Parameter label="診間基準服務時間" value={`${clinic.baseServiceMinutes.toFixed(1)} 分鐘`} meter={Math.min(100, clinic.baseServiceMinutes * 10)} />
            <Parameter label="最近六位平均節奏" value={`${recentAverage.toFixed(1)} 分鐘`} meter={Math.min(100, recentAverage * 10)} />
            <Parameter label="服務時間波動" value={`± ${clinic.variability.toFixed(1)} 分鐘`} meter={clinic.variability * 22} />
            <Parameter label="未報到不確定性" value={`${prediction.unreportedAhead} 人在前方`} meter={prediction.unreportedAhead * 18} />
            <Parameter label="有效隊列長度" value={`${effectiveQueue(clinic).length} 人`} meter={effectiveQueue(clinic).length * 6} />
            <Parameter label="本次區間可靠度" value={`${prediction.reliability}%`} meter={prediction.reliability} accent />
          </CardContent>
        </Card>
        <div className="space-y-4">
          <div className="rounded-3xl border border-amber-300/50 bg-amber-50 p-5 text-amber-950"><p className="flex items-center gap-2 font-bold"><AlertTriangle className="size-4" /> 原型誠實標示</p><p className="mt-2 text-sm leading-6 text-amber-900/75">目前網站用可解釋的規則與隨機參數模擬結果，沒有把「±3 分鐘 90%」冒充已達成成果。未來才以離散事件資料比較移動平均、LightGBM、CatBoost 與 XGBoost。</p></div>
          <div className="rounded-3xl border border-border bg-card p-5"><p className="flex items-center gap-2 font-bold"><Bot className="size-4 text-primary" /> LLM 僅列為選配</p><p className="mt-2 text-sm leading-6 text-muted-foreground">若未來加入自然語言介面，只負責查詢與整理平台既有資料；不負責候診預測、不診斷、不治療，也不替使用者選院。</p></div>
          <div className="rounded-3xl border border-border bg-card p-5"><p className="flex items-center gap-2 font-bold"><ShieldCheck className="size-4 text-primary" /> 隱私邊界</p><p className="mt-2 text-sm leading-6 text-muted-foreground">公開端只顯示模擬掛號號碼、目前叫號、候診人數與更新時間；真實導入時仍需院所端去識別化與資安審查。</p></div>
        </div>
      </div>
    </div>
  );
}

function SimulationMap({ clinics, selectedId, selectClinic }: { clinics: Clinic[]; selectedId: string; selectClinic: (clinic: Clinic) => void }) {
  return (
    <div className="simulation-map relative min-h-[520px] overflow-hidden rounded-3xl border border-border bg-[#e8f1e9] shadow-sm">
      <div className="absolute left-5 top-5 z-10 rounded-2xl border border-white/70 bg-white/90 p-3 shadow-lg backdrop-blur"><p className="text-xs font-bold">宜蘭縣模擬地圖</p><p className="mt-0.5 text-[11px] text-muted-foreground">位置與地址均為模擬資料</p></div>
      {clinics.map((clinic) => <button key={clinic.id} type="button" className={`map-marker ${clinic.id === selectedId ? 'map-marker-active' : ''}`} style={{ left: `${clinic.mapX}%`, top: `${clinic.mapY}%` }} onClick={() => selectClinic(clinic)} aria-label={`查看${clinic.name}`}><MapPin className="size-4" /><span>{clinic.name}</span></button>)}
      <div className="map-river" /><div className="map-road map-road-a" /><div className="map-road map-road-b" /><div className="map-road map-road-c" />
    </div>
  );
}

function Metric({ label, value, suffix, accent, bordered }: { label: string; value: string; suffix?: string; accent?: boolean; bordered?: boolean }) {
  return <div className={`px-3 py-3 text-center sm:px-5 ${bordered ? 'border-x border-border' : ''}`}><p className="text-[10px] font-medium tracking-[0.05em] text-muted-foreground">{label}</p><p className={`mt-0.5 text-lg font-extrabold ${accent ? 'text-primary' : ''}`}>{value}{suffix && <span className="ml-0.5 text-[11px] font-medium text-muted-foreground">{suffix}</span>}</p></div>;
}

function QueueFact({ icon, label, value, bordered }: { icon: ReactNode; label: string; value: string; bordered?: boolean }) {
  return <div className={bordered ? 'border-x border-white/10' : ''}><div className="flex items-center justify-center gap-1 text-white/45">{icon}<span className="text-[10px]">{label}</span></div><p className="mt-1 text-xs font-semibold text-white/85">{value}</p></div>;
}

function StatusBadge({ status, dark }: { status: QueueStatus; dark?: boolean }) {
  const classes: Record<QueueStatus, string> = { reported: dark ? 'bg-white/10 text-white/80' : 'bg-primary/10 text-primary', unreported: 'bg-slate-100 text-slate-600', overdue: 'bg-amber-100 text-amber-800', priority: 'bg-rose-100 text-rose-700' };
  return <span className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ${classes[status]}`}>{statusLabel(status)}</span>;
}

function SectionHeading({ eyebrow, title, detail }: { eyebrow: string; title: string; detail: string }) {
  return <div className="mb-4 flex flex-col justify-between gap-1 sm:flex-row sm:items-end"><div><p className="eyebrow">{eyebrow}</p><h2 className="section-title">{title}</h2></div><p className="text-xs text-muted-foreground">{detail}</p></div>;
}

function EventButton({ icon, label, onClick, warning }: { icon: ReactNode; label: string; onClick: () => void; warning?: boolean }) {
  return <button type="button" onClick={onClick} className={`event-button ${warning ? 'event-button-warning' : ''}`}><span>{icon}</span><strong>{label}</strong></button>;
}

function EmptyResult({ onReset }: { onReset: () => void }) {
  return <div className="grid min-h-72 place-items-center rounded-3xl border border-dashed border-border bg-card/60 p-6 text-center"><div><MapPin className="mx-auto size-7 text-muted-foreground" /><p className="mt-3 font-bold">這組條件沒有模擬院所</p><p className="mt-1 text-sm text-muted-foreground">換一個鄉鎮或科別即可繼續。</p><Button variant="outline" className="mt-4" onClick={onReset}>清除篩選</Button></div></div>;
}

function FlowStep({ index, icon, title, detail }: { index: string; icon: ReactNode; title: string; detail: string }) {
  return <div className="relative rounded-3xl border border-border bg-card p-5 shadow-sm"><div className="flex items-center justify-between"><span className="grid size-10 place-items-center rounded-2xl bg-primary/10 text-primary">{icon}</span><span className="text-xs font-black text-border">{index}</span></div><h3 className="mt-5 font-black">{title}</h3><p className="mt-2 text-sm leading-6 text-muted-foreground">{detail}</p></div>;
}

function Parameter({ label, value, meter, accent }: { label: string; value: string; meter: number; accent?: boolean }) {
  return <div className="rounded-2xl border border-border bg-muted/25 p-4"><div className="flex items-center justify-between gap-3"><span className="text-xs text-muted-foreground">{label}</span><strong className={accent ? 'text-primary' : ''}>{value}</strong></div><div className="mt-3 h-1.5 overflow-hidden rounded-full bg-muted"><div className={`h-full rounded-full ${accent ? 'bg-primary' : 'bg-foreground/25'}`} style={{ width: `${Math.min(100, Math.max(5, meter))}%` }} /></div></div>;
}
