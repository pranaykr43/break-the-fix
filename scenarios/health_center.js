// Walk through the clinic like many simple visitors, and print what each one gets.
// The pipeline runs this on the original app and on the fixed app, then compares the two.
// Every situation starts with a new clinic.
const { createClinic } = require('./lab/clinic');

const results = {};

function attempt(action) {
  try {
    return action();
  } catch (error) {
    return error.statusCode ? 'refused' : `crashed: ${error.code || error.name}`;
  }
}

async function situation(name, action) {
  const clinic = createClinic();
  try {
    results[name] = await action(clinic);
  } catch (error) {
    results[name] = error.statusCode ? 'refused' : `crashed: ${error.code || error.name}`;
  }
  clinic.close();
}

const statusOf = (clinic, visit) => clinic.appointments.getAppointment(clinic.db, visit.id).status;

async function main() {
  for (const day of ['2030-01-07', '2030-01-11', '2030-01-12', '2030-07-01']) {
    for (const time of ['08:45', '09:00', '10:30', '10:37', '13:15', '16:45', '17:00']) {
      await situation(`book ${day} ${time}`, (c) => {
        const visit = c.request();
        c.schedule(visit, `${day}T${time}`);
        return c.timeOnSlip(visit);
      });
    }
  }
  for (const time of ['2030-01-07T05:00:00Z', '2030-01-07T10:30+05:30', '2030-01-07T06:00:00+01:00']) {
    await situation(`book ${time}`, (c) => {
      const visit = c.request();
      c.schedule(visit, time);
      return c.timeOnSlip(visit);
    });
  }

  for (const [people, secondPerson] of [['different patients', 'otherPatient'], ['the same patient', 'patient']]) {
    for (const [which, secondDoctor] of [['the same doctor', 'doctor'], ['another doctor', 'otherDoctor']]) {
      for (const secondTime of ['10:30', '10:45']) {
        await situation(`${people}, ${which}: book 10:30, then ${secondTime}`, (c) => {
          const [first, second] = [c.request(), c.request(c[secondPerson])];
          c.schedule(first, '2030-01-07T10:30');
          const answer = attempt(() => c.schedule(second, `2030-01-07T${secondTime}`, c[secondDoctor]).status);
          return [statusOf(c, first), answer];
        });
      }
    }
  }
  await situation('book 10:30, cancel it, book 10:30 for someone else', (c) => {
    const [first, second] = [c.request(), c.request(c.otherPatient)];
    c.schedule(first, '2030-01-07T10:30');
    c.cancel(first);
    return attempt(() => c.schedule(second, '2030-01-07T10:30').status);
  });

  for (const who of ['patient', 'otherPatient', 'admin', 'doctor', 'otherDoctor']) {
    for (const booked of [false, true]) {
      const state = booked ? 'scheduled' : 'requested';
      await situation(`${who} cancels the ${state} visit of patient`, (c) => {
        const visit = c.request();
        if (booked) c.schedule(visit, '2030-01-07T10:30');
        return [attempt(() => c.cancel(visit, c[who]).status), statusOf(c, visit)];
      });
      await situation(`${who} completes the ${state} visit of patient`, (c) => {
        const visit = c.request();
        if (booked) c.schedule(visit, '2030-01-07T10:30');
        const answer = attempt(() => c.appointments.completeAppointment(c[who], visit.id, { advice: 'Rest' }).status);
        return [answer, statusOf(c, visit)];
      });
    }
  }

  for (const sendingMs of [0, 10, 100, 2_000, 20_000, 40_000]) {
    await situation(`send one notification when sending takes ${sendingMs / 1000} s`, async (c) => {
      c.request();
      const sent = await c.sendNotifications({ sendingMs });
      const [event] = c.appointments.listOutbox();
      return `sent ${sent.length} times, marked ${event.status}`;
    });
  }
  await situation('sending always fails', async (c) => {
    c.request();
    let clock = Date.now() + 1_000;
    const times = [];
    for (let i = 0; i < 40; i += 1) {
      await c.appointments.processOutboxOnce({
        now: () => clock,
        adapter: async () => { times.push(i); throw new Error('no network'); },
      });
      clock += 1_000;
    }
    return `tried at seconds ${times.join(', ')}, then ${c.appointments.listOutbox()[0].status}`;
  });
  await situation('what a notification contains', (c) => {
    c.schedule(c.request(), '2030-01-07T10:30');
    const rows = c.db.prepare('SELECT payload_json FROM outbox_events ORDER BY id').all();
    return rows.map((row) => Object.keys(JSON.parse(row.payload_json)).join(', '));
  });
  await situation('press Submit twice', (c) => {
    const form = { phone: '9000000000', age: 21, symptoms: 'Fever', daysWithSymptoms: 1 };
    for (let i = 0; i < 2; i += 1) c.appointments.createAppointment(c.patient, form, 'same-key');
    return `${c.appointments.countAppointments()} appointment`;
  });
  console.log(JSON.stringify(results));
}

main();
