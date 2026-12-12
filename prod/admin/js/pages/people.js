// People: everyone's accounts, and one person's page with what admins can
// do (reset a password, sign out everywhere, suspend, delete). Every change
// goes in the admin log.

import { api } from '../api.js';
import {
  badge, button, bytes, card, copyable, day, exact, facts, h, notice, plural, table, when, fill,
} from '../ui.js';
import { logTable } from './log.js';

const COLUMNS = [
  ['name', 'Name'],
  ['username', 'Username'],
  ['email', 'Email'],
  ['created_at', 'Joined'],
  ['last_active_at', 'Last active'],
  ['groups', 'Groups'],
];

/** Kept while you move around, so coming back keeps your search and sort. */
const view = { q: '', sort: 'created_at', down: true };

export async function showPeople(el) {
  const list = h('div', { class: 'people-list' });
  const search = h('input', {
    class: 'input search', type: 'search', value: view.q, placeholder: 'Search names, usernames, emails',
    'aria-label': 'Search people',
  });
  let timer = 0;
  search.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      view.q = search.value;
      await fillList(list);
    }, 250);
  });
  fill(el,
    h('div', { class: 'page-head' }, h('h1', {}, 'People')),
    makeAccountCard(),
    card(null, search, list),
  );
  await fillList(list);
}

async function fillList(list) {
  const people = await api(`/people?q=${encodeURIComponent(view.q.trim())}`);
  list.replaceChildren(...peopleTable(people, () => fillList(list)));
}

function sortValue(person, key) {
  if (key === 'groups') return person.groups.length;
  const value = person[key];
  if (value === null || value === undefined) return '';
  return typeof value === 'string' ? value.toLowerCase() : value;
}

function peopleTable(people, redraw) {
  const sorted = [...people].sort((a, b) => {
    const x = sortValue(a, view.sort);
    const y = sortValue(b, view.sort);
    const order = x < y ? -1 : x > y ? 1 : 0;
    return view.down ? -order : order;
  });
  const headers = COLUMNS.map(([key, label]) => h('button', {
    type: 'button', class: `sort${view.sort === key ? ' is-on' : ''}`,
    'aria-label': `Sort by ${label.toLowerCase()}`,
    onclick: () => {
      view.down = view.sort === key ? !view.down : key === 'created_at' || key === 'last_active_at';
      view.sort = key;
      redraw();
    },
  }, label, view.sort === key ? (view.down ? ' ↓' : ' ↑') : ''));
  return [
    h('p', { class: 'muted' }, view.q ? `${plural(people.length, 'person', 'people')} found.` : `${plural(people.length, 'account')}.`),
    table(headers, sorted.map((p) => [
      [
        h('a', { href: `#person-${p.id}` }, p.name),
        p.is_site_admin ? [' ', badge('admin', 'info')] : null,
        p.suspended ? [' ', badge('suspended', 'bad')] : null,
      ],
      `@${p.username}`,
      p.email,
      h('span', { title: exact(p.created_at) }, day(p.created_at)),
      when(p.last_active_at),
      p.groups.map((g) => g.name).join(', ') || h('span', { class: 'muted' }, 'none'),
    ]), { empty: 'No one matches.', className: 'table--people' }),
  ];
}

/** What happened to an emailed link: sent, or here it is to pass on. */
export function linkSent(sent, emailedText) {
  if (sent.emailed) return notice(emailedText, 'good');
  return h('div', { class: 'notice notice--warn', role: 'status' },
    h('p', {}, 'Email isn’t set up on this server, so nothing was sent. Pass this link on yourself:'),
    copyable(sent.link));
}

function makeAccountCard() {
  const name = h('input', { class: 'input', name: 'name', required: true, autocomplete: 'off' });
  const username = h('input', { class: 'input', name: 'username', required: true, autocomplete: 'off' });
  const email = h('input', { class: 'input', name: 'email', type: 'email', required: true, autocomplete: 'off' });
  const result = h('div', { class: 'make-result' });
  const submit = h('button', { type: 'submit', class: 'button button--primary' }, 'Make the account');
  const form = h('form', { class: 'make-form' },
    h('label', { class: 'field' }, h('span', { class: 'field__label' }, 'Name'), name),
    h('label', { class: 'field' }, h('span', { class: 'field__label' }, 'Username'), username),
    h('label', { class: 'field' }, h('span', { class: 'field__label' }, 'Email'), email),
    h('div', { class: 'make-form__go' }, submit));
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    submit.disabled = true;
    result.replaceChildren();
    try {
      const made = await api('/people', {
        method: 'POST', body: { name: name.value, username: username.value, email: email.value },
      });
      const p = made.person;
      result.replaceChildren(
        h('p', {}, 'Made ', h('a', { href: `#person-${p.id}` }, `${p.name} (@${p.username})`), '.'),
        linkSent(made.sent, `Emailed ${p.email} a link to pick a password. It works for 3 days.`));
      form.reset();
    } catch (error) {
      result.replaceChildren(notice(error.message, 'error'));
    } finally {
      submit.disabled = false;
    }
  });
  const details = h('details', { class: 'card make' },
    h('summary', { class: 'card__title' }, 'Make an account'),
    h('p', { class: 'muted' }, '3den emails them a link to pick their own password, so you never know it. ',
      'To put them in a group, send them the group’s invite link too (on its page under Groups).'),
    form, result);
  return details;
}

// ─── One person ─────────────────────────────────────────────────────────────

export async function showPerson(el, id) {
  draw(el, await api(`/people/${id}`));
}

function draw(el, p, message = null) {
  const act = async (path, method, done) => {
    try {
      const answer = await api(`/people/${p.id}${path}`, { method });
      await done(answer);
    } catch (error) {
      draw(el, p, notice(error.message, 'error'));
    }
  };
  const actions = h('div', { class: 'actions' },
    button('Send a password reset link', () => act('/password-link', 'POST', async (sent) => {
      draw(el, await api(`/people/${p.id}`), linkSent(sent, `Emailed ${p.email} a link to set a new password. It works for an hour.`));
    })),
    button('Sign out everywhere', () => {
      if (!window.confirm(`Sign ${p.name} out on every device? They can sign in again with their password.`)) return;
      act('/sign-out', 'POST', (fresh) => draw(el, fresh, notice(`${p.name} is signed out everywhere.`, 'good')));
    }),
    p.suspended
      ? button('Turn the account back on', () => act('/unsuspend', 'POST', (fresh) => draw(el, fresh, notice(`${p.name} can sign in again.`, 'good'))))
      : button('Suspend', () => {
        if (!window.confirm(`Suspend ${p.name}? They’re signed out everywhere and can’t sign in until you turn the account back on. Nothing is deleted.`)) return;
        act('/suspend', 'POST', (fresh) => draw(el, fresh, notice(`${p.name} is suspended.`, 'good')));
      }, 'warn'),
    button('Delete the account', () => {
      const sure = window.confirm(
        `Delete ${p.name} (@${p.username})?\n\n`
        + '• It happens right away and can’t be undone.\n'
        + '• Their sign-ins, photo, notifications and own list go.\n'
        + '• Their messages, posts and files in groups stay, shown as from a former member.\n'
        + '• Groups only they are in are deleted too.');
      if (!sure) return;
      act('', 'DELETE', (gone) => {
        const extra = gone.groups_deleted.length ? ` Also deleted: ${gone.groups_deleted.join(', ')}.` : '';
        fill(el,
          h('h1', {}, 'Account deleted'),
          notice(`${p.name} (@${p.username}) is deleted.${extra}`, 'good'),
          h('p', {}, h('a', { href: '#people' }, 'Back to People')));
      });
    }, 'danger'));

  fill(el,
    h('p', { class: 'crumbs' }, h('a', { href: '#people' }, 'People'), ' › ', p.name),
    h('div', { class: 'page-head' },
      h('h1', {}, p.name),
      p.is_site_admin ? badge('site admin', 'info') : null,
      p.suspended ? badge('suspended', 'bad') : null),
    message,
    card(null,
      facts([
        ['Username', `@${p.username}`],
        ['Email', h('a', { href: `mailto:${p.email}` }, p.email)],
        ['Joined', h('span', { title: exact(p.created_at) }, day(p.created_at))],
        ['Last active', when(p.last_active_at)],
        ['Days on 3den', `${p.days_active_30} of the last 30`],
        ['Files uploaded', bytes(p.storage_bytes)],
        p.bio ? ['About them', p.bio] : null,
        p.suspended_at ? ['Suspended', when(p.suspended_at)] : null,
      ]),
      actions),
    card('Groups',
      table(['Group', 'Role'], p.groups.map((g) => [h('a', { href: `#group-${g.id}` }, g.name), g.role]),
        { empty: 'Not in any group.' })),
    card('Sign-ins',
      h('p', { class: 'muted' }, 'The 20 most recent devices. The admin site’s own sign-ins aren’t listed.'),
      table(['Device', 'App', 'Version', 'Signed in', 'Last used', ''], p.sessions.map((x) => [
        x.device_name, x.client === 'web' ? 'Website' : x.client === 'ios' ? 'iPhone' : x.client,
        x.app_version ?? '—', when(x.created_at), when(x.last_used_at),
        x.live ? badge('signed in', 'good') : h('span', { class: 'muted' }, 'ended'),
      ]), { empty: 'Never signed in.' })),
    card('Admin log', logTable(p.log, { empty: 'No admin has changed anything for them.' })),
  );
}
