import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';

import {
  createInitialClinics,
  effectiveQueue,
  estimateForTicket,
  pulseClinic,
  queueRows,
  simulateEvent,
  technicalQueueRows,
  isTicketCalled,
  ticketState,
  ticketPresentation,
} from '../lib/simulation.ts';

const startTime = new Date('2026-09-01T14:30:00+08:00');
const clinics = createInitialClinics();

assert.equal(clinics.length, 8, '應建立 8 個模擬院所情境');
assert.equal(
  clinics.reduce((sum, clinic) => sum + clinic.patients.length, 0),
  112,
  '應建立 112 筆模擬候診資料',
);
assert.ok(
  clinics.every(
    (clinic) =>
      clinic.region === '宜蘭縣' &&
      clinic.serviceTags.length >= 2 &&
      ['基層診所', '地區醫院', '區域醫院'].includes(clinic.kind),
  ),
  '所有院所都應位於宜蘭縣且具類型與服務標籤',
);

const baseClinic = clinics[0];
const trackedTicket = 42;
const basePrediction = estimateForTicket(baseClinic, trackedTicket, startTime);
assert.equal(
  Object.hasOwn(basePrediction, 'reliability'),
  false,
  '預測結果不得顯示未經驗證的可靠度',
);

const pulse5 = pulseClinic(baseClinic, 5).clinic;
const prediction5 = estimateForTicket(
  pulse5,
  trackedTicket,
  new Date(startTime.getTime() + 5_000),
);
assert.ok(
  Math.abs(prediction5.expected - basePrediction.expected) <= 0.2,
  '5 秒無事件更新不應造成數分鐘跳動',
);

let progressingClinic = baseClinic;
let progressingSecond = 0;
let automaticCall;
while (!automaticCall && progressingSecond < 900) {
  const before = estimateForTicket(
    progressingClinic,
    trackedTicket,
    new Date(startTime.getTime() + progressingSecond * 1_000),
  );
  const result = pulseClinic(progressingClinic, 1);
  progressingSecond += 1;
  progressingClinic = result.clinic;
  if (result.message) {
    automaticCall = {
      before,
      after: estimateForTicket(
        progressingClinic,
        trackedTicket,
        new Date(startTime.getTime() + progressingSecond * 1_000),
      ),
    };
  }
}
assert.ok(automaticCall, '模擬時間累積後應自動產生叫號事件');
assert.ok(
  Math.abs(automaticCall.after.expected - automaticCall.before.expected) <= 0.4,
  '自動叫號邊界前後的預估應保持連續',
);

const publicRows = queueRows(baseClinic, startTime);
for (let index = 1; index < publicRows.length; index += 1) {
  assert.ok(
    publicRows[index].prediction.expected >=
      publicRows[index - 1].prediction.expected,
    '隊列後方號碼的等待時間不得短於前方號碼',
  );
}

const nextResult = simulateEvent(baseClinic, 'next');
assert.ok(
  nextResult.clinic.currentNumber > baseClinic.currentNumber,
  '叫下一號應推進目前號碼',
);

const arrivalBefore = effectiveQueue(baseClinic).length;
const arrivalResult = simulateEvent(baseClinic, 'arrival').clinic;
assert.equal(
  effectiveQueue(arrivalResult).length,
  arrivalBefore + 1,
  '完成報到應加入有效隊列',
);

const cancelBefore = effectiveQueue(baseClinic).length;
const cancelResult = simulateEvent(baseClinic, 'cancel').clinic;
assert.equal(
  effectiveQueue(cancelResult).length,
  cancelBefore - 1,
  '取消候診應移出有效隊列',
);
assert.ok(
  technicalQueueRows(cancelResult, startTime).some(
    (patient) => patient.status === 'cancelled',
  ),
  '技術模式仍應保留取消狀態供稽核',
);

const overdueResult = simulateEvent(baseClinic, 'overdue').clinic;
assert.ok(
  overdueResult.patients.some((patient) => patient.status === 'overdue'),
  '過號事件應更新候診狀態',
);

const priorityResult = simulateEvent(baseClinic, 'priority').clinic;
assert.equal(
  effectiveQueue(priorityResult)[0].status,
  'priority',
  '臨時插號應放入有效隊列最前方',
);

const pausedClinic = simulateEvent(baseClinic, 'pause').clinic;
assert.equal(pausedClinic.paused, true, '暫停事件應切換診間狀態');
assert.ok(
  estimateForTicket(pausedClinic, trackedTicket, startTime).expected >
    basePrediction.expected,
  '暫停後應增加等待緩衝',
);
const resumedClinic = simulateEvent(pausedClinic, 'pause').clinic;
assert.equal(resumedClinic.paused, false, '再次操作應恢復看診');
assert.equal(
  estimateForTicket(resumedClinic, trackedTicket, startTime).expected,
  basePrediction.expected,
  '恢復後應移除暫停緩衝',
);

console.log('simulation.test.mjs: 18 assertions passed');

// Freeze the original numeric estimator, separately from the corrected lifecycle.
const golden = JSON.parse(readFileSync(new URL('./fixtures/rules-baseline-v1.json', import.meta.url), 'utf8'));
const source = readFileSync(new URL('../lib/simulation.ts', import.meta.url), 'utf8').replaceAll('\r\n', '\n');
const estimator = source.slice(source.indexOf('export function estimateForTicket('), source.indexOf('export function queueRows('));
assert.equal(createHash('sha256').update(estimator).digest('hex'), golden.estimateFunctionSha256);
for (const { clinicId, ticket, ...expected } of golden.rows) {
  const { low, high, expected: point, effectiveAhead, unreportedAhead } = estimateForTicket(
    clinics.find(c => c.id === clinicId), ticket, startTime);
  assert.deepEqual({ low, high, expected: point, effectiveAhead, unreportedAhead }, expected);
}

let lifecycle = { ...baseClinic, currentNumber: 36, patients: [
  { ticket: 37, status: 'reported' }, { ticket: 38, status: 'reported' },
  { ticket: 39, status: 'reported' }, { ticket: 45, status: 'overdue', recheckedIn: true },
  { ticket: 40, status: 'unreported' }, { ticket: 42, status: 'unreported' },
  { ticket: 41, status: 'unreported' },
] };
for (let i = 0; i < 4; i++) lifecycle = simulateEvent(lifecycle, 'next').clinic;
lifecycle = simulateEvent(lifecycle, 'arrival', 40).clinic;
lifecycle = simulateEvent(lifecycle, 'arrival', 42).clinic;
assert.equal(lifecycle.currentNumber, 45);
assert.equal(isTicketCalled(lifecycle, 40), false, '回補 45 不得誤判尚未叫到的 40');
assert.equal(isTicketCalled(lifecycle, 42), false);
assert.equal(ticketState(lifecycle, 45), 'called');
assert.equal(ticketState(lifecycle, 37), 'completed');
assert.equal(ticketState(lifecycle, 1), 'unknown', '小號碼不能證明已叫號');
assert.equal(ticketPresentation(lifecycle, 1).showEstimate, false);
assert.equal(ticketPresentation(lifecycle, 41).label, '尚未報到');
assert.equal(ticketPresentation(lifecycle, 41).showEstimate, false);

lifecycle = simulateEvent(lifecycle, 'priority').clinic;
const inserted = effectiveQueue(lifecycle)[0].ticket;
lifecycle = simulateEvent(lifecycle, 'next').clinic;
assert.equal(ticketState(lifecycle, inserted), 'called');
assert.equal(isTicketCalled(lifecycle, 40), false, '插入高號碼不應叫完所有低號碼');
lifecycle = simulateEvent(lifecycle, 'overdue', inserted).clinic;
assert.equal(ticketState(lifecycle, inserted), 'overdue');
assert.equal(isTicketCalled(lifecycle, inserted), false, '過號後需要新的叫號');
assert.equal(effectiveQueue(lifecycle).some(p => p.ticket === inserted), false);
assert.equal(ticketPresentation(lifecycle, inserted).showEstimate, false);
lifecycle = simulateEvent(lifecycle, 'recheck', inserted).clinic;
assert.equal(effectiveQueue(lifecycle).some(p => p.ticket === inserted), true);
assert.equal(ticketPresentation(lifecycle, inserted).showEstimate, true);
assert.equal(isTicketCalled(lifecycle, inserted), false);

lifecycle = simulateEvent(lifecycle, 'cancel', 42).clinic;
assert.equal(ticketState(lifecycle, 42), 'cancelled');
assert.equal(isTicketCalled(lifecycle, 42), false);
assert.equal(ticketPresentation(lifecycle, 42).label, '已取消');
lifecycle = simulateEvent(lifecycle, 'arrival', 42).clinic;
assert.equal(ticketState(lifecycle, 42), 'cancelled', '報到不得復活已取消號碼');
lifecycle = simulateEvent(lifecycle, 'arrival', 41).clinic;
assert.equal(ticketState(lifecycle, 41), 'reported');
lifecycle = simulateEvent(lifecycle, 'next').clinic;
assert.equal(ticketState(lifecycle, 40), 'called');
lifecycle = simulateEvent(lifecycle, 'start', 40).clinic;
assert.equal(ticketState(lifecycle, 40), 'in_service');
lifecycle = simulateEvent(lifecycle, 'complete', 40).clinic;
assert.equal(ticketState(lifecycle, 40), 'completed');
assert.equal(ticketPresentation(lifecycle, 40).showEstimate, false);
assert.equal(ticketState(lifecycle, 42), 'cancelled');
assert.equal(effectiveQueue(lifecycle).some(p => p.ticket === 42), false);

const single = { ...baseClinic, patients: [{ ticket: 10, status: 'reported' }], currentNumber: 99 };
const calledSingle = simulateEvent(single, 'next').clinic;
assert.equal(ticketState(calledSingle, 10), 'called');
assert.equal(calledSingle.patients.length, 1, '叫號紀錄不得從記憶體刪除');
const finishedSingle = pulseClinic({ ...calledSingle, serviceElapsedMinutes: 100 }, 5).clinic;
assert.equal(ticketState(finishedSingle, 10), 'completed', '最後一位患者仍能完成看診');
assert.ok(!readFileSync(new URL('../app/page.tsx', import.meta.url), 'utf8').includes('trackedTicket <= selectedClinic.currentNumber'));
console.log('Phase 1: estimator source hash, 24 golden predictions and lifecycle regressions passed');
