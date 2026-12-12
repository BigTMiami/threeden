// Groups: every group, and one group's page with its members, its invite
// link, and Delete.

import { api } from '../api.js';
import { button, bytes, card, copyable, day, exact, facts, h, notice, number, table, when, fill } from '../ui.js';
import { logTable } from './log.js';

export async function showGroups(el) {
  const groups = await api('/groups');
  fill(el,
    h('div', { class: 'page-head' }, h('h1', {}, 'Groups')),
    card(null,
      h('p', { class: 'muted' }, `${number(groups.length)} groups. Admins see names and members, never what’s posted.`),
      table(['Group', 'Members', 'Owner', 'Files', 'Last activity', 'Made'], groups.map((g) => [
        h('a', { href: `#group-${g.id}` }, g.name), number(g.members), g.owner ?? '—', bytes(g.storage_bytes),
        g.last_activity_at ? when(g.last_activity_at) : h('span', { class: 'muted' }, 'nothing yet'),
        h('span', { title: exact(g.created_at) }, day(g.created_at)),
      ]), { empty: 'No groups yet.' })),
  );
}

export async function showGroup(el, id) {
  draw(el, await api(`/groups/${id}`));
}

function draw(el, g, message = null) {
  const act = async (path, method, done) => {
    try {
      await done(await api(`/groups/${g.id}${path}`, { method }));
    } catch (error) {
      draw(el, g, notice(error.message, 'error'));
    }
  };
  const invite = g.invite
    ? [
      copyable(g.invite.url),
      h('p', { class: 'muted' }, 'Anyone with this link can make an account and join. ',
        g.invite.expires_at ? ['It stops working ', when(g.invite.expires_at), '.'] : 'It doesn’t expire.'),
      button('Turn the link off', () => {
        if (!window.confirm('Turn off this invite link? Anyone who has it can’t use it any more.')) return;
        act('/invite', 'DELETE', (fresh) => draw(el, fresh, notice('The invite link is off.', 'good')));
      }),
    ]
    : [
      h('p', { class: 'muted' }, 'This group has no working invite link.'),
      button('Make an invite link', () => act('/invite', 'POST', (fresh) => draw(el, fresh)), 'primary'),
    ];
  fill(el,
    h('p', { class: 'crumbs' }, h('a', { href: '#groups' }, 'Groups'), ' › ', g.name),
    h('div', { class: 'page-head' }, h('h1', {}, g.name)),
    message,
    card(null,
      g.description ? h('p', {}, g.description) : null,
      facts([
        ['Owner', g.owner],
        ['Members', number(g.members)],
        ['Files', bytes(g.storage_bytes)],
        ['Last activity', g.last_activity_at ? when(g.last_activity_at) : 'nothing yet'],
        ['Made', h('span', { title: exact(g.created_at) }, day(g.created_at))],
      ])),
    card('Invite link', h('div', { class: 'invite' }, invite)),
    card('Members',
      table(['Name', 'Username', 'Role', 'Joined'], g.members_list.map((m) => [
        h('a', { href: `#person-${m.id}` }, m.name), `@${m.username}`, m.role, when(m.joined_at),
      ]), { limit: 25 })),
    card('Admin log', logTable(g.log, { empty: 'No admin has changed anything here.' })),
    card('Delete the group',
      h('p', { class: 'muted' }, 'Deletes the group for every member, with its events, chat and files. It can’t be undone.'),
      button('Delete this group', () => {
        if (!window.confirm(`Delete ${g.name} for all ${g.members} members? Its events, chat and files go too. This can’t be undone.`)) return;
        act('', 'DELETE', () => {
          fill(el, h('h1', {}, 'Group deleted'), notice(`${g.name} is deleted.`, 'good'),
            h('p', {}, h('a', { href: '#groups' }, 'Back to Groups')));
        });
      }, 'danger')),
  );
}
