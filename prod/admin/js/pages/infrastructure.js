// Infrastructure: the server, its database, storage, email, backups, the
// HTTPS certificate, and what AWS costs. The AWS parts come from a
// read-only key (admin_setup.sh); without one, they say so.

import { api } from '../api.js';
import {
  badge, button, bytes, card, day, duration, exact, facts, h, meter, money, notice, number,
  percent, plural, stat, stats, table, when, fill,
} from '../ui.js';

const NOT_CONNECTED = 'AWS isn’t connected here. Run admin_setup.sh to connect it.';

export async function showInfrastructure(el) {
  draw(el, await api('/infrastructure'));
}

function draw(el, d) {
  const refresh = button('Refresh from AWS', async () => {
    refresh.disabled = true;
    refresh.textContent = 'Asking…';
    try {
      draw(el, await api('/infrastructure/refresh', { method: 'POST' }));
    } catch (error) {
      refresh.disabled = false;
      refresh.textContent = 'Refresh from AWS';
      el.prepend(notice(error.message, 'error'));
    }
  });
  fill(el,
    h('div', { class: 'page-head' },
      h('h1', {}, 'Infrastructure'),
      h('span', { class: 'muted' }, `The ${d.environment} server`),
      h('span', { class: 'page-head__spacer' }),
      d.aws_connected ? refresh : null),
    d.aws_connected ? null : notice(`${NOT_CONNECTED} Until then, this page shows what the server knows by itself.`),
    h('div', { class: 'grid' },
      machineCard(d.machine, d.instance),
      versionCard(d),
      costCard(d.cost, d.budget_usd),
      backupsCard(d.backups),
      databaseCard(d),
      storageCard(d),
      emailCard(d.jobs, d.email),
      certificateCard(d.certificate),
      errorsCard(d)),
  );
}

/** One part read from AWS (or Caddy): its answer, or why there isn't one. */
function part(p, draw, notAvailable = NOT_CONNECTED) {
  if (!p.available) return h('p', { class: 'muted' }, notAvailable);
  if (!p.value) return h('p', { class: 'muted' }, 'Not asked yet. The worker asks within 15 minutes.');
  if (p.value.error) return [notice(`Couldn’t read it: ${p.value.error}`, 'error'), checked(p)];
  return [draw(p.value), checked(p)];
}

function checked(p) {
  return h('p', { class: 'checked' }, 'Checked ', when(p.fetched_at), '.');
}

function machineCard(m, instance) {
  const memUsed = m.memory_total && m.memory_available !== null ? m.memory_total - m.memory_available : null;
  const diskFraction = m.disk_total ? m.disk_used / m.disk_total : 0;
  return card('The server',
    facts([
      ['Disk', [meter(m.disk_used, m.disk_total), `${bytes(m.disk_used)} of ${bytes(m.disk_total)} (${percent(diskFraction)})`]],
      memUsed !== null && ['Memory', [meter(memUsed, m.memory_total, 0.9), `${bytes(memUsed)} of ${bytes(m.memory_total)} in use`]],
      m.swap_total ? ['Swap', `${bytes(m.swap_total - m.swap_free)} of ${bytes(m.swap_total)} in use`] : null,
      ['Load', m.load ? `${m.load.join(' · ')} (last 1, 5 and 15 minutes; ${m.cpus} CPUs)` : '—'],
      ['Up for', duration(m.uptime_seconds)],
    ]),
    h('h3', { class: 'card__sub' }, 'In AWS'),
    part(instance, (v) => facts([
      ['Instance', `${v.type} (${v.id})`],
      ['State', v.state],
      ['Started', h('span', { title: exact(v.launched_at) }, day(v.launched_at))],
      ['Zone', v.zone],
    ])));
}

function versionCard(d) {
  return card('Version',
    stats(stat(d.version, 'running now')),
    h('h3', { class: 'card__sub' }, 'Recent versions'),
    table(['Version', 'First seen', 'Last seen'],
      d.deploys.map((x) => [x.version, when(x.first_seen_at), when(x.last_seen_at)]),
      { empty: 'None noted yet.' }));
}

function costCard(p, budget) {
  return card('Cost (AWS)',
    part(p, (v) => {
      const services = Object.entries(v.by_service ?? {}).filter(([, amount]) => amount >= 0.01);
      const envs = Object.entries(v.by_environment ?? {});
      return [
        stats(
          stat(money(v.month_to_date), 'this month so far'),
          stat(money(v.forecast), 'expected for the month'),
          stat(money(v.last_month), 'last month'),
        ),
        h('p', {}, `Budget: ${money(budget)} a month`),
        meter(v.month_to_date, budget, 0.8),
        h('p', { class: 'muted' }, 'The whole AWS account, which also holds FamilyFlask. 3den’s own pieces (tagged Project=threeden): ',
          `${money(v.threeden_month_to_date)} this month, ${money(v.threeden_last_month)} last month.`),
        envs.length ? table(['Environment', 'This month'], envs.map(([name, amount]) => [name, money(amount)])) : null,
        h('h3', { class: 'card__sub' }, 'By service, this month'),
        table(['Service', 'Cost'], services.map(([name, amount]) => [name, money(amount)]), { empty: 'Nothing yet this month.' }),
      ];
    }));
}

function backupsCard(p) {
  return card('Backups',
    part(p, (v) => {
      const hours = v.last_at ? (Date.now() - new Date(v.last_at).getTime()) / 3600000 : Infinity;
      return [
        h('p', {}, hours < 26 ? badge('OK', 'good') : badge('Late', 'bad'), ' The last backup was ', when(v.last_at),
          v.last_bytes ? ` (${bytes(v.last_bytes)}).` : '.'),
        facts([
          ['Backups kept', number(v.count)],
          ['All together', bytes(v.total_bytes)],
          ['Newest', h('code', {}, v.last_key ?? '—')],
        ]),
      ];
    }));
}

function databaseCard(d) {
  return card('Database',
    stats(stat(bytes(d.database_bytes), 'in all')),
    h('h3', { class: 'card__sub' }, 'Biggest tables'),
    table(['Table', 'Size', 'Rows'], d.tables.map((t) => [h('code', {}, t.name), bytes(t.bytes), number(t.rows)])));
}

function storageCard(d) {
  return card('Files storage',
    stats(
      stat(bytes(d.storage_bytes), plural(d.storage_files, 'file') + ' in groups'),
      stat(bytes(d.photo_bytes), 'profile photos'),
    ),
    h('h3', { class: 'card__sub' }, 'Biggest groups'),
    table(['Group', 'Size', 'Files'], d.storage_groups.map((g) => [
      h('a', { href: `#group-${g.id}` }, g.name), bytes(g.bytes), number(g.files),
    ]), { empty: 'No files yet.' }));
}

function emailCard(j, ses) {
  const workerOk = j.worker_seen_at && Date.now() - new Date(j.worker_seen_at).getTime() < 5 * 60 * 1000;
  return card('Email, pushes and the worker',
    table(['', 'Today', 'Last 7 days', 'Failed (7 days)'], [
      ['Emails sent', number(j.emails_today), number(j.emails_week), number(j.emails_failed_week)],
      ['Pushes sent', number(j.pushes_today), number(j.pushes_week), number(j.pushes_failed_week)],
    ]),
    h('p', {}, workerOk ? badge('OK', 'good') : badge('Late', 'bad'), ' The worker last checked in ', when(j.worker_seen_at),
      `. ${plural(j.waiting, 'email or push', 'emails or pushes')} waiting to go.`),
    h('h3', { class: 'card__sub' }, 'Amazon SES (last 2 weeks)'),
    part(ses, (v) => [
      facts([
        ['Sent', number(v.attempts_14d)],
        ['Bounced', `${number(v.bounces_14d)} (${percent(v.bounce_rate)})`],
        ['Marked as spam', `${number(v.complaints_14d)} (${percent(v.complaint_rate)})`],
        ['Refused', number(v.rejects_14d)],
        ['Daily limit', `${number(v.sent_24h)} of ${number(v.max_24h)} in the last 24 hours`],
      ]),
      v.bounce_rate > 0.05 ? notice('Many emails are bouncing. Above 10%, Amazon may stop 3den’s email.', 'warn') : null,
    ]));
}

function certificateCard(p) {
  return card('HTTPS certificate',
    part(p, (v) => {
      const days = (new Date(v.expires_at).getTime() - Date.now()) / 86400000;
      return [
        h('p', {}, days > 14 ? badge('OK', 'good') : badge('Soon', 'bad'), ` ${v.name} expires `, when(v.expires_at),
          ' (Caddy renews it about a month before).'),
        h('p', { class: 'muted' }, `From ${v.issuer}`),
      ];
    }, 'No HTTPS here (this is a Mac’s development stack).'));
}

function errorsCard(d) {
  return card('Server errors',
    stats(stat(number(d.errors_day), 'in the last 24 hours')),
    table(['When', 'Request', 'Error'], d.errors.map((e) => [
      when(e.created_at), h('code', {}, `${e.method} ${e.path} → ${e.status}`), e.error || '—',
    ]), { empty: 'No errors. 🎉' }));
}
