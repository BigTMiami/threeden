// Overview: is everything OK? Health, today's numbers, and warnings.

import { api } from '../api.js';
import { badge, card, h, number, stat, stats, when, fill } from '../ui.js';

const WORKER_LATE_MS = 5 * 60 * 1000;

export async function showOverview(el) {
  const o = await api('/overview');
  const workerOk = o.worker_seen_at && Date.now() - new Date(o.worker_seen_at).getTime() < WORKER_LATE_MS;
  fill(el,
    h('h1', {}, 'Overview'),
    card('Needs you',
      o.warnings.length
        ? h('ul', { class: 'warnings' }, o.warnings.map((w) => h('li', { class: 'warning', dataset: { kind: w.kind } }, w.text)))
        : h('p', { class: 'all-good' }, 'Nothing needs you right now.')),
    card('Health',
      h('ul', { class: 'health' },
        h('li', {}, badge('Up', 'good'), ' The server is answering, running version ', h('strong', {}, o.version), '.'),
        h('li', {}, o.database_ok ? badge('OK', 'good') : badge('Down', 'bad'), ' The database',
          o.database_ok ? ' is answering.' : ' isn’t answering.'),
        h('li', {}, workerOk ? badge('OK', 'good') : badge('Late', 'bad'),
          ' The worker (emails, pushes, reminders) last checked in ', when(o.worker_seen_at), '.'))),
    card('Today',
      stats(
        stat(number(o.active_today), 'people used 3den today'),
        stat(number(o.messages_today), 'messages sent today'),
        stat(number(o.new_this_week), 'new accounts this week'),
        stat(number(o.people), 'accounts in all'),
        stat(number(o.groups), 'groups'),
      ),
      h('p', { class: 'muted' }, 'More in ', h('a', { href: '#usage' }, 'Usage'), ' and ', h('a', { href: '#features' }, 'Features'), '.')),
  );
}
