'use client';

import {
  Activity,
  ArrowUpRight,
  Clock3,
  Cross,
  HeartPulse,
  Info,
  ListFilter,
  LocateFixed,
  Map,
  MapPin,
  Navigation,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Users,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';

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
  createInitialClinics,
  effectiveQueue,
  estimateForTicket,
  nowRegistrationEstimate,
  padTicket,
  pulseClinic,
  queueRows,
  type Clinic,
  type Prediction,
} from '@/lib/simulation';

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

export default function Home() {
  const [clinics, setClinics] = useState(createInitialClinics);
  const [selectedId, setSelectedId] = useState('green-field');
  const [department, setDepartment] = useState<Clinic['department']>('家醫科');
  const [district, setDistrict] = useState('全部鄉鎮');
  const [trackedInput, setTrackedInput] = useState('042');
  const [trackedTicket, setTrackedTicket] = useState(42);
  const [mapMode, setMapMode] = useState(false);
  const [showInfo, setShowInfo] = useState(false);
  const [simulationSecond, setSimulationSecond] = useState(0);
  const [lastUpdatedSecond, setLastUpdatedSecond] = useState(0);
  const [notice, setNotice] = useState('請選擇院所並輸入掛號號碼');
  const simulationSecondRef = useRef(0);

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

  useEffect(() => {
    const timer = window.setInterval(() => {
      simulationSecondRef.current += 1;
      const nextSecond = simulationSecondRef.current;
      setSimulationSecond(nextSecond);

      if (nextSecond % UPDATE_INTERVAL_SECONDS === 0) {
        setClinics((currentClinics) =>
          currentClinics.map(
            (clinic) => pulseClinic(clinic, UPDATE_INTERVAL_SECONDS).clinic,
          ),
        );
        setLastUpdatedSecond(nextSecond);
        setNotice('候診時間已更新');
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
    setSelectedId(clinic.id);
    setTrackedTicket(suggestedTicket);
    setTrackedInput(padTicket(suggestedTicket));
    setNotice(`已選擇 ${clinic.name}・${clinic.department}・${clinic.doctor}`);
  }

  function searchTicket() {
    const parsed = Number.parseInt(trackedInput, 10);
    if (!Number.isFinite(parsed) || parsed <= 0 || parsed > 999) {
      setNotice('請輸入 001–999 的掛號號碼');
      return;
    }
    setTrackedTicket(parsed);
    const exists = selectedClinic.patients.some(
      (patient) => patient.ticket === parsed && patient.status !== 'cancelled',
    );
    setNotice(
      exists
        ? `已定位 ${selectedClinic.name} ${padTicket(parsed)} 號並更新候診預估`
        : `此情境沒有 ${padTicket(parsed)} 號，暫以現在加入隊列估算`,
    );
  }

  return (
    <main className="min-h-screen bg-background text-foreground">
      <div className="simulation-banner">
        <ShieldCheck className="size-3.5 shrink-0" />
        <span>此網站為模擬用</span>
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
                宜蘭智慧候診
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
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
              <span>使用提醒</span>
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
              <p className="font-bold">使用提醒</p>
              <p className="mt-0.5 leading-6 text-muted-foreground">
                所有院所名稱、候診人數、叫號與預估時間皆為模擬資料，不能作為真實就醫依據。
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
      />

      <footer className="border-t border-border bg-card/80">
        <div className="mx-auto max-w-[1480px] px-5 py-7 text-xs text-muted-foreground lg:px-9">
          <div>
            <p className="font-semibold text-foreground">
              候安心・宜蘭智慧候診
            </p>
            <p className="mt-1">
              此網站為模擬用；所有院所、候診號碼與預估時間皆非真實醫療資訊。
            </p>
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
  } = props;

  return (
    <div className="mx-auto max-w-[1480px] px-4 py-7 sm:px-6 lg:px-9 lg:py-9">
      <section className="mb-6">
        <div>
          <div className="mb-2 flex items-center gap-2 text-xs font-semibold tracking-[0.08em] text-primary">
            <Sparkles className="size-3.5" /> 宜蘭智慧候診
          </div>
          <h1 className="max-w-3xl text-3xl font-extrabold tracking-[-0.045em] sm:text-4xl">
            不是只看叫到幾號，
            <span className="text-primary">而是知道還要等多久。</span>
          </h1>
          <p className="mt-3 max-w-2xl text-sm leading-6 text-muted-foreground">
            選擇院所與科別，比較候診時間；輸入掛號號碼後即可查看即時預估。
          </p>
        </div>
      </section>

      <SimulationClockStrip
        simulationSecond={simulationSecond}
        lastUpdatedSecond={lastUpdatedSecond}
      />

      <div className="mt-7 grid gap-7 xl:grid-cols-[minmax(0,1.08fr)_minmax(420px,0.92fr)]">
        <section aria-labelledby="nearby-title" className="order-2 xl:order-1">
          <div className="mb-4 flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
            <div>
              <h2 id="nearby-title" className="section-title">
                找院所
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

        <section
          aria-labelledby="my-queue-title"
          className="order-1 min-w-0 xl:order-2"
        >
          <div className="mb-4">
            <h2 id="my-queue-title" className="section-title">
              查詢候診時間
            </h2>
            <p className="mt-1 text-xs leading-5 text-muted-foreground">
              選擇院所，並輸入掛號號碼查看預估叫號時間。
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
                <span>掛號號碼</span>
                <div className="relative">
                  <Input
                    id="tracked-ticket"
                    aria-label="輸入掛號號碼"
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
                為保護隱私，正式服務需驗證本人後才會顯示個人候診資訊。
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

          <div className="mt-4">
            <div className="rounded-2xl border border-border bg-card p-4">
              <p className="text-[11px] font-semibold text-muted-foreground">
                若現在加入候診
              </p>
              <p className="mt-1 text-xl font-black tracking-[-0.035em] text-foreground">
                {nowEstimate.low}–{nowEstimate.high} 分鐘
              </p>
              <p className="mt-1 text-[11px] text-muted-foreground">
                僅供時間安排參考
              </p>
            </div>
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
}: {
  simulationSecond: number;
  lastUpdatedSecond: number;
}) {
  return (
    <section className="clock-strip" aria-label="模擬時鐘與資料新鮮度">
      <div>
        <span className="live-dot" />
        <p>即時更新</p>
        <strong>{formatSimulationTime(simulationSecond)}</strong>
      </div>
      <div>
        <RefreshCw className="size-3.5" />
        <p>上次更新</p>
        <strong>{formatSimulationTime(lastUpdatedSecond)}</strong>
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
      aria-label={`查看${clinic.name}候診時間`}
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
            <Users className="size-3.5" /> 候診約 {queueLength} 人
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
              掛號 {padTicket(trackedTicket)}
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
        <div className="mt-7 flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-white/7 px-4 py-3 text-sm text-white/75">
          <span>
            前方約{' '}
            <strong className="text-white">
              {prediction.effectiveAhead} 人
            </strong>
          </span>
          <span className="flex items-center gap-1.5">
            <RefreshCw className="size-3.5" /> {countdown} 秒後更新
          </span>
        </div>
      </CardContent>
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
          <h3 id="public-queue-title" className="section-title">
            接下來的叫號預估
          </h3>
        </div>
        <Badge variant="outline" className="text-[10px]">
          僅顯示號碼與時間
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
        <p className="text-xs font-bold">宜蘭縣院所分布</p>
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

function EmptyResult({ onReset }: { onReset: () => void }) {
  return (
    <div className="grid min-h-72 place-items-center rounded-3xl border border-dashed border-border bg-card/60 p-6 text-center">
      <div>
        <MapPin className="mx-auto size-7 text-muted-foreground" />
        <p className="mt-3 font-bold">這組條件沒有符合的院所</p>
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
