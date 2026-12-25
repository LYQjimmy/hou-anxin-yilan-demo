/** Same-origin Sites gateway. Role secrets and model weights never reach browsers. */
export type GatewayConfig = {
  HOUANXIN_BACKEND_ORIGIN: string;
  HOUANXIN_PUBLIC_ORIGIN: string;
  HOUANXIN_SIMULATION_TOKEN: string;
  HOUANXIN_HOSPITAL_TOKEN: string;
};
const sessions = new Set(['demo-green-field', 'demo-peace-united', 'demo-morning-light']);
const cookieName = 'houanxin_reviewer';
const client = 'houanxin-local-v1';
const encoder = new TextEncoder();
const safeHeaders = { 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer' };

function reply(data: unknown, status = 200, extra: Record<string, string> = {}) {
  return Response.json(data, { status, headers: { ...safeHeaders, ...extra } });
}
function fail(code: string, message: string, status: number) { return reply({ error: { code, message } }, status); }
async function mac(secret: string, message: string) {
  const key = await crypto.subtle.importKey('raw', encoder.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return Array.from(new Uint8Array(await crypto.subtle.sign('HMAC', key, encoder.encode(message))), x => x.toString(16).padStart(2, '0')).join('');
}
function equal(a: string, b: string) {
  if (a.length !== b.length) return false;
  let diff = 0; for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
async function reviewerCookie(request: Request, secret: string) {
  const token = request.headers.get('cookie')?.split(';').map(x => x.trim()).find(x => x.startsWith(cookieName + '='))?.slice(cookieName.length + 1) ?? '';
  const parts = token.split('.');
  if (parts.length !== 3 || !/^[a-f0-9-]{36}$/.test(parts[0]) || !/^\d{10}$/.test(parts[1])) return false;
  const expiry = Number(parts[1]);
  if (expiry < Date.now() / 1000 || expiry > Date.now() / 1000 + 3700) return false;
  return equal(parts[2], await mac(secret, 'reviewer-cookie-v1:' + parts.slice(0, 2).join('.')));
}
function configured(config: GatewayConfig) {
  try {
    const publicURL = new URL(config.HOUANXIN_PUBLIC_ORIGIN);
    const backend = new URL(config.HOUANXIN_BACKEND_ORIGIN);
    const local = publicURL.hostname === '127.0.0.1' && backend.hostname === '127.0.0.1';
    return config.HOUANXIN_SIMULATION_TOKEN?.length >= 48 && config.HOUANXIN_HOSPITAL_TOKEN?.length >= 48
      && config.HOUANXIN_SIMULATION_TOKEN !== config.HOUANXIN_HOSPITAL_TOKEN
      && (local || (publicURL.origin === 'https://hou-anxin-yilan-demo.jimmy484002.chatgpt.site'
        && backend.origin === 'https://houanxin-ai-demo.onrender.com'))
      && backend.href === backend.origin + '/' && publicURL.href === publicURL.origin + '/';
  } catch { return false; }
}

export async function handleGateway(request: Request, config: GatewayConfig, upstream: typeof fetch = fetch): Promise<Response> {
  if (!configured(config)) return fail('DEMO_NOT_READY', '展示服務尚未完成連線設定', 503);
  const url = new URL(request.url);
  const origin = config.HOUANXIN_PUBLIC_ORIGIN;
  if (url.origin !== origin) return fail('UNTRUSTED_HOST', '請使用候安心展示網址', 403);
  if (request.headers.get('origin') && request.headers.get('origin') !== origin)
    return fail('UNTRUSTED_ORIGIN', '不允許跨網站操作', 403);
  if (!['GET', 'POST'].includes(request.method)) return fail('METHOD_NOT_ALLOWED', '不支援此操作方式', 405);
  const path = url.pathname;
  const authorized = await reviewerCookie(request, config.HOUANXIN_SIMULATION_TOKEN);
  if (path === '/api/auth/me' && request.method === 'GET') {
    let headers = {};
    if (!authorized) {
      const payload = crypto.randomUUID() + '.' + (Math.floor(Date.now() / 1000) + 3600);
      const token = payload + '.' + await mac(config.HOUANXIN_SIMULATION_TOKEN, 'reviewer-cookie-v1:' + payload);
      headers = { 'Set-Cookie': `${cookieName}=${token}; HttpOnly; SameSite=Strict; Path=/api; Max-Age=3600${url.protocol === 'https:' ? '; Secure' : ''}` };
    }
    return reply({ role: 'reviewer', scope: [...sessions], data_origin: 'synthetic' }, 200, headers);
  }
  const privateMatch = path.match(/^\/api\/(hospital|simulation)\/sessions\/([a-z-]+)\/([a-z-]+)$/);
  const publicMatch = path.match(/^\/api\/sessions\/([a-z-]+)(?:\/(notifications|patients\/\d{1,3}))?$/);
  const publicRead = request.method === 'GET' && (path === '/api/clinics' || path === '/api/health' || (publicMatch && sessions.has(publicMatch[1])));
  const privateRead = request.method === 'GET' && privateMatch && sessions.has(privateMatch[2])
    && ['hospital/history', 'simulation/events', 'simulation/analysis', 'simulation/replay-check', 'simulation/export'].includes(privateMatch[1] + '/' + privateMatch[3]);
  const privateWrite = request.method === 'POST' && privateMatch && sessions.has(privateMatch[2])
    && ['hospital/commands', 'simulation/control', 'simulation/events'].includes(privateMatch[1] + '/' + privateMatch[3]);
  if (!publicRead && !privateRead && !privateWrite) return fail('DEMO_SCOPE_ONLY', '僅開放指定合成場次的展示操作', 403);
  if ((privateRead || privateWrite) && !authorized) return fail('REVIEWER_REQUIRED', '展示授權已過期，請重新整理頁面', 401);
  if (privateWrite && (request.headers.get('origin') !== origin || request.headers.get('x-houanxin-client') !== client
      || !request.headers.get('content-type')?.startsWith('application/json')))
    return fail('CSRF_REJECTED', '操作來源或格式不符合展示授權', 403);
  let body: string | undefined;
  if (privateWrite) {
    const reader = request.body?.getReader();
    let size = 0; const chunks: Uint8Array[] = [];
    if (!reader) return fail('INVALID_JSON', '缺少操作內容', 422);
    while (true) {
      const part = await reader.read(); if (part.done) break;
      size += part.value.byteLength;
      if (size > 16384) { await reader.cancel(); return fail('BODY_TOO_LARGE', '操作內容過大', 413); }
      chunks.push(part.value);
    }
    const bytes = new Uint8Array(size); let offset = 0;
    for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.length; }
    body = new TextDecoder().decode(bytes);
    try { const parsed = JSON.parse(body); if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw Error(); }
    catch { return fail('INVALID_JSON', '操作內容不是有效的 JSON 物件', 422); }
  }
  const backend = config.HOUANXIN_BACKEND_ORIGIN;
  const headers: Record<string, string> = { 'Accept': 'application/json', 'Origin': backend, 'X-HouAnxin-Client': client };
  if (privateRead || privateWrite) {
    headers.Authorization = 'Bearer ' + (privateMatch![1] === 'hospital' ? config.HOUANXIN_HOSPITAL_TOKEN : config.HOUANXIN_SIMULATION_TOKEN);
    headers['X-HouAnxin-Gateway'] = await mac(config.HOUANXIN_SIMULATION_TOKEN, 'houanxin-public-gateway-v1');
  }
  if (body) headers['Content-Type'] = 'application/json';
  async function read(target: string, method = 'GET', payload?: string) {
    const response = await upstream(backend + target, { method, headers, body: payload, redirect: 'manual', signal: AbortSignal.timeout(60000) });
    if (response.status >= 300 && response.status < 400) throw new Error('Backend redirect refused');
    if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('Unexpected backend response');
    const text = await response.text(); if (text.length > 2_000_000) throw new Error('Backend response too large');
    return { status: response.status, data: JSON.parse(text) };
  }
  try {
    if (privateMatch?.[3] === 'export') {
      const base = '/api/simulation/sessions/' + privateMatch[2];
      const analysis = await read(base + '/analysis');
      if (analysis.status !== 200) return reply(analysis.data, analysis.status);
      const events = await read(base + '/events?limit=100');
      if (events.status !== 200) return reply(events.data, events.status);
      return reply({ data_origin: 'synthetic', schema_version: 'public-observed-v1', analysis: analysis.data,
        events: events.data.events.filter((e: {received: boolean; run_id: string}) => e.received && e.run_id === analysis.data.run_id),
        note: '僅匯出已收到的事件與已觀測結果；不含模擬真值狀態、未來排程或私有模型。' }, 200,
      { 'Content-Disposition': `attachment; filename="houanxin-${privateMatch[2]}-observed.json"` });
    }
    const target = path + (privateMatch?.[3] === 'events' && request.method === 'GET' ? '?limit=100' : '');
    const result = await read(target, request.method, body);
    if (path === '/api/clinics' && result.status === 200)
      result.data.clinics = result.data.clinics.map((c: {sessions: {session_id: string}[]}) => ({...c, sessions:c.sessions.filter(s=>sessions.has(s.session_id))})).filter((c: {sessions: unknown[]})=>c.sessions.length);
    if (privateRead && result.status === 200 && Array.isArray(result.data.events))
      result.data.events = result.data.events.filter((e: {received: boolean})=>e.received);
    return reply(result.data, result.status);
  } catch (error) {
    // Only sanitized diagnostics stay in server logs; never return them to visitors.
    let detail = error instanceof Error ? error.name + ': ' + error.message : 'Unknown error';
    for (const secret of [config.HOUANXIN_HOSPITAL_TOKEN, config.HOUANXIN_SIMULATION_TOKEN]) detail = detail.split(secret).join('[redacted]');
    console.error('HouAnxin upstream unavailable:', detail.slice(0, 250));
    return fail('BACKEND_UNAVAILABLE', 'AI 服務暫時無法連線或正在啟動，請稍後重新確認', 503);
  }
}
