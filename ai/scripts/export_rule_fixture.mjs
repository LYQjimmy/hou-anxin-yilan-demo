// Read the original website; write only a new private AI fixture.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { pathToFileURL } from 'node:url';
const [website, output] = process.argv.slice(2);
if (!website || !output) throw new Error('Usage: website-directory new-fixture-path');
const modulePath = path.join(website, 'lib/simulation.ts');
const source = fs.readFileSync(modulePath, 'utf8').replaceAll('\r\n', '\n');
const body = source.slice(source.indexOf('export function estimateForTicket('), source.indexOf('export function queueRows('));
const hash = crypto.createHash('sha256').update(body).digest('hex');
const golden = JSON.parse(fs.readFileSync(path.join(website, 'tests/fixtures/rules-baseline-v1.json'), 'utf8'));
if (hash !== golden.estimateFunctionSha256) throw new Error('Frozen baseline has changed');
const { createInitialClinics, estimateForTicket } = await import(pathToFileURL(modulePath));
const clinics = createInitialClinics();
const numeric = ({ low, high, expected, effectiveAhead, unreportedAhead }) => ({ low, high, expected, effectiveAhead, unreportedAhead });
const reference = new Date('2026-11-06T09:00:00+08:00');
const rows = golden.rows.map(row => {
  const clinic = clinics.find(c => c.id === row.clinicId);
  const expected = numeric(estimateForTicket(clinic, row.ticket, reference));
  if (Object.keys(expected).some(key => expected[key] !== row[key])) throw new Error('Golden mismatch');
  return { clinic, ticket: row.ticket, expected, kind: 'original-24' };
});
for (const status of ['reported', 'unreported', 'overdue', 'priority', 'cancelled', 'called', 'in_service', 'completed']) {
  for (const paused of [false, true]) {
    const clinic = structuredClone(clinics[0]);
    clinic.paused = paused;
    clinic.patients[0].status = status;
    clinic.patients[0].recheckedIn = !paused;
    const ticket = clinic.patients[0].ticket;
    rows.push({ clinic, ticket, expected: numeric(estimateForTicket(clinic, ticket, reference)), kind: 'boundary' });
  }
}
fs.mkdirSync(path.dirname(output), { recursive: true });
fs.writeFileSync(output, JSON.stringify({ estimateFunctionSha256: hash, rows }, null, 2), { flag: 'wx' });
console.log(`Verified and exported ${golden.rows.length} original + ${rows.length - golden.rows.length} boundary cases`);
