# CLINIC-7: Double booking allowed for same doctor and time slot

**Type:** Bug

## Problem
Double booking allowed for same doctor and time slot

## Input case
Booking Asha Verma and Rohan Das with Dr Meera Rao on Monday at 10:30.

## What happens now
The application allows double booking the same doctor at the same time when two administrators book simultaneously or consecutively because the domain check and transaction isolation do not prevent race conditions or unique constraint violation handling correctly without exclusive table/row locks or proper unique constraint caught handling in SQLite.

## Correct behaviour
The database and service must refuse the second booking when the same doctor is already booked for a confirmed or completed visit at that start time.

Business rules: R1

## Acceptance criteria
- AC1: Booking two patients with the same doctor at the same time slot results in a conflict/error on the second booking
- AC2: The unique index uq_confirmed_doctor_slot in schema.sql correctly restricts duplicate doctor/time slots for confirmed or completed visits

## Test that shows the bug
```
const test = require('node:test');
const assert = require('node:assert/strict');
const { createClinic } = require('../lab/clinic');

test('double booking the same doctor at the same time slot is refused', () => {
  const clinic = createClinic();
  const visit1 = clinic.request(clinic.patient, 'Cough');
  const visit2 = clinic.request(clinic.otherPatient, 'Fever');

  clinic.schedule(visit1, '2030-01-07T10:30', clinic.doctor);

  assert.throws(() => {
    clinic.schedule(visit2, '2030-01-07T10:30', clinic.doctor);
  });
});
```
