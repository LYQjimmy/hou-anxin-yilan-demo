// Explicitly bounded acceptance against the existing synthetic public demo.
import {createRequire} from 'node:module';
import {createHmac,randomUUID} from 'node:crypto';
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
const require=createRequire(import.meta.url);
const {chromium}=require(process.env.PLAYWRIGHT_PACKAGE || 'playwright');
const base='https://hou-anxin-yilan-demo.jimmy484002.chatgpt.site';
const backend='https://houanxin-ai-demo.onrender.com';
const out=new URL('../../outputs/release-20261206/',import.meta.url);
const ids=['demo-green-field','demo-peace-united','demo-morning-light'];
const report={checked_at:new Date().toISOString(),url:base,data_origin:'synthetic',checks:[],errors:[]};
const browser=await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true});
const context=await browser.newContext();
const headers={Origin:base,'X-HouAnxin-Client':'houanxin-local-v1','Content-Type':'application/json'};
const stable=s=>({session_id:s.session_id,run_id:s.run_id,state_version:s.state_version,simulation_time:s.simulation_time,control_status:s.control_status,patients:s.patients});
async function get(path){const r=await context.request.get(base+'/api'+path,{maxRedirects:0});assert.equal(r.status(),200);return r.json();}
const state=()=>get('/sessions/'+ids[0]);
const rev=s=>({command_id:randomUUID(),expected_run_id:s.run_id,expected_version:s.state_version});
async function expect(label,path,options,status,code){const r=await context.request.fetch(path,{maxRedirects:0,...options});assert.equal(r.status(),status,label+': '+await r.text());if(code)assert.equal((await r.json()).error.code,code);report.checks.push({label,status});return r;}
try {
 const health=await get('/health');assert.equal(health.models.lightgbm.sha256,'225b0a14f96f5d2f3f92e222bc06eedbcc5ddc6ac98669210e8fd59b1c94f932');report.model=health.models.lightgbm;
 if(process.argv.includes('--after-restart')){
   const before=JSON.parse(await fs.readFile(new URL('restart-before.json',out),'utf8'));
   const after=await Promise.all(ids.map(id=>get('/sessions/'+id)));
   assert.deepEqual(after.map(stable),before.states);
   await get('/auth/me');
   for(const id of ids)assert.equal((await get('/simulation/sessions/'+id+'/replay-check')).consistent,true);
   report.checks.push({label:'三場次雲端重啟後狀態、患者、預測完全一致且事件重播成功',status:200});
 }else{
   const target=base+'/api/hospital/sessions/'+ids[0]+'/commands';
   const s=await state();const waiting=s.patients.find(p=>p.status==='waiting');assert.ok(waiting);
   const invalid={...rev(s),operation:'finish_service',encounter_id:waiting.encounter_id};
   await expect('沒有展示 Cookie 不可寫入',target,{method:'POST',headers,data:invalid},401,'REVIEWER_REQUIRED');
   const auth=await context.request.get(base+'/api/auth/me');assert.equal((await auth.json()).role,'reviewer');
   const cookie=(await context.cookies()).find(c=>c.name==='houanxin_reviewer');assert.ok(cookie.httpOnly&&cookie.secure&&cookie.sameSite==='Strict');assert.equal(cookie.path,'/api');report.checks.push({label:'HttpOnly Secure SameSite=Strict Cookie，權限僅 reviewer',status:200});
   await expect('跨來源拒絕',target,{method:'POST',headers:{...headers,Origin:'https://example.com'},data:invalid},403,'UNTRUSTED_ORIGIN');
   await expect('缺少 CSRF 標頭拒絕',target,{method:'POST',headers:{Origin:base,'Content-Type':'application/json'},data:invalid},403,'CSRF_REJECTED');
   await expect('超出展示場次拒絕',base+'/api/simulation/sessions/not-authorized/control',{method:'POST',headers,data:invalid},403,'DEMO_SCOPE_ONLY');
   await expect('任意建立場次拒絕',base+'/api/simulation/sessions',{method:'POST',headers,data:{}},403,'DEMO_SCOPE_ONLY');
   await expect('登入角色權杖入口不公開',base+'/api/auth/login',{method:'POST',headers,data:{}},403,'DEMO_SCOPE_ONLY');
   await expect('超大本文拒絕',target,{method:'POST',headers,data:'x'.repeat(17000)},413,'BODY_TOO_LARGE');
   await expect('不合法患者狀態轉換拒絕',target,{method:'POST',headers,data:invalid},409,'INVALID_TRANSITION');
   assert.equal((await state()).state_version,s.state_version);
   const control=base+'/api/simulation/sessions/'+ids[0]+'/control';
   await expect('公開單步時間上限',control,{method:'POST',headers,data:{...rev(s),operation:'step',seconds:600}},422,'DEMO_STEP_LIMIT');
   const body={...rev(s),operation:'speed',speed:1};
   const r=await expect('合法展示操作',control,{method:'POST',headers,data:body},200);
   const duplicate=await expect('同一指令不重複套用',control,{method:'POST',headers,data:body},200);assert.deepEqual(await r.json(),await duplicate.json());
   await expect('舊版本不能覆寫',control,{method:'POST',headers,data:{...body,command_id:randomUUID()}},409,'STALE_REVISION');
   await expect('同 ID 不同內容拒絕',control,{method:'POST',headers,data:{...body,speed:5}},409,'IDEMPOTENCY_CONFLICT');
   const secrets=JSON.parse(await fs.readFile(new URL('../../outputs/p0-sites-20261130/private/runtime-config.json',import.meta.url),'utf8'));
   const gateway=createHmac('sha256',secrets.HOUANXIN_SIMULATION_TOKEN).update('houanxin-public-gateway-v1').digest('hex');
   const direct=backend+'/api/simulation/sessions/'+ids[0]+'/events';
   const directHeaders={...headers,Origin:backend,'X-HouAnxin-Gateway':gateway};
   const event={...rev(await state()),kind:'pause'};
   await expect('直接匿名 Render 寫入拒絕',direct,{method:'POST',headers:{Origin:backend},data:event},403,'REVIEWER_GATEWAY_REQUIRED');
   await expect('有 gateway 仍須原始角色授權',direct,{method:'POST',headers:directHeaders,data:event},401);
   await expect('醫院角色不能注入模擬事件',direct,{method:'POST',headers:{...directHeaders,Authorization:'Bearer '+secrets.HOUANXIN_HOSPITAL_TOKEN},data:event},403);
   const page=await context.newPage();const response=await page.goto(base);assert.equal(response.status(),200);
   const assets=await page.locator('script[src],link[rel=stylesheet]').evaluateAll(es=>es.map(e=>e.src||e.href));
   for(const url of assets){assert.equal(new URL(url).origin,base);const r=await context.request.get(url);const text=await r.text();for(const secret of Object.values(secrets))assert.ok(!text.includes(secret));assert.ok(!text.includes('127.0.0.1:8765'));}
   report.checks.push({label:'公開 HTML 與資產無私有權杖或本機 API',status:200,assets:assets.length});
   for(const path of ['/models/lightgbm.joblib','/private/runtime-config.json','/.env','/.git/config'])await expect('私人檔案不可下載 '+path,base+path,{},404);
   const timings=[];for(let i=0;i<5;i++){const t=performance.now();await state();timings.push(Math.round(performance.now()-t));}report.read_latency_ms=timings;
   const current=await state();const bad={...rev(current),operation:'finish_service',encounter_id:current.patients.find(p=>p.status==='waiting').encounter_id};
   let limited=false;for(let i=0;i<31;i++){const r=await context.request.post(target,{headers,data:{...bad,command_id:randomUUID()}});if(r.status()===429){assert.equal((await r.json()).error.code,'DEMO_RATE_LIMIT');limited=true;break;}assert.equal(r.status(),409);}
   assert.ok(limited);assert.equal((await state()).state_version,current.state_version);report.checks.push({label:'有限次無效操作觸發持久化限額，隊列未變',status:429});
   const states=await Promise.all(ids.map(id=>get('/sessions/'+id)));assert.ok(states.every(s=>s.control_status!=='running'));
   await fs.writeFile(new URL('restart-before.json',out),JSON.stringify({checked_at:new Date().toISOString(),states:states.map(stable)},null,2));
 }
}catch(e){report.errors.push(String(e));process.exitCode=1;}
finally{await browser.close();const name=process.argv.includes('--after-restart')?'public-restart':'public-security';await fs.writeFile(new URL(name+'.json',out),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));}
