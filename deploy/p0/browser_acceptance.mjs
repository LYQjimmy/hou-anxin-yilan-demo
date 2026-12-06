import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
const require=createRequire(import.meta.url);
const {chromium}=require(process.env.PLAYWRIGHT_PACKAGE || 'playwright');
const base=process.env.HOUANXIN_ACCEPTANCE_URL || 'http://127.0.0.1:4300', output=new URL('../../outputs/p0-sites-20261130/',import.meta.url);
const mode=base.startsWith('http://127.0.0.1:')?'local':'public';
if(!['http://127.0.0.1:4300','https://hou-anxin-yilan-demo.jimmy484002.chatgpt.site'].includes(base)) throw Error('Unknown acceptance target');
const browser=await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true});
const report={environment:mode,checked_at:new Date().toISOString(),data_origin:'synthetic',checks:[],errors:[]};
try {
 const context=await browser.newContext({locale:'zh-TW',timezoneId:'Asia/Taipei',viewport:{width:1440,height:1000}});
 const pages=[];
 for(const [label,path] of [['patient','/'],['hospital','/hospital'],['simulation','/simulation']]) {
  const p=await context.newPage();pages.push(p);p.on('pageerror',e=>report.errors.push(e.message));
  const r=await p.goto(base+path);assert.equal(r.status(),200);
  await p.getByRole('navigation',{name:'展示介面'}).waitFor();
  await p.screenshot({path:fileURLToPath(new URL(mode+'-'+label+'.png',output)),fullPage:true});
  report.checks.push(label+' route rendered');
 }
 const [patient,hospital,simulation]=pages;
 const reset=simulation.waitForResponse(r=>r.request().method()==='POST'&&r.url().endsWith('/control'));
 await simulation.getByRole('button',{name:'重新開始',exact:true}).click();
 await simulation.getByRole('button',{name:'確認重新開始此場次',exact:true}).click();
 assert.equal((await reset).status(),200);
 await hospital.reload();
 const state=async()=>{const r=await context.request.get(base+'/api/sessions/demo-green-field');assert.equal(r.status(),200);return r.json();};
 const before=await state();
 assert.ok(before.patients.some(p=>p.prediction.source==='lightgbm'));
 report.checks.push('real pinned LightGBM through built Worker');
 const call=hospital.waitForResponse(r=>r.request().method()==='POST'&&r.url().endsWith('/commands'));
 await hospital.getByRole('button',{name:'叫下一號',exact:true}).click();
 assert.equal((await call).status(),200);const called=await state();assert.notEqual(called.current_ticket,before.current_ticket);
 report.checks.push('hospital call changed shared state');
 await simulation.reload();
 await simulation.getByLabel('事件類型',{exact:true}).selectOption('pause');
 const event=simulation.waitForResponse(r=>r.request().method()==='POST'&&r.url().endsWith('/events'));
 await simulation.getByRole('button',{name:'注入事件',exact:true}).click();
 assert.equal((await event).status(),200);const paused=await state();assert.equal(paused.paused,true);assert.ok(paused.state_version>called.state_version);
 assert.ok(paused.patients.some(p=>p.prediction.source==='lightgbm'&&p.prediction.state_version===paused.state_version));
 report.checks.push('pause event produced new model predictions');
 await patient.getByText('醫師暫停看診',{exact:false}).first().waitFor({timeout:20000});
 report.checks.push('patient automatically synchronized without reload');
 await patient.reload();await patient.getByText('醫師暫停看診',{exact:false}).first().waitFor({timeout:20000});
 report.checks.push('patient synchronized after reload');
 await patient.setViewportSize({width:390,height:844});
 await patient.screenshot({path:fileURLToPath(new URL(mode+'-mobile.png',output)),fullPage:true});
 assert.ok(await patient.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 report.checks.push('mobile patient has no horizontal overflow');
 report.state={run_id:paused.run_id,state_version:paused.state_version,current_ticket:paused.current_ticket};
} catch(error) {report.errors.push(String(error));process.exitCode=1;}
finally {await browser.close();await fs.writeFile(new URL(mode+'-browser-acceptance.json',output),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));}
