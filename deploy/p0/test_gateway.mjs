import test from 'node:test';
import assert from 'node:assert/strict';
import { handleGateway } from './public-gateway.ts';
const origin='https://hou-anxin-yilan-demo.jimmy484002.chatgpt.site';
const config={HOUANXIN_PUBLIC_ORIGIN:origin,HOUANXIN_BACKEND_ORIGIN:'https://houanxin-ai-demo.onrender.com',HOUANXIN_SIMULATION_TOKEN:'s'.repeat(64),HOUANXIN_HOSPITAL_TOKEN:'h'.repeat(64)};
const calls=[];
const upstream=async(url,init)=>{calls.push({url,init});return Response.json({ok:true},{headers:{'Set-Cookie':'should-not-leak'}});};
function request(path,options={}){return new Request(origin+path,options);}
async function cookie(){return (await handleGateway(request('/api/auth/me'),config,upstream)).headers.get('set-cookie').split(';')[0];}
function write(path,cookieValue,body='{}',headers={}) {return request(path,{method:'POST',headers:{Origin:origin,'X-HouAnxin-Client':'houanxin-local-v1','Content-Type':'application/json',Cookie:cookieValue,...headers},body});}
const command='/api/hospital/sessions/demo-green-field/commands';

test('missing private settings fail closed',async()=>assert.equal((await handleGateway(request('/api/clinics'),{})).status,503));
test('reviewer authorization is scoped and HttpOnly',async()=>{
 const r=await handleGateway(request('/api/auth/me'),config,upstream); const text=await r.text();
 assert.match(r.headers.get('set-cookie'),/HttpOnly; SameSite=Strict/);assert.match(r.headers.get('set-cookie'),/Secure/);
 assert.equal(JSON.parse(text).role,'reviewer');assert.equal(JSON.parse(text).scope.length,3);assert.ok(!text.includes(config.HOUANXIN_SIMULATION_TOKEN));
});
test('private actions require a signed cookie',async()=>{
 assert.equal((await handleGateway(write(command,''),config,upstream)).status,401);
 assert.equal((await handleGateway(write(command,(await cookie())+'tampered'),config,upstream)).status,401);
});
test('cross origin writes and unknown routes are denied',async()=>{
 const c=await cookie();
 assert.equal((await handleGateway(write(command,c,'{}',{Origin:'https://evil.example'}),config,upstream)).status,403);
 for(const path of ['/api/auth/login','/api/simulation/sessions','/api/hospital/sessions/demo-clear-heart/commands','/api/hospital/sessions/../../models'])
  assert.equal((await handleGateway(write(path,c),config,upstream)).status,403);
});
test('large and malformed payloads fail before forwarding',async()=>{
 const c=await cookie();
 assert.equal((await handleGateway(write(command,c,'x'.repeat(17000)),config,upstream)).status,413);
 assert.equal((await handleGateway(write(command,c,'[]'),config,upstream)).status,422);
});
test('authorized command uses fixed upstream and private server credentials only',async()=>{
 calls.length=0;const r=await handleGateway(write(command,await cookie(),'{"operation":"call_next"}'),config,upstream);
 assert.equal(r.status,200);assert.equal(calls[0].url,config.HOUANXIN_BACKEND_ORIGIN+command);
 assert.equal(calls[0].init.headers.Authorization,'Bearer '+config.HOUANXIN_HOSPITAL_TOKEN);
 assert.equal(calls[0].init.headers['X-HouAnxin-Gateway'].length,64);
 assert.equal(calls[0].init.headers.Origin,config.HOUANXIN_BACKEND_ORIGIN);assert.equal(r.headers.get('set-cookie'),null);
 assert.ok(!JSON.stringify(await r.json()).includes(config.HOUANXIN_HOSPITAL_TOKEN));
});
test('backend HTML or verification pages never masquerade as prediction data',async()=>{
 const r=await handleGateway(request('/api/clinics'),config,async()=>new Response('<html>challenge</html>',{status:403,headers:{'content-type':'text/html'}}));
 assert.equal(r.status,503);assert.equal((await r.json()).error.code,'BACKEND_UNAVAILABLE');
});
test('Cloudflare-compatible manual redirects are refused without forwarding credentials',async()=>{
 let count=0;
 const r=await handleGateway(request('/api/health'),config,async(url,init)=>{count++;assert.equal(init.redirect,'manual');return new Response(null,{status:302,headers:{Location:'https://example.invalid/'}});});
 assert.equal(count,1);assert.equal(r.status,503);
});
test('catalog exposes only the three authorized synthetic sessions',async()=>{
 const r=await handleGateway(request('/api/clinics'),config,async()=>Response.json({clinics:[{id:'green-field',sessions:[{session_id:'demo-green-field'},{session_id:'private-other'}]},{id:'hidden',sessions:[{session_id:'other'}]}]}));
 const data=await r.json();assert.equal(data.clinics.length,1);assert.deepEqual(data.clinics[0].sessions,[{session_id:'demo-green-field'}]);
});
test('public experiment export excludes unreceived events and raw future state',async()=>{
 const r=await handleGateway(request('/api/simulation/sessions/demo-green-field/export',{headers:{Cookie:await cookie()}}),config,async(url)=>Response.json(url.endsWith('/analysis')?{run_id:'now',history:[]}:{events:[{received:true,run_id:'now',event_id:'seen'},{received:false,run_id:'now',event_id:'future'},{received:true,run_id:'old',event_id:'old'}]}));
 const data=await r.json();assert.deepEqual(data.events.map(e=>e.event_id),['seen']);assert.equal(data.schema_version,'public-observed-v1');assert.equal(data.run,undefined);
});
