import assert from 'node:assert/strict';
import test from 'node:test';
import {
  hospitalActions,
  predictionComparison,
  eventBlockedReason,
  eventResult,
  eventTarget,
  pauseSimulation,
} from '../lib/phase3-api.ts';

const now = Date.parse('2026-11-20T09:00:00+08:00');
const session = {
  closed: false,
  opened: true,
  paused: false,
  stale: false,
  active_ticket: null,
  state_version: 6,
  expires_at: new Date(now + 15000).toISOString(),
};
const patient = {
  encounter_id: 'encounter-042',
  ticket: 42,
  status: 'waiting',
  prediction: {
    status: 'valid',
    source: 'lightgbm',
    state_version: 6,
    minutes: 12,
    previous_minutes: 10,
    delta_minutes: 2,
    previous_state_version: 5,
  },
};

test('有效比較必須來自相符狀態版本且數值一致', () => {
  assert.deepEqual(predictionComparison(patient, session, false, now), {
    current: 12,
    previous: 10,
    delta: 2,
  });
  for (const patch of [
    { delta_minutes: 5 },
    { previous_minutes: NaN },
    { previous_state_version: 7 },
    { previous_state_version: null },
  ]) {
    const value = predictionComparison(
      { ...patient, prediction: { ...patient.prediction, ...patch } },
      session,
      false,
      now,
    );
    assert.equal(value.previous, null);
    assert.equal(value.delta, null);
  }
});

test('暫停時鐘取得最新版本，但不跨重設後的執行紀錄操作', async () => {
  const oldFetch = globalThis.fetch;
  const original = {
    ...session,
    session_id: 'session-a',
    run_id: 'run-a',
    control_status: 'running',
  };
  const requests = [];
  let latest = { ...original, state_version: 9 };
  globalThis.fetch = async (url, options) => {
    requests.push({ url, options });
    return Response.json(
      options?.method === 'POST' ? { state_version: 10 } : latest,
    );
  };
  try {
    await pauseSimulation(original);
    assert.equal(requests.length, 2);
    const write = JSON.parse(requests[1].options.body);
    assert.equal(write.expected_version, 9);
    assert.equal(write.expected_run_id, 'run-a');
    assert.equal(write.operation, 'pause');
    assert.equal(requests[1].options.credentials, 'include');
    assert.ok(write.command_id);
    for (const replacement of [
      { ...latest, run_id: 'reset-run' },
      { ...latest, control_status: 'paused' },
    ]) {
      latest = replacement;
      requests.length = 0;
      await assert.rejects(pauseSimulation(original), {
        code: 'STALE_REVISION',
      });
      assert.equal(requests.length, 1, '狀態不符時不得寫入');
    }
  } finally {
    globalThis.fetch = oldFetch;
  }
});
test('斷線、資料過期、取消或完成不顯示有效比較', () => {
  assert.equal(predictionComparison(patient, session, true, now), null);
  assert.equal(
    predictionComparison(patient, session, false, now + 15000),
    null,
  );
  assert.equal(
    predictionComparison(patient, { ...session, stale: true }, false, now),
    null,
  );
  for (const status of [
    'called',
    'in_service',
    'completed',
    'cancelled',
    'overdue',
    'registered',
  ]) {
    assert.equal(
      predictionComparison({ ...patient, status }, session, false, now),
      null,
    );
  }
});
test('隊列操作依明確狀態判斷，終止與暫停有一致限制', () => {
  for (const status of ['completed', 'cancelled', 'left', 'session_closed'])
    assert.deepEqual(hospitalActions({ ...patient, status }, session), []);
  assert.deepEqual(hospitalActions(patient, { ...session, closed: true }), []);
  const called = { ...patient, ticket: 1, status: 'called' };
  assert.ok(
    hospitalActions(called, session).some(
      (a) => a.operation === 'start_service',
    ),
  );
  assert.ok(
    !hospitalActions(called, { ...session, paused: true }).some(
      (a) => a.operation === 'start_service',
    ),
  );
  assert.ok(
    hospitalActions(patient, session).find((a) => a.operation === 'cancel')
      .confirm,
  );
  assert.ok(
    hospitalActions({ ...patient, status: 'overdue' }, session).some(
      (a) => a.operation === 'recheck_in',
    ),
  );
});
test('事件資料有收件缺口時不誤標套用結果', () => {
  const event = {
    received: false,
    encounter_id: 'encounter-042',
    event_payload: { patient: { ticket: 42, status: 'completed' } },
  };
  assert.match(eventResult(event), /尚未套用/);
  assert.equal(eventTarget(event, [patient]), '掛號 042');
  assert.equal(eventResult({ ...event, received: true }), '已完成看診');
});
test('事件表單只開放符合門診狀態的操作', () => {
  assert.match(eventBlockedReason('delay_open', session), /已開診/);
  assert.match(
    eventBlockedReason('pause', { ...session, paused: true }),
    /已暫停/,
  );
  assert.match(
    eventBlockedReason('change_doctor', { ...session, active_ticket: 37 }),
    /空閒/,
  );
  assert.match(
    eventBlockedReason('priority', { ...session, stale: true }),
    /同步/,
  );
  assert.equal(
    eventBlockedReason('transmission_delay', { ...session, stale: true }),
    '',
  );
});
