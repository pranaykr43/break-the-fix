Write one complete Node test file. It is saved in test/ and starts like this:

const test = require('node:test');
const assert = require('node:assert/strict');
const { createClinic } = require('../lab/clinic');

Read lab/clinic.js first: createClinic() gives you a clinic with people in it and short functions to
request, schedule and cancel visits, and to send notifications. Make a new clinic inside every test.
Use Mondays in the future with times from 09:00 to 16:45, such as 2030-01-07T10:30.
You may also require files from ../src/. Nothing else is allowed.
