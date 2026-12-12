// Usage: who uses 3den, and when. Every chart has 1 day, 1 week, 1 month
// and All time.

import { api } from '../api.js';
import {
  barChart, card, day, h, heatmap, number, rangePicker, stat, stats, table, when, fill,
} from '../ui.js';

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const HOURS = Array.from({ length: 24 }, (_, i) => (i === 0 ? '12a' : i < 12 ? `${i}a` : i === 12 ? '12p' : `${i - 12}p`));
const RANGE_WORDS = { day: 'today, hour by hour', week: 'the last 7 days', month: 'the last 30 days', all: 'every week since the start' };

let range = 'week';

function person(p) {
  return h('a', { href: `#person-${p.id}` }, p.name);
}

export async function showUsage(el) {
  const u = await api(`/usage?range=${range}`);
  const pick = async (value) => {
    range = value;
    await showUsage(el);
  };
  fill(el,
    h('div', { class: 'page-head' }, h('h1', {}, 'Usage'), h('span', { class: 'page-head__spacer' }), rangePicker(range, pick)),
    card('Right now',
      u.online.length
        ? [h('p', {}, `${number(u.online.length)} using 3den in the last 15 minutes:`),
          h('ul', { class: 'online' }, u.online.map((p) => h('li', {}, person(p), ' ',
            h('span', { class: 'muted' }, p.client === 'web' ? 'website' : 'iPhone', ', ', when(p.last_used_at)))))]
        : h('p', { class: 'muted' }, 'No one in the last 15 minutes.')),
    card('Active people',
      stats(
        stat(number(u.active_today), 'today'),
        stat(number(u.active_week), 'in the last 7 days', `${number(u.active_week_web)} on the website · ${number(u.active_week_ios)} on iPhone`),
        stat(number(u.active_month), 'in the last 30 days'),
        stat(number(u.people), 'accounts', u.suspended ? `and ${number(u.suspended)} suspended` : null),
      ),
      barChart(u.labels, [
        { name: 'on the website', values: u.web, className: 'series-web' },
        { name: 'on iPhone', values: u.ios, className: 'series-ios' },
      ], { caption: `People active, ${RANGE_WORDS[range]}. Someone on both counts in each.` })),
    card('New people',
      barChart(u.labels, [{ name: 'new accounts', values: u.new, className: 'series-new' }],
        { caption: `New accounts, ${RANGE_WORDS[range]}.` }),
      table(['Name', 'Joined', 'Came in through'], u.new_people.map((p) => [
        person(p), when(p.created_at), p.came_in_through ?? h('span', { class: 'muted' }, 'no group yet'),
      ]), { empty: 'No new accounts in this time.', limit: 10 })),
    card('Gone quiet',
      barChart(u.lapsed_week_labels, [{ name: 'people last seen that week', values: u.lapsed_weeks, className: 'series-lapsed' }],
        { caption: 'For each of the last 12 weeks: people whose last day on 3den was that week, and who haven’t been back.' }),
      h('h3', { class: 'card__sub' }, `Not seen for 1 to 4 weeks (${number(u.lapsed_week.length)})`),
      lapsedTable(u.lapsed_week),
      h('h3', { class: 'card__sub' }, `Not seen for a month or more (${number(u.lapsed_month.length)})`),
      lapsedTable(u.lapsed_month)),
    card('Coming back',
      h('p', { class: 'muted' }, 'Of the people who joined each week, how many used 3den 1, 2 and 4 weeks later.'),
      table(['Joined the week of', 'Joined', 'Week 1', 'Week 2', 'Week 4'], u.cohorts.map((c) => [
        day(c.week_start), number(c.joined), share(c.week1, c.joined), share(c.week2, c.joined), share(c.week4, c.joined),
      ]))),
    card('When people use 3den',
      heatmap(u.when, DAYS, HOURS, 'The last 30 days, by day of the week and hour. Darker means more people.')),
    card('iPhone app versions',
      table(['Version', 'People'], u.app_versions.map((v) => [
        v.version === 'older' ? 'Before 0.21 (doesn’t say)' : v.version, number(v.people),
      ]), { empty: 'No one is signed in on an iPhone.' })),
    u.older_months.length ? card('More than a year ago',
      h('p', { class: 'muted' }, 'Older activity is kept only as monthly counts, with no names.'),
      table(['Month', 'Device', 'People'], u.older_months.map((m) => [day(m.month), m.client, number(m.people)]))) : null,
  );
}

function share(n, of) {
  if (!of) return '—';
  return `${number(n)} (${Math.round((n / of) * 100)}%)`;
}

function lapsedTable(list) {
  return table(['Name', 'Last on 3den'], list.map((p) => [
    person(p), p.never_used ? h('span', { class: 'muted' }, `never signed in (made ${day(p.last_active)})`) : day(p.last_active),
  ]), { empty: 'No one.', limit: 10 });
}
