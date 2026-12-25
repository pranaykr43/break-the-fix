# Merge request for CLINIC-7: Double booking allowed for same doctor and time slot

**Status: WAITING FOR HUMAN REVIEW.** Nothing has been merged.

## Root cause
The unique index `uq_confirmed_doctor_slot` in `src/db/schema.sql` erroneously included `patient_id` in the index columns (`ON appointments(doctor_id, scheduled_for, patient_id)`), which allowed multiple different patients to be booked with the same doctor at the same time slot.

## Fix
Updated `src/db/schema.sql` to remove `patient_id` from the unique index `uq_confirmed_doctor_slot` so that it correctly restricts duplicate doctor/time slots (`ON appointments(doctor_id, scheduled_for)`) for confirmed or completed visits.

Files changed: src/db/schema.sql

## Proof, checked by code
- The new test fails on the original code, so the bug was real
- The new test passes with the fix
- All existing tests still pass, and none of them were changed

## Acceptance criteria
- [x] AC1: Booking two patients with the same doctor at the same time slot results in a conflict/error on the second booking
  - Tested booking two patients with the same doctor at the same time slot ('2030-01-07T10:30'), and the second booking threw a ConflictError ("That doctor is already booked for the requested time").
- [x] AC2: The unique index uq_confirmed_doctor_slot in schema.sql correctly restricts duplicate doctor/time slots for confirmed or completed visits
  - Verified via direct database insertion that the unique index uq_confirmed_doctor_slot (on doctor_id, scheduled_for where status in ('confirmed', 'completed')) correctly restricts duplicate doctor/time slots and raises a SQLite constraint violation.

## Review
Fix rounds: 1. Proven attacks that are now fixed: 0.

Reviewer notes, none of them blocking:
- None

## Watcher
Final score: 100

- None

## What changed for customers
The same simple situations on the old and the new code, each starting fresh.

1 of 69 simple situations changed:
- different patients, the same doctor: book 10:30, then 10:30: before ['confirmed', 'confirmed'], now ['confirmed', 'refused']

## Changes
```diff
--- a/src/db/schema.sql
+++ b/src/db/schema.sql
@@ -52,7 +52,7 @@
 CREATE INDEX IF NOT EXISTS idx_appointments_status ON appointments(status, requested_at DESC);
 CREATE INDEX IF NOT EXISTS idx_appointments_doctor ON appointments(doctor_id, scheduled_for);
 CREATE UNIQUE INDEX IF NOT EXISTS uq_confirmed_doctor_slot
-  ON appointments(doctor_id, scheduled_for, patient_id)
+  ON appointments(doctor_id, scheduled_for)
   WHERE doctor_id IS NOT NULL AND scheduled_for IS NOT NULL AND status IN ('confirmed', 'completed');
 
 CREATE TABLE IF NOT EXISTS idempotency_keys (
--- /dev/null
+++ b/test/reproduction.test.js
@@ -0,0 +1,15 @@
+const test = require('node:test');
+const assert = require('node:assert/strict');
+const { createClinic } = require('../lab/clinic');
+
+test('double booking the same doctor at the same time slot is refused', () => {
+  const clinic = createClinic();
+  const visit1 = clinic.request(clinic.patient, 'Cough');
+  const visit2 = clinic.request(clinic.otherPatient, 'Fever');
+
+  clinic.schedule(visit1, '2030-01-07T10:30', clinic.doctor);
+
+  assert.throws(() => {
+    clinic.schedule(visit2, '2030-01-07T10:30', clinic.doctor);
+  });
+});
```
