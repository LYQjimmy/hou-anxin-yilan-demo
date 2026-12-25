import { createRequire } from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PACKAGE || 'playwright');
const folder = fileURLToPath(new URL('../../outputs/release-20261206/', import.meta.url));

const base = 'https://hou-anxin-yilan-demo.jimmy484002.chatgpt.site';
const api = base+'/api';
const report = {data_origin:'synthetic', checked_at:new Date().toISOString(), url:base, checks:[], changes:[], errors:[]};
const browser = await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true});
const contexts = [];
const pages = [];
async function page() {
  const context = await browser.newContext({viewport:{width:1440,height:1000},locale:'zh-TW',timezoneId:'Asia/Taipei',acceptDownloads:true});
  contexts.push(context);
  const p = await context.newPage(); pages.push(p);
  p.setDefaultTimeout(20000);
  p.on('pageerror',e=>report.errors.push(e.message));
  return p;
}
async function check(label, work) {
  await work(); report.checks.push({label,passed:true}); console.log('PASS '+label);
}
async function state(id) { const response = await contexts[0].request.get(`${api}/sessions/${id}`); assert.equal(response.status(),200); return response.json(); }
async function waitState(id, predicate) {
  for (let i=0;i<60;i++) { const s = await state(id); if(predicate(s)) return s; await new Promise(r=>setTimeout(r,200)); }
  throw new Error('State condition timed out');
}
async function login(p) { await p.getByRole('navigation',{name:'展示介面'}).waitFor(); }
async function mutate(p, action, work) {
  const response = p.waitForResponse(r=>r.request().method()==='POST' && r.url().includes(action));
  await work(); const r=await response;
  assert.equal(r.status(),200,await r.text());
  return r.json();
}
const query = id => `?clinic=green-field&session=${encodeURIComponent(id)}`;
async function fresh(p, version) { await p.getByText(`狀態版本 ${version}`,{exact:true}).waitFor(); }
async function inject(p, kind, fill) {
  await p.getByLabel('事件類型',{exact:true}).selectOption(kind);
  if (fill) await fill();
  return mutate(p,'/events',async()=> {
    await p.getByRole('button',{name:'注入事件',exact:true}).click();
    if(['close','change_doctor'].includes(kind)) await p.getByRole('button',{name:'確認注入事件',exact:true}).click();
  });
}
async function noOverflow(p,label) {
  const dimensions = await p.evaluate(()=>({width:innerWidth,content:document.documentElement.scrollWidth}));
  assert.ok(dimensions.content<=dimensions.width+1,`${label}: page overflow ${JSON.stringify(dimensions)}`);
}
try {
  const patient=await page(), hospital=await page(), simulation=await page();
  await simulation.goto(base+'/simulation'); await login(simulation,'simulation');
  const id='demo-green-field'; report.session_id=id;
  const otherBefore=await state('demo-peace-united');
  await mutate(simulation,'/control',async()=>{
    await simulation.getByRole('button',{name:'重新開始',exact:true}).click();
    await simulation.getByRole('button',{name:'確認重新開始此場次',exact:true}).click();
  });
  const otherAfter=await state('demo-peace-united');
  assert.equal(otherAfter.run_id,otherBefore.run_id); assert.equal(otherAfter.state_version,otherBefore.state_version);
  report.checks.push({label:'重設指定場次不影響其他場次',passed:true});
  await fresh(simulation,(await state(id)).state_version);
  await patient.goto(base+'/'+query(id));
  await hospital.goto(base+'/hospital'+query(id)); await login(hospital,'hospital');
  await check('公開三個路由、患者查號與受限展示授權', async()=> {
    await patient.getByLabel('掛號號碼',{exact:true}).fill('042');
    await patient.getByRole('button',{name:'查看候診預估時間'}).click();
    await patient.getByTestId('patient-wait').waitFor();
    await hospital.getByRole('heading',{name:'候安心｜醫院門診管理系統',exact:true}).waitFor();
    await simulation.getByRole('heading',{name:'候安心｜智慧門診模擬控制中心',exact:true}).waitFor();
    assert.equal(await patient.getByRole('navigation',{name:'展示介面'}).getByRole('link',{name:'醫院管理',exact:true}).getAttribute('href'),'/hospital'+query(id));
    const initial=await state(id); assert.equal(initial.patients.find(p=>p.ticket===42).prediction.source,'lightgbm');
    report.changes.push({action:'initial',version:initial.state_version,patient42:initial.patients.find(p=>p.ticket===42).prediction});
  });
  await check('報到與叫號實際寫入，患者端輪詢同步', async()=> {
    await mutate(hospital,'/commands',()=>hospital.getByTestId('patient-43').getByRole('button',{name:'報到',exact:true}).click());
    let s=await state(id); await fresh(hospital,s.state_version);
    await mutate(hospital,'/commands',()=>hospital.getByRole('button',{name:'叫下一號',exact:true}).click());
    await patient.getByTestId('current-ticket').filter({hasText:'037'}).waitFor();
    s=await state(id); assert.equal(s.current_ticket,37); assert.equal(s.patients.find(p=>p.ticket===37).status,'called');
    await fresh(simulation,s.state_version);
    report.changes.push({action:'call_next',version:s.state_version,patient42:s.patients.find(p=>p.ticket===42).prediction});
  });
  await check('暫停事件重新推論，三端呈現同一筆前後預測', async()=> {
    const result=await inject(simulation,'pause');
    const s=await waitState(id,s=>s.paused&&s.state_version===result.state_version);
    await fresh(simulation,s.state_version); await fresh(hospital,s.state_version);
    const p=s.patients.find(p=>p.ticket===42).prediction;
    await simulation.getByTestId('prediction-after').filter({hasText:p.minutes.toFixed(1)}).waitFor();
    assert.match(await simulation.getByTestId('prediction-before').innerText(),new RegExp(p.previous_minutes.toFixed(1).replace('.','\\.')));
    await patient.getByTestId('patient-wait').filter({hasText:p.minutes.toFixed(1)}).waitFor();
    report.changes.push({action:'doctor_pause',version:s.state_version,patient42:p});
    for (const p of [patient,hospital,simulation]) await p.evaluate(()=>window.scrollTo(0,0));
    await patient.screenshot({path:path.join(folder,'patient-desktop.png')});
    await hospital.screenshot({path:path.join(folder,'hospital-desktop.png')});
    await simulation.screenshot({path:path.join(folder,'simulation-desktop.png')});
    await simulation.getByTestId('prediction-after').locator('xpath=ancestor::section[1]').screenshot({path:path.join(folder,'prediction-change.png')});
    await hospital.getByTestId('patient-37').locator('xpath=ancestor::section[1]').screenshot({path:path.join(folder,'hospital-queue.png')});
  });
  await check('過號、回補與優先插號遵守同一隊列', async()=> {
    const r=await inject(simulation,'resume'); await fresh(hospital,r.state_version);
    await mutate(hospital,'/commands',async()=>{
      await hospital.getByTestId('patient-37').getByRole('button',{name:'登記過號'}).click();
      await hospital.getByRole('button',{name:'確認操作',exact:true}).click();
    });
    let s=await state(id); await fresh(hospital,s.state_version);
    await mutate(hospital,'/commands',()=>hospital.getByTestId('patient-37').getByRole('button',{name:'過號回補'}).click());
    s=await state(id); const returned=s.patients.find(p=>p.ticket===37);
    assert.equal(returned.status,'waiting'); assert.equal(returned.prediction.previous_minutes,null);
    await fresh(simulation,s.state_version);
    await inject(simulation,'priority',()=>simulation.getByLabel('指定患者',{exact:true}).selectOption(returned.encounter_id));
    s=await state(id); assert.equal(s.queue[0].ticket,37); await fresh(hospital,s.state_version);
  });
  await check('開始與結束看診使用已推進的模擬時間', async()=> {
    await mutate(hospital,'/commands',()=>hospital.getByRole('button',{name:'叫下一號',exact:true}).click());
    let s=await state(id); await fresh(hospital,s.state_version);
    await mutate(hospital,'/commands',()=>hospital.getByTestId('patient-37').getByRole('button',{name:'開始看診'}).click());
    s=await state(id); await fresh(simulation,s.state_version);
    await simulation.getByLabel('單步秒數',{exact:true}).fill('1');
    const step=await mutate(simulation,'/control',()=>simulation.getByRole('button',{name:'單步推進',exact:true}).click());
    await fresh(hospital,step.state_version);
    await mutate(hospital,'/commands',async()=> {
      await hospital.getByTestId('patient-37').getByRole('button',{name:'結束看診'}).click();
      await hospital.getByRole('button',{name:'確認操作',exact:true}).click();
    });
    s=await state(id); assert.equal(s.patients.find(p=>p.ticket===37).status,'completed'); await fresh(simulation,s.state_version);
  });
  await check('大量報到、取消確認與已完成狀態互不混淆', async()=> {
    const r=await inject(simulation,'mass_check_in'); await fresh(hospital,r.state_version);
    await mutate(hospital,'/commands',async()=>{
      await hospital.getByTestId('patient-44').getByRole('button',{name:'取消候診'}).click();
      await hospital.getByRole('button',{name:'返回隊列',exact:true}).click();
      assert.notEqual((await state(id)).patients.find(p=>p.ticket===44).status,'cancelled');
      await hospital.getByTestId('patient-44').getByRole('button',{name:'取消候診'}).click();
      await hospital.getByRole('button',{name:'確認操作',exact:true}).click();
    });
    const s=await state(id); assert.equal(s.patients.find(p=>p.ticket===44).status,'cancelled'); assert.equal(s.patients.find(p=>p.ticket===37).status,'completed'); await fresh(simulation,s.state_version);
  });
  await check('傳輸延遲隱藏過期預測，收件後恢復', async()=> {
    await inject(simulation,'transmission_delay',()=>simulation.getByLabel('傳輸延遲秒數',{exact:true}).fill('30'));
    await patient.getByTestId('patient-state').filter({hasText:'資料同步中'}).waitFor();
    assert.equal(await patient.getByTestId('patient-wait').count(),0);
    await simulation.getByLabel('單步秒數',{exact:true}).fill('60');
    let r=await mutate(simulation,'/control',()=>simulation.getByRole('button',{name:'單步推進',exact:true}).click()); await fresh(simulation,r.state_version);
    await inject(simulation,'transmission_delay',()=>simulation.getByLabel('傳輸延遲秒數',{exact:true}).fill('0'));
    await patient.getByTestId('patient-wait').waitFor();
  });
  await check('完整觀測才計算誤差，匯出與事件重播可操作', async()=> {
    const s=await state(id); await fresh(simulation,s.state_version);
    await simulation.getByRole('button',{name:'驗證事件重播',exact:true}).click();
    await simulation.getByRole('status').filter({hasText:/重播 \d+ 個事件/}).waitFor();
    const download=simulation.waitForEvent('download'); await simulation.getByRole('button',{name:'匯出實驗資料',exact:true}).click();
    const d=await download; const output=path.join(folder,'browser-run-export.json'); await d.saveAs(output);
    const exported=JSON.parse(await fs.readFile(output,'utf8'));
    assert.equal(exported.data_origin,'synthetic'); assert.equal(exported.schema_version,'public-observed-v1'); assert.ok(!('session' in exported)); assert.ok(exported.events.every(e=>e.received));
    assert.ok(exported.analysis.observed_snapshots>0);
    assert.ok(exported.analysis.history.some(p=>p.outcome_status==='pending'));
    for (const row of exported.analysis.history.filter(p=>p.outcome_status!=='observed')) assert.equal(row.actual_wait_minutes,null);
    report.analysis=exported.analysis;
  });

  await check('模擬倍速、啟動、暫停及繼續由後端推進',async()=>{
    for(const speed of [5,10,1]) {
      const r=await mutate(simulation,'/control',()=>simulation.getByRole('button',{name:`${speed} 倍速度`,exact:true}).click());
      await fresh(simulation,r.state_version); assert.equal((await state(id)).speed,speed);
    }
    const before=(await state(id)).simulation_time;
    await mutate(simulation,'/control',()=>simulation.getByRole('button',{name:'啟動自動模擬',exact:true}).click());
    await waitState(id,s=>s.simulation_time!==before);
    await mutate(simulation,'/control',()=>simulation.getByRole('button',{name:'暫停模擬',exact:true}).click());
    await mutate(simulation,'/control',()=>simulation.getByRole('button',{name:'恢復模擬',exact:true}).click());
    await mutate(simulation,'/control',()=>simulation.getByRole('button',{name:'暫停模擬',exact:true}).click());
  });
  await check('三端手機版與重新整理維持資料',async()=>{
    const before=await state(id);
    for(const [label,p] of [['patient',patient],['hospital',hospital],['simulation',simulation]]) {
      await p.setViewportSize({width:390,height:844});await p.reload();
      await p.getByRole('navigation',{name:'展示介面'}).waitFor();
      await noOverflow(p,label); await p.screenshot({path:path.join(folder,label+'-mobile.png'),fullPage:true});
    }
    const after=await state(id);assert.equal(after.run_id,before.run_id);assert.equal(after.state_version,before.state_version);
  });
  report.final_state=await state(id);
} catch(error) { report.errors.push(String(error));process.exitCode=1; }
finally {for(const context of contexts) await context.close();await browser.close();await fs.writeFile(path.join(folder,'public-functional.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({checks:report.checks,changes:report.changes,errors:report.errors},null,2));}
