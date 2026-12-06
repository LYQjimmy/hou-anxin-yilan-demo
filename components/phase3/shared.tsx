'use client';

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { Cross, ShieldCheck } from 'lucide-react';
import {
  api,
  LOCAL_API,
  PUBLIC_REVIEWER,
  post,
  type Clinic,
  type Session,
  timeLabel,
} from '@/lib/phase3-api';
import './phase3.css';

export function useCatalog() {
  const [clinics, setClinics] = useState<Clinic[]>([]);
  const [error, setError] = useState('');
  const [now, setNow] = useState(0);
  const counter = useRef(0);
  const refresh = useCallback(async () => {
    const request = ++counter.current;
    try {
      const result = await api<{ clinics: Clinic[] }>('/clinics');
      if (request === counter.current) {
        setClinics(result.clinics);
        setError('');
        setNow(Date.now());
      }
    } catch (err) {
      if (request === counter.current)
        setError(err instanceof Error ? err.message : '無法連線到候診服務');
    }
  }, []);
  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      await refresh();
      if (!stopped) timer = setTimeout(poll, LOCAL_API ? 2000 : 5000);
    }
    void poll();
    const freshness = setInterval(() => setNow(Date.now()), 1000);
    return () => {
      stopped = true;
      counter.current++;
      clearTimeout(timer);
      clearInterval(freshness);
    };
  }, [refresh]);
  return { clinics, error, now, refresh };
}

const SELECTION_EVENT = 'houanxin-selection';
function selectionQuery(clinicId: string, sessionId: string) {
  const params = new URLSearchParams();
  if (clinicId) params.set('clinic', clinicId);
  if (sessionId) params.set('session', sessionId);
  return params.size ? `?${params}` : '';
}

export function useSelection(clinics: Clinic[]) {
  const [clinicId, setClinicId] = useState('green-field');
  const [sessionId, setSessionId] = useState('');
  const clinic = clinics.find((c) => c.id === clinicId) ?? clinics[0];
  const session =
    clinic?.sessions.find((s) => s.session_id === sessionId) ??
    clinic?.sessions[0];
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get('clinic')) setClinicId(params.get('clinic')!);
    if (params.get('session')) setSessionId(params.get('session')!);
  }, []);
  function remember(id: string, selected: string) {
    window.history.replaceState(
      null,
      '',
      window.location.pathname + selectionQuery(id, selected),
    );
    window.dispatchEvent(new Event(SELECTION_EVENT));
  }
  function chooseClinic(id: string) {
    setClinicId(id);
    setSessionId('');
    remember(id, '');
  }
  function chooseSession(id: string) {
    setSessionId(id);
    remember(clinic?.id ?? clinicId, id);
  }
  return { clinic, session, chooseClinic, setSessionId: chooseSession };
}

export function Header({
  title = '宜蘭智慧候診',
  controls,
  patient = false,
}: {
  title?: string;
  controls?: ReactNode;
  patient?: boolean;
}) {
  const [search, setSearch] = useState('');
  useEffect(() => {
    const update = () => {
      const params = new URLSearchParams(window.location.search);
      setSearch(
        selectionQuery(params.get('clinic') ?? '', params.get('session') ?? ''),
      );
    };
    update();
    document.title = `候安心｜${title}`;
    window.addEventListener(SELECTION_EVENT, update);
    return () => window.removeEventListener(SELECTION_EVENT, update);
  }, [title]);
  return (
    <>
      <div className="simulation-banner">
        <ShieldCheck size={14} />
        <span>此網站為模擬用 · 所有展示資料均為合成資料</span>
      </div>
      <header className="p3-header">
        <div className="p3-header-inner">
          <a href={`/${search}`} className="p3-brand">
            <span className="brand-mark">
              <Cross size={19} />
            </span>
            <span>
              <strong>候安心</strong>
              <small>{title}</small>
            </span>
          </a>
          <nav className="p3-nav" aria-label="展示介面">
            <a href={`/${search}`} aria-current={patient ? 'page' : undefined}>
              患者查詢
            </a>
            <a
              href={`/hospital${search}`}
              aria-current={
                !patient && title.includes('醫院') ? 'page' : undefined
              }
            >
              醫院管理
            </a>
            <a
              href={`/simulation${search}`}
              aria-current={
                !patient && title.includes('模擬') ? 'page' : undefined
              }
            >
              模擬控制
            </a>
            {controls}
          </nav>
        </div>
      </header>
    </>
  );
}

export function Selection({
  clinics,
  clinic,
  session,
  chooseClinic,
  setSessionId,
}: {
  clinics: Clinic[];
  clinic?: Clinic;
  session?: Session;
  chooseClinic: (id: string) => void;
  setSessionId: (id: string) => void;
}) {
  return (
    <div className="p3-selection">
      <label>
        院所／科別
        <select
          value={clinic?.id ?? ''}
          onChange={(e) => chooseClinic(e.target.value)}
          aria-label="院所／科別"
        >
          {clinics.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name} · {c.department}
            </option>
          ))}
        </select>
      </label>
      <label>
        門診場次
        <select
          value={session?.session_id ?? ''}
          onChange={(e) => setSessionId(e.target.value)}
          aria-label="門診場次"
        >
          {clinic?.sessions.map((s, i) => (
            <option key={s.session_id} value={s.session_id}>
              上午診 · 情境 {s.scenario} · 場次 {i + 1} · 第 {s.generation}{' '}
              次執行
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

export function SessionStrip({ session }: { session: Session }) {
  return (
    <div className="p3-strip">
      <span>
        模擬時間 <strong>{timeLabel(session.simulation_time)}</strong>
      </span>
      <span>
        {session.control_status === 'running'
          ? `時鐘運行中 · ${session.speed} 倍`
          : '模擬時鐘暫停'}
      </span>
      <span>
        {session.closed
          ? '門診已結束'
          : session.paused
            ? '醫師暫停看診'
            : session.opened
              ? '已開診'
              : '尚未開診'}
      </span>
      <span>狀態版本 {session.state_version}</span>
      <span>
        資料取得 <strong>{timeLabel(session.generated_at)}</strong>
      </span>
    </div>
  );
}

export function ErrorBanner({ message }: { message: string }) {
  return message ? (
    <p role="alert" className="p3-error">
      {message}。已暫停顯示有效候診預估，請稍後重新確認連線。
    </p>
  ) : null;
}

export function AuthGate({
  role,
  children,
}: {
  role: 'hospital' | 'simulation';
  children: ReactNode;
}) {
  const [authorized, setAuthorized] = useState(false);
  const [token, setToken] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [actualRole, setActualRole] = useState('');
  const [checked, setChecked] = useState(false);
  const inspect = useCallback(async () => {
    try {
      const result = await api<{ role: string }>('/auth/me');
      setActualRole(result.role);
      setAuthorized(PUBLIC_REVIEWER ? result.role === 'reviewer' : role === 'hospital' || result.role === role);
    } catch {
      setAuthorized(false);
    } finally {
      setChecked(true);
    }
  }, [role]);
  useEffect(() => {
    void inspect();
    const timer = setInterval(() => void inspect(), 10000);
    return () => clearInterval(timer);
  }, [inspect]);
  async function login(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      await post('/auth/login', { role, token });
      setToken('');
      await inspect();
    } catch (err) {
      setError(err instanceof Error ? err.message : '登入失敗');
    } finally {
      setBusy(false);
    }
  }
  if (!checked)
    return (
      <p className="p3-message" role="status">
        正在確認管理權限…
      </p>
    );
  if (!authorized)
    if (PUBLIC_REVIEWER) return <p className="p3-message" role="status">展示服務尚未連線，請稍後重新整理。公開體驗不需要輸入管理權杖。</p>;
  if (!authorized)
    return (
      <section className="p3-panel p3-login">
        <p className="eyebrow">{LOCAL_API ? 'LOCAL DEMO ACCESS' : 'STAGING ACCESS'}</p>
        <h1>{role === 'hospital' ? '醫院管理登入' : '模擬控制登入'}</h1>
        <p>
          使用管理員提供的{role === 'hospital' ? '醫院管理' : '模擬控制'}
          權杖。此介面僅操作合成門診資料。
        </p>
        {actualRole === 'hospital' && role === 'simulation' && (
          <p className="p3-message">
            目前為醫院管理角色，請使用模擬控制權杖切換權限。
          </p>
        )}
        <p className="p3-muted">
          {LOCAL_API ? '本機權杖取得方式請參閱 PHASE3_LOCAL.md。' : '僅限獲授權的展示管理員登入。'}
          權杖不會儲存在前端程式或瀏覽器儲存空間。
        </p>
        <form onSubmit={login}>
          <label>
            管理權杖
            <input
              aria-label="管理權杖"
              type="password"
              autoComplete="off"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              required
            />
          </label>
          {error && (
            <p role="alert" className="p3-error">
              {error}
            </p>
          )}
          <button className="p3-button" disabled={busy}>
            {busy ? '驗證中…' : '登入'}
          </button>
        </form>
      </section>
    );
  if (PUBLIC_REVIEWER) return <><div className="p3-auth-line"><span>競賽體驗 · 僅可操作三個指定合成場次 · 所有訪客共用展示進度</span></div>{children}</>;
  return (
    <>
      <div className="p3-auth-line">
        <span>
          已登入：
          {actualRole === 'simulation' ? '模擬控制管理員' : '醫院管理員'}
        </span>
        <button
          className="p3-link"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              await post('/auth/logout', {});
              setAuthorized(false);
              setActualRole('');
              setError('');
            } catch (err) {
              setError(err instanceof Error ? err.message : '登出失敗');
            } finally {
              setBusy(false);
            }
          }}
        >
          登出
        </button>
      </div>
      {error && (
        <p role="alert" className="p3-error">
          {error}
        </p>
      )}
      {children}
    </>
  );
}

export function Panel({
  title,
  children,
  className = '',
}: {
  title: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`p3-panel ${className}`}>
      <h2>{title}</h2>
      {children}
    </section>
  );
}

export function usePrivateResource<T>(
  path: string | null,
  version: number | undefined,
) {
  const [result, setResult] = useState<{
    path: string;
    version: number | undefined;
    data: T;
  } | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!path) return;
    setError('');
    let cancelled = false;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 8000);
    api<T>(path, { signal: controller.signal })
      .then((data) => {
        if (!cancelled) {
          setResult({ path, version, data });
          setError('');
        }
      })
      .catch((err) => {
        if (!cancelled)
          setError(err instanceof Error ? err.message : '讀取失敗');
      });
    return () => {
      cancelled = true;
      clearTimeout(timeout);
      controller.abort();
    };
  }, [path, version]);
  return {
    data:
      !error && result?.path === path && result.version === version
        ? result.data
        : undefined,
    loading:
      !!path &&
      !error &&
      (result?.path !== path || result?.version !== version),
    error,
  };
}
