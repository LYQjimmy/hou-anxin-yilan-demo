import assert from 'node:assert/strict';

import {
  createInitialClinics,
  effectiveQueue,
  estimateForTicket,
  pulseClinic,
  queueRows,
  simulateEvent,
  technicalQueueRows,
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
