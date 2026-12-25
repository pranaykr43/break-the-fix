const test = require('node:test');
const assert = require('node:assert/strict');
const { createClinic } = require('../lab/clinic');

test('a patient can request a visit', () => {
  const clinic = createClinic();
  assert.equal(clinic.request().status, 'requested');
});

test('the desk can schedule a requested visit', () => {
  const clinic = createClinic();
  const visit = clinic.schedule(clinic.request(), '2030-01-07T11:00');
  assert.equal(visit.status, 'confirmed');
});

test('a visit outside working hours is refused', () => {
  const clinic = createClinic();
  assert.throws(() => clinic.schedule(clinic.request(), '2030-01-07T20:00'));
});

test('a patient can cancel their own visit', () => {
  const clinic = createClinic();
  const visit = clinic.request();
  assert.equal(clinic.cancel(visit).status, 'cancelled');
});

test('a doctor can complete a visit', () => {
  const clinic = createClinic();
  const visit = clinic.schedule(clinic.request(), '2030-01-07T11:00');
  const done = clinic.appointments.completeAppointment(clinic.doctor, visit.id, { advice: 'Rest' });
  assert.equal(done.prescription.advice, 'Rest');
});
