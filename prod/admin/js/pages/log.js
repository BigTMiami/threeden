// The admin log: every change an admin made, newest first. It can't be
// changed or deleted.

import { api } from '../api.js';
import { button, card, h, table, when, fill } from '../ui.js';

/** What each action means, in plain words. */
const ACTIONS = {
  signed_in: 'signed in to the admin site',
  person_made: 'made an account for',
  password_link_sent: 'sent a password link to',
  signed_out_everywhere: 'signed out everywhere',
  person_suspended: 'suspended',
  person_unsuspended: 'turned back on the account of',
  person_deleted: 'deleted the account of',
  invite_made: 'made an invite link for',
  invite_turned_off: 'turned off the invite link of',
  group_deleted: 'deleted the group',
  infrastructure_refreshed: 'refreshed Infrastructure from AWS',
  admin_made: 'made a site admin:',
  admin_removed: 'took site admin away from',
};

function target(entry) {
  if (!entry.target_label) return '';
  const link = entry.target_kind === 'person' && entry.action !== 'person_deleted' ? `#person-${entry.target_id}`
    : entry.target_kind === 'group' && entry.action !== 'group_deleted' ? `#group-${entry.target_id}` : null;
  return link ? h('a', { href: link }, entry.target_label) : entry.target_label;
}

function details(entry) {
  const d = entry.details ?? {};
  if (d.groups_deleted?.length) return `With the groups: ${d.groups_deleted.join(', ')}`;
  if (d.sign_ins !== undefined) return `${d.sign_ins} sign-in${d.sign_ins === 1 ? '' : 's'} ended`;
  return '';
}

/** A table of log entries. */
export function logTable(entries, { empty = 'Nothing yet.' } = {}) {
  return table(['When', 'Who', 'Did what', ''], entries.map((e) => [
    when(e.created_at),
    e.admin_name,
    h('span', { dataset: { action: e.action } }, ACTIONS[e.action] ?? e.action.replaceAll('_', ' '),
      e.target_label && e.action !== 'signed_in' ? [' ', target(e)] : ''),
    h('span', { class: 'muted' }, details(e)),
  ]), { empty, className: 'table--log' });
}

let kind = '';

export async function showLog(el) {
  const entries = await api(`/log?kind=${kind}`);
  const box = h('div', {});
  const more = button('Show older', async () => {
    const oldest = entries[entries.length - 1];
    const older = await api(`/log?kind=${kind}&before=${encodeURIComponent(oldest.created_at)}`);
    entries.push(...older);
    if (older.length < 100) more.remove();
    box.replaceChildren(logTable(entries));
  });
  box.replaceChildren(logTable(entries, { empty: 'No changes yet.' }));
  const filters = h('div', { class: 'range', role: 'group', 'aria-label': 'Show' },
    [['', 'Everything'], ['person', 'People'], ['group', 'Groups']].map(([value, label]) => h('button', {
      type: 'button', class: `range__button${value === kind ? ' is-on' : ''}`,
      'aria-pressed': value === kind ? 'true' : 'false',
      onclick: async () => { kind = value; await showLog(el); },
    }, label)));
  fill(el,
    h('div', { class: 'page-head' }, h('h1', {}, 'Admin log')),
    h('p', { class: 'muted' }, 'Every change an admin makes, newest first. It can’t be changed or deleted.'),
    filters,
    card(null, box, entries.length >= 100 ? more : null),
  );
}
