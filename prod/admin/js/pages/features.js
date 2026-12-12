// Features: what people use, counted from the dates on each message, event,
// task and file. Deleted things aren't counted.

import { api } from '../api.js';
import { card, h, number, rangePicker, sparkline, stat, stats, table, fill } from '../ui.js';

let range = 'week';
const IN_RANGE = { day: 'today', week: 'last 7 days', month: 'last 30 days', all: 'in all' };
const BEFORE = { day: 'the same number of hours before', week: 'the 7 days before', month: 'the 30 days before' };

function change(f) {
  if (range === 'all') return null;
  if (!f.previous) return f.in_range ? h('span', { class: 'change change--up' }, `new (none ${BEFORE[range]})`) : null;
  const pct = Math.round(((f.in_range - f.previous) / f.previous) * 100);
  if (pct === 0) return h('span', { class: 'change' }, `same as ${BEFORE[range]}`);
  return h('span', { class: `change change--${pct > 0 ? 'up' : 'down'}` },
    `${pct > 0 ? '↑' : '↓'} ${Math.abs(pct)}% from ${BEFORE[range]}`);
}

export async function showFeatures(el) {
  const f = await api(`/features?range=${range}`);
  const areas = [];
  for (const feature of f.features) {
    let area = areas.find((a) => a.name === feature.area);
    if (!area) areas.push((area = { name: feature.area, items: [] }));
    area.items.push(feature);
  }
  fill(el,
    h('div', { class: 'page-head' }, h('h1', {}, 'Features'), h('span', { class: 'page-head__spacer' }),
      rangePicker(range, async (value) => { range = value; await showFeatures(el); })),
    h('p', { class: 'muted' }, 'Counted from the dates on each message, event, task and file, so it goes back to the start. Deleted things aren’t counted.'),
    ...areas.map((area) => card(area.name,
      h('div', { class: 'features' }, area.items.map((item) => h('div', { class: 'feature', dataset: { key: item.key } },
        h('div', { class: 'feature__label' }, item.label),
        h('div', { class: 'feature__value' }, number(item.in_range), ' ', h('span', { class: 'muted' }, IN_RANGE[range])),
        change(item),
        sparkline(item.series, `${item.label}, ${IN_RANGE[range]}`),
        h('div', { class: 'muted feature__total' }, `${number(item.total)} in all`)))))),
    card('Profiles',
      stats(
        stat(number(f.profiles.with_photo), 'have a photo', `of ${number(f.profiles.people)}`),
        stat(number(f.profiles.with_bio), 'wrote a line about themselves'),
        stat(number(f.profiles.email_off), 'turned email off'),
      )),
    card(`By group (${IN_RANGE[range]})`,
      table(['Group', 'Members', ...f.group_columns.map(([, label]) => label)], f.groups.map((g) => [
        h('a', { href: `#group-${g.id}` }, g.name), number(g.members),
        ...f.group_columns.map(([key]) => (g.counts[key] ? number(g.counts[key]) : h('span', { class: 'muted' }, '0'))),
      ]), { empty: 'No groups yet.', className: 'table--wide' })),
  );
}
