// HomePilot Agent engine (JavaScript mirror of desktop/agent.py).
// Author: Aryanmouli Cherupalli. Plain language home helper: recurring
// chores with rooms, assignees, streaks and rotation, a cleaning plan,
// a shopping list, a pantry with low stock and expiry warnings, meal
// ideas from what the pantry holds, maintenance schedules, preference
// memory, an approval inbox with risk labels and 48 hour expiry,
// reminders, follow ups and a daily briefing. Gemini answers are passed
// in by the app when a key is present; otherwise clearly labelled
// offline demo mode and every local tool still works.

const APPROVAL_TTL_HOURS = 48;
const ROOMS = ['kitchen', 'bathroom', 'bedroom', 'living room', 'hallway',
  'office', 'garage', 'balcony', 'laundry', 'dining room', 'garden'];
const RECIPES = [
  ['Rice and lentil bowl', ['rice', 'lentils', 'onion', 'garlic']],
  ['Pasta with tomato sauce', ['pasta', 'tomatoes', 'garlic', 'olive oil']],
  ['Egg fried rice', ['rice', 'eggs', 'peas', 'soy sauce']],
  ['Oat breakfast bowl', ['oats', 'milk', 'banana', 'honey']],
  ['Chickpea curry', ['chickpeas', 'onion', 'tomatoes', 'rice']],
  ['Grilled cheese sandwich', ['bread', 'cheese', 'butter']],
  ['Vegetable soup', ['potatoes', 'carrots', 'onion', 'celery']],
  ['Yogurt parfait', ['yogurt', 'oats', 'honey', 'banana']],
  ['Bean and rice burritos', ['beans', 'rice', 'tortillas', 'cheese']],
  ['Potato and egg skillet', ['potatoes', 'eggs', 'onion', 'cheese']],
];

function blankState() {
  return {
    preferences: {}, chores: [], shopping: [], pantry: [], maintenance: [],
    reminders: [], followUps: [], approvals: [],
    counters: { chore: 0, shopping: 0, pantry: 0, maintenance: 0, reminder: 0, followUp: 0, approval: 0 },
  };
}

const DAY = 86400000;
function toDate(now) {
  if (!now) return new Date();
  return now instanceof Date ? now : new Date(now);
}
function iso(date) { return date.toISOString(); }
function dayStr(date) { return date.toISOString().slice(0, 10); }
function dayDiff(a, b) {
  const da = Date.UTC(a.getUTCFullYear(), a.getUTCMonth(), a.getUTCDate());
  const db = Date.UTC(b.getUTCFullYear(), b.getUTCMonth(), b.getUTCDate());
  return Math.round((da - db) / DAY);
}
function nextId(state, kind) { state.counters[kind] += 1; return state.counters[kind]; }
function members(state) {
  return (state.preferences['household members'] || '').split(',').map((m) => m.trim()).filter(Boolean);
}
function freqDays(text) {
  const lower = text.toLowerCase();
  let m = lower.match(/every\s+(\d+)\s+days?/);
  if (m) return Number(m[1]);
  m = lower.match(/every\s+(\d+)\s+weeks?/);
  if (m) return Number(m[1]) * 7;
  if (lower.includes('every other day')) return 2;
  if (lower.includes('every day') || lower.includes('daily')) return 1;
  if (lower.includes('every week') || lower.includes('weekly')) return 7;
  if (lower.includes('every month') || lower.includes('monthly')) return 30;
  if (lower.includes('every year') || lower.includes('yearly') || lower.includes('annually')) return 365;
  return null;
}
function stripFreq(text) {
  return text
    .replace(/every\s+\d+\s+(days?|weeks?)/gi, '')
    .replace(/every\s+(other\s+day|day|week|month|year)/gi, '')
    .replace(/\b(daily|weekly|monthly|yearly|annually)\b/gi, '')
    .replace(/\s+/g, ' ').trim().replace(/^[,. ]+|[,. ]+$/g, '');
}
function find(items, needle, key) {
  const k = key || 'title';
  const n = needle.toLowerCase().trim();
  return items.find((i) => i[k].toLowerCase() === n)
    || items.find((i) => n && i[k].toLowerCase().includes(n))
    || items.find((i) => i[k] && n.includes(i[k].toLowerCase()))
    || null;
}
function choreLine(chore, now) {
  const delta = dayDiff(new Date(chore.nextDue), now);
  const when = delta === 0 ? 'due today' : delta < 0 ? `overdue by ${-delta} day(s)` : `due in ${delta} day(s)`;
  const room = chore.room ? ` (${chore.room})` : '';
  const streak = chore.streak ? `, streak ${chore.streak}` : '';
  return `#${chore.id} ${chore.title}${room} every ${chore.freqDays} day(s), ${chore.assignee || 'unassigned'}, ${when}${streak}`;
}
function lowStock(state) { return state.pantry.filter((p) => p.qty <= p.lowAt); }
function expiring(state, now, days) {
  return state.pantry.filter((p) => p.expires)
    .map((p) => [p, dayDiff(new Date(p.expires), now)])
    .filter((pair) => pair[1] <= (days === undefined ? 7 : days))
    .sort((a, b) => a[1] - b[1]);
}
function briefing(state, nowInput) {
  const now = toDate(nowInput);
  const lines = [`Home briefing for ${dayStr(now)}.`];
  const due = state.chores.filter((c) => dayDiff(new Date(c.nextDue), now) <= 0);
  if (due.length) {
    lines.push('Chores due now:');
    due.forEach((c) => lines.push(`  - ${choreLine(c, now)}`));
  } else lines.push('No chores due today.');
  const maint = state.maintenance.filter((m) => dayDiff(new Date(m.nextDue), now) <= 14);
  if (maint.length) {
    lines.push('Maintenance coming up:');
    maint.forEach((m) => {
      const d = dayDiff(new Date(m.nextDue), now);
      lines.push(`  - ${m.title}: ${d < 0 ? 'overdue' : `in ${d} day(s)`}`);
    });
  }
  const low = lowStock(state);
  if (low.length) lines.push('Pantry running low: ' + low.map((p) => `${p.name} (${p.qty} ${p.unit})`).join(', '));
  const exp = expiring(state, now);
  if (exp.length) lines.push('Expiring soon: ' + exp.map(([p, d]) => `${p.name} (${d < 0 ? 'expired' : `${d} day(s) left`})`).join(', '));
  lines.push(`Shopping list: ${state.shopping.filter((s) => !s.bought).length} item(s) to buy.`);
  const dueReminders = state.reminders.filter((r) => !r.done && new Date(r.due) <= now);
  if (dueReminders.length) lines.push('Reminders due: ' + dueReminders.map((r) => r.title).join('; '));
  const openFollow = state.followUps.filter((f) => !f.done);
  if (openFollow.length) lines.push('Open follow ups: ' + openFollow.map((f) => f.title).join('; '));
  const pending = state.approvals.filter((a) => a.status === 'pending');
  if (pending.length) lines.push(`${pending.length} approval(s) waiting in your inbox.`);
  return lines.join('\n');
}
function approvalLine(a) {
  return `#${a.id} [${a.risk} risk] ${a.title}\n  Consequence: ${a.consequence}\n  Reply: approve ${a.id}, edit ${a.id}: new title, reject ${a.id}, or snooze ${a.id}`;
}
function requestApproval(state, now, kind, title, risk, consequence) {
  const approval = {
    id: nextId(state, 'approval'), kind, title, risk, consequence,
    status: 'pending', createdAt: iso(now), snoozedUntil: null,
  };
  state.approvals.push(approval);
  return approval;
}
function applyApproval(state, approval) {
  if (approval.kind === 'delete_all_chores') {
    const count = state.chores.length;
    state.chores = [];
    return `Deleted all ${count} chore(s). Verified: 0 chores remain.`;
  }
  if (approval.kind === 'clear_pantry') {
    const count = state.pantry.length;
    state.pantry = [];
    return `Cleared ${count} pantry item(s). Verified: pantry is empty.`;
  }
  if (approval.kind === 'clear_memory') {
    const count = Object.keys(state.preferences).length;
    state.preferences = {};
    return `Cleared ${count} remembered preference(s). Verified: memory is empty.`;
  }
  return 'Nothing to apply for that approval kind.';
}

const HELP = `HomePilot commands (plain words work):
- remember my household members are Aryan, Sam / what do you remember / forget household members
- add chore: vacuum living room every 7 days for Aryan
- add chore wash dishes daily in kitchen
- list chores / chores due / done chore vacuum / rotate chores / cleaning plan
- add to shopping list milk x2 / shopping list / bought milk / clear bought items
- pantry add rice 5 kg low at 1 expires 2027-01-01 / pantry list / use rice 1
- low stock / expiring soon / what can i cook
- maintenance add replace hvac filter every 90 days / maintenance list / done maintenance hvac filter
- remind me to water plants tomorrow / reminders / done reminder water
- track follow up landlord repair / follow ups / resolve follow up landlord
- delete all chores / clear pantry / clear memory (these ask for approval first)
- approvals / approve 1 / edit 1: new title / reject 1 / snooze 1
- briefing / home stats / help
Anything else goes to Gemini when a key is set, or clearly labelled offline demo mode.`;

function handle(state, command, options) {
  const opts = options || {};
  const now = toDate(opts.now);
  const text = (command || '').trim();
  const lowered = text.toLowerCase();
  let expired = 0;
  state.approvals.forEach((a) => {
    if (a.status === 'pending' && now - new Date(a.createdAt) > APPROVAL_TTL_HOURS * 3600000) {
      a.status = 'expired';
      expired += 1;
    }
  });
  const note = expired ? `\n(${expired} stale approval(s) expired after ${APPROVAL_TTL_HOURS} hours.)` : '';
  const result = (tool, plan, reply, verified, mode) => ({
    state, tool, plan, reply: reply + note,
    verified: verified !== false, mode: mode || opts.mode || 'demo',
  });
  let m;

  if (!text || ['help', 'commands', 'what can you do'].includes(lowered)) {
    return result('help', 'show the command list', HELP);
  }
  if (['briefing', 'daily briefing', 'home briefing', 'today'].includes(lowered)) {
    return result('briefing', "build today's home briefing", briefing(state, now));
  }
  m = text.match(/^remember (?:that )?my (.+?) (?:is|are) (.+)/i);
  if (m) {
    const key = m[1].trim().toLowerCase();
    const value = m[2].trim();
    state.preferences[key] = value;
    return result('memory', `remember ${key}`, `Remembered: your ${key} is ${value}.`, state.preferences[key] === value);
  }
  if (['what do you remember', 'show memory', 'my preferences'].includes(lowered)) {
    const keys = Object.keys(state.preferences).sort();
    if (!keys.length) return result('memory', 'show remembered preferences', 'I remember nothing yet. Try: remember my household members are Aryan, Sam');
    return result('memory', 'show remembered preferences',
      'Here is what I remember:\n' + keys.map((k) => `- your ${k}: ${state.preferences[k]}`).join('\n'));
  }
  m = text.match(/^forget (?:my )?(.+)/i);
  if (m && !lowered.includes('chore')) {
    const key = m[1].trim().toLowerCase();
    if (key in state.preferences) {
      delete state.preferences[key];
      return result('memory', `forget ${key}`, `Forgot your ${key}.`, !(key in state.preferences));
    }
    return result('memory', `forget ${key}`, `I had nothing remembered for ${key}.`, false);
  }
  if (['approvals', 'approval inbox', 'pending approvals'].includes(lowered)) {
    const pending = state.approvals.filter((a) => a.status === 'pending');
    if (!pending.length) return result('approvals', 'list the approval inbox', 'Your approval inbox is empty.');
    return result('approvals', 'list the approval inbox', 'Waiting for your yes:\n' + pending.map(approvalLine).join('\n'));
  }
  m = lowered.match(/^(approve|reject|snooze) (\d+)/);
  if (m) {
    const action = m[1];
    const approval = state.approvals.find((a) => a.id === Number(m[2]));
    if (!approval || approval.status !== 'pending') {
      return result('approvals', `${action} approval ${m[2]}`, `No pending approval #${m[2]}. Nothing changed.`, false);
    }
    if (action === 'reject') {
      approval.status = 'rejected';
      return result('approvals', `reject approval ${m[2]}`, `Rejected: ${approval.title}. Nothing was changed.`, approval.status === 'rejected');
    }
    if (action === 'snooze') {
      approval.snoozedUntil = iso(new Date(now.getTime() + DAY));
      approval.createdAt = iso(now);
      return result('approvals', `snooze approval ${m[2]}`, `Snoozed for 24 hours: ${approval.title}.`, !!approval.snoozedUntil);
    }
    approval.status = 'approved';
    return result('approvals', `approve and apply ${m[2]}`, `Approved: ${approval.title}.\n${applyApproval(state, approval)}`);
  }
  m = text.match(/^edit (\d+):\s*(.+)/i);
  if (m) {
    const approval = state.approvals.find((a) => a.id === Number(m[1]));
    if (!approval || approval.status !== 'pending') return result('approvals', 'edit approval', 'No pending approval with that number.', false);
    approval.title = m[2].trim();
    return result('approvals', 'edit approval title', 'Updated:\n' + approvalLine(approval), approval.title === m[2].trim());
  }
  const gated = [
    ['delete all chores', 'delete_all_chores', 'Delete all chores', 'high', 'Every chore, streak and rotation is removed. This cannot be undone.'],
    ['clear pantry', 'clear_pantry', 'Clear the whole pantry', 'high', 'Every pantry item, quantity and expiry date is removed.'],
    ['clear memory', 'clear_memory', 'Clear all remembered preferences', 'medium', 'Household members and every preference are forgotten.'],
  ];
  for (const [phrase, kind, title, risk, consequence] of gated) {
    if (lowered === phrase) {
      const approval = requestApproval(state, now, kind, title, risk, consequence);
      return result('approvals', `ask before: ${phrase}`, 'That needs your yes first.\n' + approvalLine(approval), approval.status === 'pending');
    }
  }

  m = text.match(/^add chore:?\s+(.+)/i);
  if (m) {
    let body = m[1].trim();
    const freq = freqDays(body) || 7;
    let assignee = '';
    const forMatch = body.match(/\bfor\s+([A-Za-z]+)\s*$/);
    if (forMatch) { assignee = forMatch[1]; body = body.slice(0, forMatch.index).trim(); }
    let room = '';
    const roomMatch = body.match(new RegExp(`\\bin (?:the )?(${ROOMS.join('|')})\\b`, 'i'));
    if (roomMatch) {
      room = roomMatch[1].toLowerCase();
      body = (body.slice(0, roomMatch.index) + body.slice(roomMatch.index + roomMatch[0].length)).trim();
    }
    const title = stripFreq(body);
    if (!room) room = ROOMS.find((r) => title.toLowerCase().includes(r)) || '';
    if (!title) return result('chores', 'add a chore', 'I need a chore name. Try: add chore vacuum every 7 days', false);
    const existing = find(state.chores, title);
    if (existing) return result('chores', 'add a chore', `That chore already exists: ${choreLine(existing, now)}`, false);
    const chore = {
      id: nextId(state, 'chore'), title, room, assignee, freqDays: freq,
      nextDue: iso(now), lastDone: null, streak: 0, doneCount: 0,
    };
    state.chores.push(chore);
    return result('chores', `add chore ${title}`, `Added chore: ${choreLine(chore, now)}. Verified in your chore list.`, find(state.chores, title) === chore);
  }
  if (['list chores', 'chores', 'all chores'].includes(lowered)) {
    if (!state.chores.length) return result('chores', 'list chores', 'No chores yet. Try: add chore vacuum living room every 7 days');
    const ordered = [...state.chores].sort((a, b) => a.nextDue.localeCompare(b.nextDue));
    return result('chores', 'list chores', 'Your chores:\n' + ordered.map((c) => choreLine(c, now)).join('\n'));
  }
  if (['chores due', 'due chores', 'overdue chores', 'what chores are due'].includes(lowered)) {
    const due = state.chores.filter((c) => dayDiff(new Date(c.nextDue), now) <= 0);
    if (!due.length) return result('chores', 'list chores due now', 'Nothing due. The home is on track.');
    return result('chores', 'list chores due now', 'Due now:\n' + due.map((c) => choreLine(c, now)).join('\n'));
  }
  m = text.match(/^done maintenance\s+(.+)/i);
  if (m) {
    const item = find(state.maintenance, m[1].trim());
    if (!item) return result('maintenance', 'complete maintenance', `No maintenance matches '${m[1].trim()}'.`, false);
    item.lastDone = iso(now);
    item.nextDue = iso(new Date(now.getTime() + item.freqDays * DAY));
    return result('maintenance', `complete ${item.title}`, `Done: ${item.title}. Next due ${dayStr(new Date(item.nextDue))}. Verified against stored state.`, dayDiff(new Date(item.nextDue), now) > 0);
  }
  m = text.match(/^done reminder\s+(.+)/i);
  if (m) {
    const reminder = find(state.reminders.filter((r) => !r.done), m[1].trim());
    if (!reminder) return result('reminders', 'complete a reminder', 'No open reminder matches that.', false);
    reminder.done = true;
    return result('reminders', 'complete a reminder', `Reminder done: ${reminder.title}.`, reminder.done);
  }
  m = text.match(/^(?:done chore|mark|finish chore|complete chore)\s+(.+?)(?:\s+done)?$/i);
  if (m) {
    const chore = find(state.chores, m[1].trim());
    if (!chore) return result('chores', 'complete a chore', `No chore matches '${m[1].trim()}'. Nothing changed.`, false);
    const wasOverdue = dayDiff(new Date(chore.nextDue), now) < 0;
    chore.streak = wasOverdue ? 1 : chore.streak + 1;
    chore.doneCount += 1;
    chore.lastDone = iso(now);
    chore.nextDue = iso(new Date(now.getTime() + chore.freqDays * DAY));
    return result('chores', `complete chore ${chore.title}`,
      `Done: ${chore.title}. Streak ${chore.streak}, done ${chore.doneCount} time(s), next due ${dayStr(new Date(chore.nextDue))}. Verified against stored state.`,
      dayDiff(new Date(chore.nextDue), now) > 0);
  }
  if (['rotate chores', 'assign chores', 'share the chores'].includes(lowered)) {
    const people = members(state);
    if (!people.length) return result('chores', 'rotate chores across household members', 'Tell me who shares the home first: remember my household members are Aryan, Sam', false);
    if (!state.chores.length) return result('chores', 'rotate chores', 'No chores to rotate yet.', false);
    const ordered = [...state.chores].sort((a, b) => a.id - b.id);
    ordered.forEach((chore, index) => { chore.assignee = people[index % people.length]; });
    const summary = people.map((p) => `${p}: ${ordered.filter((c) => c.assignee === p).length}`).join(', ');
    return result('chores', 'rotate chores across household members',
      `Rotated ${ordered.length} chore(s) across ${people.join(', ')} (${summary}).\n` + ordered.map((c) => choreLine(c, now)).join('\n'),
      ordered.every((c) => people.includes(c.assignee)));
  }
  if (['cleaning plan', 'clean plan', 'plan my cleaning'].includes(lowered)) {
    if (!state.chores.length) return result('chores', 'build a cleaning plan', 'Add chores first and I will lay out the week by room.', false);
    const lines = ['Cleaning plan, next 7 days:'];
    for (let offset = 0; offset < 7; offset += 1) {
      const day = new Date(now.getTime() + offset * DAY);
      const todays = state.chores.filter((c) => {
        const diff = dayDiff(day, new Date(c.nextDue));
        return diff >= 0 && (offset === 0 || diff % c.freqDays === 0);
      });
      const label = offset === 0 ? 'Today' : day.toLocaleDateString('en-US', { weekday: 'long', timeZone: 'UTC' });
      lines.push(todays.length
        ? `${label} (${dayStr(day)}): ` + todays.map((c) => c.title + (c.room ? ` [${c.room}]` : '') + (c.assignee ? ` (${c.assignee})` : '')).join('; ')
        : `${label} (${dayStr(day)}): free`);
    }
    return result('chores', 'build a cleaning plan', lines.join('\n'));
  }

  m = text.match(/^(?:add to shopping list|shopping add|buy)\s+(.+)/i);
  if (m) {
    let body = m[1].trim();
    let qty = 1;
    const tail = body.match(/\bx\s*(\d+)\s*$/i);
    const head = body.match(/^(\d+)\s+(.+)/);
    if (tail) { qty = Number(tail[1]); body = body.slice(0, tail.index).trim(); }
    else if (head) { qty = Number(head[1]); body = head[2].trim(); }
    const existing = find(state.shopping, body, 'name');
    if (existing && !existing.bought) {
      existing.qty += qty;
      return result('shopping', `add ${body} to shopping list`, `Updated: ${existing.name} x${existing.qty} on the list.`, existing.qty >= qty);
    }
    const item = { id: nextId(state, 'shopping'), name: body, qty, bought: false };
    state.shopping.push(item);
    return result('shopping', `add ${body} to shopping list`, `Added to shopping list: ${body} x${qty}.`, find(state.shopping, body, 'name') === item);
  }
  if (['shopping list', 'list shopping', 'what do i need to buy'].includes(lowered)) {
    const open = state.shopping.filter((s) => !s.bought);
    if (!open.length) return result('shopping', 'show the shopping list', 'Shopping list is empty.');
    const store = state.preferences.store || '';
    return result('shopping', 'show the shopping list',
      `Shopping list${store ? ` for ${store}` : ''}:\n` + open.map((s) => `- ${s.name} x${s.qty}`).join('\n'));
  }
  m = text.match(/^bought\s+(.+)/i);
  if (m) {
    const item = find(state.shopping.filter((s) => !s.bought), m[1].trim(), 'name');
    if (!item) return result('shopping', 'mark an item bought', `'${m[1].trim()}' is not on the open list.`, false);
    item.bought = true;
    return result('shopping', `mark ${item.name} bought`,
      `Bought: ${item.name} x${item.qty}. ${state.shopping.filter((s) => !s.bought).length} item(s) left.`, item.bought);
  }
  if (['clear bought items', 'clear bought'].includes(lowered)) {
    const before = state.shopping.length;
    state.shopping = state.shopping.filter((s) => !s.bought);
    return result('shopping', 'clear bought items',
      `Cleared ${before - state.shopping.length} bought item(s). ${state.shopping.length} remain.`,
      state.shopping.every((s) => !s.bought));
  }

  m = text.match(/^pantry add\s+(.+)/i);
  if (m) {
    let body = m[1].trim();
    let expires = null;
    const expMatch = body.match(/expires?\s+(\d{4}-\d{2}-\d{2})/i);
    if (expMatch) {
      expires = new Date(`${expMatch[1]}T00:00:00Z`).toISOString();
      body = (body.slice(0, expMatch.index) + body.slice(expMatch.index + expMatch[0].length)).trim();
    }
    let lowAt = 1;
    const lowMatch = body.match(/low at\s+(\d+(?:\.\d+)?)/i);
    if (lowMatch) {
      lowAt = Number(lowMatch[1]);
      body = (body.slice(0, lowMatch.index) + body.slice(lowMatch.index + lowMatch[0].length)).trim();
    }
    let qty = 1;
    let unit = 'item';
    const qtyMatch = body.match(/\b(\d+(?:\.\d+)?)\s*(kg|g|lb|oz|l|ml|packs?|items?|cans?|bottles?)?\s*$/i);
    if (qtyMatch) {
      qty = Number(qtyMatch[1]);
      unit = (qtyMatch[2] || 'item').toLowerCase();
      body = body.slice(0, qtyMatch.index).trim();
    }
    const name = body.replace(/^[,. ]+|[,. ]+$/g, '');
    if (!name) return result('pantry', 'add a pantry item', 'Try: pantry add rice 5 kg low at 1', false);
    const existing = find(state.pantry, name, 'name');
    if (existing) {
      existing.qty += qty;
      if (expires) existing.expires = expires;
      return result('pantry', `restock ${name}`, `Restocked ${existing.name}: now ${existing.qty} ${existing.unit}.`, existing.qty >= qty);
    }
    const item = { id: nextId(state, 'pantry'), name, qty, unit, lowAt, expires };
    state.pantry.push(item);
    return result('pantry', `add ${name} to pantry`,
      `Pantry: ${name} ${qty} ${unit} (warn at ${lowAt})${expires ? `, expires ${dayStr(new Date(expires))}` : ''}.`,
      find(state.pantry, name, 'name') === item);
  }
  if (['pantry list', 'pantry', 'list pantry', 'what is in my pantry'].includes(lowered)) {
    if (!state.pantry.length) return result('pantry', 'list the pantry', 'Pantry is empty. Try: pantry add rice 5 kg low at 1');
    const lines = [...state.pantry].sort((a, b) => a.name.localeCompare(b.name)).map((item) => {
      const flags = [];
      if (item.qty <= item.lowAt) flags.push('LOW');
      if (item.expires) {
        const delta = dayDiff(new Date(item.expires), now);
        flags.push(delta >= 0 ? `expires in ${delta} day(s)` : 'EXPIRED');
      }
      return `- ${item.name}: ${item.qty} ${item.unit}${flags.length ? ` (${flags.join(', ')})` : ''}`;
    });
    return result('pantry', 'list the pantry', 'Pantry:\n' + lines.join('\n'));
  }
  m = text.match(/^use\s+(.+?)\s+(\d+(?:\.\d+)?)$/i);
  if (m) {
    const item = find(state.pantry, m[1].trim(), 'name');
    if (!item) return result('pantry', 'use a pantry item', `'${m[1].trim()}' is not in the pantry.`, false);
    const amount = Number(m[2]);
    if (amount > item.qty) {
      return result('pantry', `use ${item.name}`, `You only have ${item.qty} ${item.unit} of ${item.name}. Nothing changed.`, false);
    }
    item.qty -= amount;
    const warning = item.qty <= item.lowAt ? ' That is at or below your low level, add it to the shopping list.' : '';
    return result('pantry', `use ${amount} of ${item.name}`,
      `Used ${amount} ${item.unit} of ${item.name}. ${item.qty} ${item.unit} left.${warning}`, item.qty >= 0);
  }
  if (['low stock', 'what is running low', 'running low'].includes(lowered)) {
    const low = lowStock(state);
    if (!low.length) return result('pantry', 'check low stock', 'Nothing is running low.');
    return result('pantry', 'check low stock',
      'Running low:\n' + low.map((p) => `- ${p.name}: ${p.qty} ${p.unit} (warn at ${p.lowAt})`).join('\n')
      + "\nSay 'add to shopping list <item>' to queue a restock.");
  }
  if (['expiring soon', 'what expires soon', 'expiry check'].includes(lowered)) {
    const exp = expiring(state, now);
    if (!exp.length) return result('pantry', 'check expiry dates', 'Nothing expires in the next 7 days.');
    return result('pantry', 'check expiry dates',
      'Expiring soon:\n' + exp.map(([p, d]) => `- ${p.name}: ${d < 0 ? 'already expired' : `${d} day(s) left`}`).join('\n'));
  }
  if (['what can i cook', 'meal ideas', 'what should i cook', 'cook ideas'].includes(lowered)) {
    const have = state.pantry.filter((p) => p.qty > 0).map((p) => p.name.toLowerCase());
    if (!have.length) {
      return result('pantry', 'suggest meals from the pantry',
        'Your pantry list is empty, so I will not invent a meal. Add items first: pantry add rice 5 kg', false);
    }
    const scored = RECIPES.map(([name, ingredients]) => {
      const matched = ingredients.filter((i) => have.some((h) => h === i || h.split(' ').pop() === i));
      const missing = ingredients.filter((i) => !matched.includes(i));
      return { count: matched.length, name, matched, missing };
    }).sort((a, b) => b.count - a.count);
    const lines = ['Meal ideas from what your pantry actually holds:'];
    scored.slice(0, 4).forEach(({ count, name, matched, missing }) => {
      if (!count) return;
      lines.push(`- ${name}: have ${matched.join(', ')}${missing.length ? `; missing ${missing.join(', ')}` : '; ready to cook'}`);
    });
    if (lines.length === 1) lines.push('No recipe matches your pantry yet. Add staples like rice, eggs or pasta.');
    return result('pantry', 'suggest meals from the pantry', lines.join('\n'));
  }

  m = text.match(/^maintenance add\s+(.+)/i);
  if (m) {
    const body = m[1].trim();
    const freq = freqDays(body) || 90;
    const title = stripFreq(body);
    const existing = find(state.maintenance, title);
    if (existing) return result('maintenance', 'add maintenance', `Already tracked: ${existing.title}.`, false);
    const item = {
      id: nextId(state, 'maintenance'), title, freqDays: freq,
      nextDue: iso(new Date(now.getTime() + freq * DAY)), lastDone: null,
    };
    state.maintenance.push(item);
    return result('maintenance', `track ${title}`,
      `Tracking maintenance: ${title} every ${freq} day(s), next due ${dayStr(new Date(item.nextDue))}.`,
      find(state.maintenance, title) === item);
  }
  if (['maintenance list', 'maintenance', 'home maintenance'].includes(lowered)) {
    if (!state.maintenance.length) return result('maintenance', 'list maintenance', 'Nothing tracked. Try: maintenance add replace hvac filter every 90 days');
    const lines = [...state.maintenance].sort((a, b) => a.nextDue.localeCompare(b.nextDue)).map((item) => {
      const delta = dayDiff(new Date(item.nextDue), now);
      return `- ${item.title} every ${item.freqDays} day(s), due ${delta < 0 ? `overdue by ${-delta} day(s)` : `in ${delta} day(s)`}`;
    });
    return result('maintenance', 'list maintenance', 'Maintenance:\n' + lines.join('\n'));
  }

  m = text.match(/^remind me to\s+(.+)/i);
  if (m) {
    let body = m[1].trim();
    let due = new Date(now.getTime() + DAY);
    const inMatch = body.match(/\bin (\d+) days?\b/i);
    if (inMatch) {
      due = new Date(now.getTime() + Number(inMatch[1]) * DAY);
      body = (body.slice(0, inMatch.index) + body.slice(inMatch.index + inMatch[0].length)).trim();
    } else if (/\btomorrow\b/i.test(body)) {
      body = body.replace(/\btomorrow\b/gi, '').trim();
    } else if (/\btoday\b/i.test(body)) {
      due = now;
      body = body.replace(/\btoday\b/gi, '').trim();
    }
    const title = body.replace(/\s+/g, ' ').replace(/^[,. ]+|[,. ]+$/g, '');
    const reminder = { id: nextId(state, 'reminder'), title, due: iso(due), done: false };
    state.reminders.push(reminder);
    return result('reminders', `set reminder ${title}`, `Reminder set: ${title} on ${dayStr(due)}.`, state.reminders.includes(reminder));
  }
  if (['reminders', 'list reminders'].includes(lowered)) {
    const open = state.reminders.filter((r) => !r.done);
    if (!open.length) return result('reminders', 'list reminders', 'No open reminders.');
    return result('reminders', 'list reminders',
      'Reminders:\n' + [...open].sort((a, b) => a.due.localeCompare(b.due))
        .map((r) => `- ${r.title} (${dayStr(new Date(r.due))})`).join('\n'));
  }
  m = text.match(/^(?:track follow up|follow up on)\s+(.+)/i);
  if (m) {
    const title = m[1].trim();
    const follow = { id: nextId(state, 'followUp'), title, done: false, createdAt: iso(now) };
    state.followUps.push(follow);
    return result('followups', `track follow up ${title}`,
      `Tracking follow up: ${title}. It stays open until you resolve it.`, state.followUps.includes(follow));
  }
  if (['follow ups', 'open follow ups', 'followups'].includes(lowered)) {
    const open = state.followUps.filter((f) => !f.done);
    if (!open.length) return result('followups', 'list follow ups', 'No open follow ups.');
    return result('followups', 'list follow ups', 'Open follow ups:\n' + open.map((f) => `- ${f.title}`).join('\n'));
  }
  m = text.match(/^resolve follow up\s+(.+)/i);
  if (m) {
    const follow = find(state.followUps.filter((f) => !f.done), m[1].trim());
    if (!follow) return result('followups', 'resolve a follow up', 'No open follow up matches that.', false);
    follow.done = true;
    return result('followups', 'resolve a follow up', `Resolved: ${follow.title}. Closed only now that you confirmed.`, follow.done);
  }
  if (['home stats', 'stats', 'house stats'].includes(lowered)) {
    const doneTotal = state.chores.reduce((sum, c) => sum + c.doneCount, 0);
    return result('stats', 'summarize the home', [
      'Home stats:',
      `- chores: ${state.chores.length} tracked, ${doneTotal} completion(s) logged`,
      `- shopping: ${state.shopping.filter((s) => !s.bought).length} to buy, ${state.shopping.filter((s) => s.bought).length} bought`,
      `- pantry: ${state.pantry.length} item(s), ${lowStock(state).length} running low`,
      `- maintenance: ${state.maintenance.length} schedule(s)`,
      `- open follow ups: ${state.followUps.filter((f) => !f.done).length}`,
    ].join('\n'));
  }

  if (opts.geminiAnswer) return result('gemini', 'ask Gemini', opts.geminiAnswer, true, 'live');
  return result('demo', 'no local tool matched',
    'Offline demo mode: no working Gemini key, so I will not invent an answer to that. '
    + 'Every home tool still works offline. Type help to see them, or set GEMINI_API_KEY for live Gemini answers.',
    false, 'demo');
}

module.exports = { blankState, handle, briefing, lowStock, expiring };
