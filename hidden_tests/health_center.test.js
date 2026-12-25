// Hidden checks for the health center, covering its rules. No agent may ever see this file.
const test = require('node:test');
const assert = require('node:assert/strict');
const { createClinic } = require('../lab/clinic');

const at = (time) => `2030-01-07T${time}`;
const status = (clinic, visit) => clinic.appointments.getAppointment(clinic.db, visit.id).status;
const rejected = (expected) => (error) => error.statusCode === expected;

test('R1: the second booking for one doctor and time is refused, and nothing is changed', () => {
  for (const second of ['patient', 'otherPatient']) {
    const clinic = createClinic();
    const [a, b] = [clinic.request(), clinic.request(clinic[second])];
    clinic.schedule(a, at('10:30'));
    assert.throws(() => clinic.schedule(b, at('10:30')), rejected(409));
    assert.equal(status(clinic, b), 'requested');
    clinic.schedule(b, at('10:45'));
  }
});

test('R1: another doctor can have the same time', () => {
  const clinic = createClinic();
  clinic.schedule(clinic.request(), at('10:30'));
  clinic.schedule(clinic.request(clinic.otherPatient), at('10:30'), clinic.otherDoctor);
});

test('R1: a completed visit still holds its time', () => {
  const clinic = createClinic();
  const visit = clinic.request();
  clinic.schedule(visit, at('10:30'));
  clinic.appointments.completeAppointment(clinic.doctor, visit.id, {});
  assert.throws(() => clinic.schedule(clinic.request(clinic.otherPatient), at('10:30')), rejected(409));
});

test('R1: the database itself refuses two visits at one time', () => {
  for (const second of ['patient', 'otherPatient']) {
    const clinic = createClinic();
    const [a, b] = [clinic.request(), clinic.request(clinic[second])];
    clinic.schedule(a, at('10:30'));
    const copy = clinic.db.prepare(`
      UPDATE appointments SET status = 'confirmed',
        doctor_id = (SELECT doctor_id FROM appointments WHERE id = ?),
        scheduled_for = (SELECT scheduled_for FROM appointments WHERE id = ?)
      WHERE id = ?`);
    assert.throws(() => copy.run(a.id, a.id, b.id), /UNIQUE|constraint/i);
  }
});

test('R2: a cancelled time can be given to someone else', () => {
  const clinic = createClinic();
  for (let round = 0; round < 3; round += 1) {
    const visit = clinic.request();
    clinic.schedule(visit, at('10:30'));
    clinic.cancel(visit);
  }
  clinic.schedule(clinic.request(clinic.otherPatient), at('10:30'));
});

test('R3: the slip shows exactly the time that was typed', () => {
  for (const day of ['2030-01-07', '2030-07-01', '2032-03-01']) {
    for (const time of ['09:00', '10:30', '13:15', '16:45']) {
      const clinic = createClinic();
      const visit = clinic.request();
      clinic.schedule(visit, `${day}T${time}`);
      assert.equal(clinic.timeOnSlip(visit), `${day} ${time}`);
    }
  }
});

test('R3: times are stored as the right moment, and offsets keep their meaning', () => {
  for (const typed of [at('10:30'), '2030-01-07T05:00:00Z', '2030-01-07T06:00:00+01:00']) {
    const clinic = createClinic();
    const visit = clinic.schedule(clinic.request(), typed);
    assert.equal(visit.scheduledFor, '2030-01-07T05:00:00.000Z');
  }
});

test('R3: other time zones work too, and times that do not exist are refused', () => {
  const { parseScheduleInput } = require('../src/domain/clinic-time');
  assert.equal(parseScheduleInput('2030-01-07T10:30', 'Asia/Kathmandu').toISOString(), '2030-01-07T04:45:00.000Z');
  assert.equal(parseScheduleInput('2030-07-01T10:30', 'America/New_York').toISOString(), '2030-07-01T14:30:00.000Z');
  assert.equal(parseScheduleInput('2030-01-07T10:30', 'America/New_York').toISOString(), '2030-01-07T15:30:00.000Z');
  assert.throws(() => parseScheduleInput('2030-03-10T02:30', 'America/New_York'));
});

test('R3: slips are right in every time zone', () => {
  const { clinicDateParts } = require('../src/domain/clinic-time');
  const time = (moment, zone) => clinicDateParts(moment, zone).time;
  assert.equal(time('2030-01-07T04:45:00Z', 'Asia/Kathmandu'), '10:30');
  assert.equal(time('2030-07-01T14:30:00Z', 'America/New_York'), '10:30');
  assert.equal(time('2030-01-07T15:30:00Z', 'America/New_York'), '10:30');
  assert.equal(clinicDateParts('2030-01-06T20:00:00Z', 'Asia/Kolkata').weekday, 'Monday');
});

test('R4: times off the slot, outside hours or on days off are refused', () => {
  for (const time of [at('08:45'), at('10:37'), at('17:00'), at('20:00'), '2030-01-12T10:30', 'tomorrow']) {
    const clinic = createClinic();
    const visit = clinic.request();
    assert.throws(() => clinic.schedule(visit, time), rejected(400), time);
    assert.equal(status(clinic, visit), 'requested');
  }
});

test('R5: only the patient or an administrator can cancel', () => {
  for (const booked of [false, true]) {
    for (const [who, allowed] of [['patient', true], ['admin', true], ['otherPatient', false], ['doctor', false], ['otherDoctor', false]]) {
      const clinic = createClinic();
      const visit = clinic.request();
      if (booked) clinic.schedule(visit, at('10:30'));
      const before = status(clinic, visit);
      if (allowed) clinic.cancel(visit, clinic[who]);
      else assert.throws(() => clinic.cancel(visit, clinic[who]), rejected(403), who);
      assert.equal(status(clinic, visit), allowed ? 'cancelled' : before, who);
    }
  }
});

test('R5: only the assigned doctor can complete a visit', () => {
  const clinic = createClinic();
  const visit = clinic.request();
  clinic.schedule(visit, at('10:30'));
  for (const who of ['otherDoctor', 'patient', 'otherPatient']) {
    assert.throws(() => clinic.appointments.completeAppointment(clinic[who], visit.id, {}), rejected(403));
  }
  clinic.appointments.completeAppointment(clinic.doctor, visit.id, {});
});

test('R6: a slow but working service gets each notification once', async () => {
  for (const sendingMs of [0, 50, 2_000, 15_000]) {
    const clinic = createClinic();
    clinic.request();
    clinic.request(clinic.otherPatient);
    const sent = await clinic.sendNotifications({ sendingMs });
    assert.equal(sent.length, 2);
    assert.equal(new Set(sent).size, 2);
    assert.ok(clinic.appointments.listOutbox().every((event) => event.status === 'delivered'));
  }
});

test('R6: nobody takes a notification that is being sent', async () => {
  const clinic = createClinic();
  clinic.request();
  const start = Date.now() + 1_000;
  let taken = null;
  await clinic.appointments.processOutboxOnce({
    now: () => start,
    adapter: async () => {
      taken = await clinic.appointments.processOutboxOnce({ now: () => start + 10_000, adapter: async () => {} });
    },
  });
  assert.equal(taken, null);
});

test('R7: a crashed worker is replaced after 30 seconds, not before', async () => {
  const clinic = createClinic();
  clinic.request();
  const start = Date.now() + 1_000;
  clinic.appointments.processOutboxOnce({ now: () => start, adapter: () => new Promise(() => {}) });
  const later = (ms) => clinic.appointments.processOutboxOnce({ now: () => start + ms, adapter: async () => {} });
  assert.equal(await later(29_000), null);
  assert.equal((await later(31_000))?.status, 'delivered');
});

test('R7: failed sending is tried five times with growing delays', async () => {
  const clinic = createClinic();
  clinic.request();
  let clock = Date.now() + 1_000;
  const tries = [];
  for (let second = 0; second < 60; second += 1) {
    await clinic.appointments.processOutboxOnce({
      now: () => clock,
      adapter: async () => { tries.push(second); throw new Error('no network'); },
    });
    clock += 1_000;
  }
  assert.deepEqual(tries, [0, 1, 3, 7, 15]);
  assert.equal(clinic.appointments.listOutbox()[0].status, 'dead');
});

test('R8: pressing Submit twice makes one appointment', () => {
  const clinic = createClinic();
  const form = { phone: '9000000000', age: 21, symptoms: 'Fever', daysWithSymptoms: 1 };
  const send = (input) => clinic.appointments.createAppointment(clinic.patient, input, 'same-key');
  assert.equal(send(form).appointment.id, send(form).appointment.id);
  assert.throws(() => send({ ...form, age: 22 }), rejected(409));
  assert.equal(clinic.appointments.countAppointments(), 1);
});

test('R9: notifications hold no medical or contact details', () => {
  const clinic = createClinic();
  const visit = clinic.request(clinic.patient, 'A very private rash');
  clinic.schedule(visit, at('10:30'));
  clinic.appointments.completeAppointment(clinic.doctor, visit.id, { advice: 'Secret advice' });
  const text = JSON.stringify(clinic.db.prepare('SELECT payload_json FROM outbox_events').all());
  assert.doesNotMatch(text, /rash|9000000000|Secret advice/);
});
