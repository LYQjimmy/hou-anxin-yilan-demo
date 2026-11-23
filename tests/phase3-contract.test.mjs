import assert from 'node:assert/strict';
import { predictionAvailable, padTicket } from '../lib/phase3-api.ts';

const now = Date.parse('2026-11-07T09:00:00+08:00');
const session = {
  stale: false,
  state_version: 5,
  expires_at: new Date(now + 15000).toISOString(),
};
const patient = {
  status: 'waiting',
  prediction: {
    status: 'valid',
    minutes: 10.5,
    source: 'lightgbm',
    state_version: 5,
  },
};
assert.equal(predictionAvailable(patient, session, false, now), true);
assert.equal(predictionAvailable(patient, session, false, now + 15000), false);
assert.equal(predictionAvailable(patient, session, true, now), false);
assert.equal(
  predictionAvailable(patient, { ...session, stale: true }, false, now),
  false,
);
for (const status of [
  'registered',
  'arrived',
  'called',
  'in_service',
  'completed',
  'cancelled',
  'overdue',
  'left',
  'session_closed',
]) {
  assert.equal(
    predictionAvailable({ ...patient, status }, session, false, now),
    false,
    status,
  );
}
for (const minutes of [null, NaN, Infinity, -1]) {
  assert.equal(
    predictionAvailable(
      { ...patient, prediction: { ...patient.prediction, minutes } },
      session,
      false,
      now,
    ),
    false,
  );
}
assert.equal(
  predictionAvailable(patient, { ...session, state_version: 6 }, false, now),
  false,
);
assert.equal(
  predictionAvailable(
    {
      ...patient,
      prediction: {
        ...patient.prediction,
        status: 'fallback',
        source: 'rules_fallback',
      },
    },
    session,
    false,
    now,
  ),
  true,
);
assert.equal(padTicket(42), '042');
assert.equal(padTicket(null), '—');
console.log(
  'Phase 3: 21 patient freshness, lifecycle and prediction-contract assertions passed',
);
