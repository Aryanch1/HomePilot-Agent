// HomePilot engine tests. Author: Aryanmouli Cherupalli.
const test = require('node:test');
const assert = require('node:assert');
const { blankState, handle, briefing } = require('../lib/engine');

const NOW = new Date('2026-12-24T09:30:00Z');
const run = (state, command, now) => handle(state, command, { now: now || NOW });

test('help lists commands', () => {
  const reply = run(blankState(), 'help').reply;
  assert.ok(reply.includes('add chore'));
  assert.ok(reply.includes('what can i cook'));
});

test('memory round trip and forget', () => {
  const state = blankState();
  run(state, 'remember my household members are Aryan, Sam');
  assert.ok(run(state, 'what do you remember').reply.includes('Aryan, Sam'));
  run(state, 'forget household members');
  assert.deepStrictEqual(state.preferences, {});
});

test('add chore parses room, frequency and assignee', () => {
  const state = blankState();
  run(state, 'add chore: vacuum living room every 7 days for Aryan');
  const chore = state.chores[0];
  assert.strictEqual(chore.title, 'vacuum living room');
  assert.strictEqual(chore.room, 'living room');
  assert.strictEqual(chore.freqDays, 7);
  assert.strictEqual(chore.assignee, 'Aryan');
});

test('daily chore in kitchen', () => {
  const state = blankState();
  run(state, 'add chore wash dishes daily in kitchen');
  assert.strictEqual(state.chores[0].title, 'wash dishes');
  assert.strictEqual(state.chores[0].room, 'kitchen');
  assert.strictEqual(state.chores[0].freqDays, 1);
});

test('duplicate chore refused and done advances due date', () => {
  const state = blankState();
  run(state, 'add chore vacuum every 7 days');
  assert.strictEqual(run(state, 'add chore vacuum every 7 days').verified, false);
  const result = run(state, 'done chore vacuum');
  assert.strictEqual(state.chores[0].streak, 1);
  assert.ok(result.reply.includes('2026-12-31'));
  assert.ok(run(state, 'chores due').reply.includes('Nothing due'));
});

test('rotate chores needs members then shares evenly', () => {
  const state = blankState();
  run(state, 'add chore vacuum every 7 days');
  run(state, 'add chore mop every 7 days');
  run(state, 'add chore dust every 14 days');
  assert.strictEqual(run(state, 'rotate chores').verified, false);
  run(state, 'remember my household members are Aryan, Sam');
  run(state, 'rotate chores');
  assert.deepStrictEqual(state.chores.map((c) => c.assignee), ['Aryan', 'Sam', 'Aryan']);
});

test('cleaning plan shows the week', () => {
  const state = blankState();
  run(state, 'add chore vacuum living room every 7 days');
  const reply = run(state, 'cleaning plan').reply;
  assert.ok(reply.includes('Today'));
  assert.ok(reply.includes('vacuum living room'));
});

test('shopping add, merge, bought, clear', () => {
  const state = blankState();
  run(state, 'add to shopping list milk x2');
  run(state, 'add to shopping list milk');
  run(state, 'add to shopping list 3 eggs');
  assert.ok(run(state, 'shopping list').reply.includes('milk x3'));
  run(state, 'bought milk');
  run(state, 'clear bought items');
  assert.deepStrictEqual(state.shopping.map((s) => s.name), ['eggs']);
});

test('pantry use, low stock and overuse refusal', () => {
  const state = blankState();
  run(state, 'pantry add rice 5 kg low at 1');
  run(state, 'use rice 4');
  assert.strictEqual(state.pantry[0].qty, 1);
  assert.ok(run(state, 'low stock').reply.includes('rice'));
  assert.strictEqual(run(state, 'use rice 2').verified, false);
  assert.strictEqual(state.pantry[0].qty, 1);
});

test('pantry expiry warning', () => {
  const state = blankState();
  run(state, 'pantry add milk 2 l low at 1 expires 2026-12-27');
  assert.ok(run(state, 'expiring soon').reply.includes('milk: 3 day(s) left'));
});

test('what can i cook uses pantry only', () => {
  const state = blankState();
  assert.strictEqual(run(state, 'what can i cook').verified, false);
  run(state, 'pantry add rice 5 kg');
  run(state, 'pantry add eggs 12 items');
  run(state, 'pantry add peas 1 pack');
  const reply = run(state, 'what can i cook').reply;
  assert.ok(reply.includes('Egg fried rice'));
  assert.ok(reply.includes('missing soy sauce'));
});

test('maintenance cycle', () => {
  const state = blankState();
  run(state, 'maintenance add replace hvac filter every 90 days');
  assert.ok(run(state, 'maintenance list').reply.includes('replace hvac filter'));
  assert.strictEqual(run(state, 'done maintenance hvac filter').verified, true);
});

test('reminders and follow ups', () => {
  const state = blankState();
  run(state, 'remind me to water plants tomorrow');
  assert.ok(run(state, 'reminders').reply.includes('water plants'));
  run(state, 'done reminder water');
  run(state, 'track follow up landlord repair');
  run(state, 'resolve follow up landlord');
  assert.ok(run(state, 'follow ups').reply.includes('No open follow ups'));
});

test('destructive actions need approval, reject keeps data', () => {
  const state = blankState();
  run(state, 'add chore vacuum every 7 days');
  const result = run(state, 'delete all chores');
  assert.ok(result.reply.includes('high risk'));
  run(state, 'reject 1');
  assert.strictEqual(state.chores.length, 1);
});

test('approve clear pantry applies and verifies', () => {
  const state = blankState();
  run(state, 'pantry add rice 5 kg');
  run(state, 'clear pantry');
  const result = run(state, 'approve 1');
  assert.strictEqual(state.pantry.length, 0);
  assert.ok(result.reply.includes('Verified: pantry is empty'));
});

test('approval edit, snooze and expiry', () => {
  const state = blankState();
  run(state, 'clear memory');
  run(state, 'edit 1: Clear memory later');
  assert.strictEqual(state.approvals[0].title, 'Clear memory later');
  run(state, 'snooze 1');
  const later = new Date(NOW.getTime() + 100 * 3600000);
  run(state, 'approvals', later);
  assert.strictEqual(state.approvals[0].status, 'expired');
});

test('briefing covers the home', () => {
  const state = blankState();
  run(state, 'add chore vacuum every 7 days for Aryan');
  run(state, 'pantry add milk 1 l low at 1 expires 2026-12-26');
  run(state, 'add to shopping list bread');
  const text = briefing(state, NOW);
  assert.ok(text.includes('Chores due now'));
  assert.ok(text.includes('running low'));
  assert.ok(text.includes('1 item(s) to buy'));
});

test('demo mode is honest and gemini passthrough works', () => {
  const demo = run(blankState(), 'how do i fix a leaky faucet step by step');
  assert.strictEqual(demo.tool, 'demo');
  assert.ok(demo.reply.includes('will not invent'));
  const live = handle(blankState(), 'any home tip', { now: NOW, geminiAnswer: 'Open windows daily.', mode: 'live' });
  assert.strictEqual(live.tool, 'gemini');
  assert.strictEqual(live.reply, 'Open windows daily.');
});
