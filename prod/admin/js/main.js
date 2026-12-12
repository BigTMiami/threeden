// The admin site (docs/dev_plan_admin.md): sign-in, the top bar, the
// sections, and moving between them by the address's #.
//
//   #overview  #infrastructure  #people  #person-<id>  #groups  #group-<id>
//   #usage  #features  #log

import { api, ApiError, whenSignedOut } from './api.js';
import { h, notice } from './ui.js';
import { showOverview } from './pages/overview.js';
import { showInfrastructure } from './pages/infrastructure.js';
import { showPeople, showPerson } from './pages/people.js';
import { showGroups, showGroup } from './pages/groups.js';
import { showUsage } from './pages/usage.js';
import { showFeatures } from './pages/features.js';
import { showLog } from './pages/log.js';

const SECTIONS = [
  ['overview', 'Overview'],
  ['infrastructure', 'Infrastructure'],
  ['people', 'People'],
  ['groups', 'Groups'],
  ['usage', 'Usage'],
  ['features', 'Features'],
  ['log', 'Admin log'],
];

const app = /** @type {HTMLElement} */ (document.getElementById('app'));
/** @type {any} who's signed in (GET /me) */
let me = null;
/** Bumped on each page change, so a slow page that finishes late doesn't draw over a newer one. */
let showing = 0;

whenSignedOut(() => {
  me = null;
  showSignIn('You were signed out. Please sign in again.');
});

async function start() {
  try {
    me = await api('/me', { quiet401: true });
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      showSignIn();
      return;
    }
    app.replaceChildren(notice(error.message, 'error'));
    return;
  }
  showRoute();
}

// ─── Signing in ─────────────────────────────────────────────────────────────

function showSignIn(message = '') {
  document.title = 'Sign in · 3den admin';
  const login = h('input', { class: 'input', name: 'login', autocomplete: 'username', required: true, 'aria-label': 'Username or email' });
  const password = h('input', { class: 'input', name: 'password', type: 'password', autocomplete: 'current-password', required: true, 'aria-label': 'Password' });
  const error = h('p', { class: 'form-error', role: 'alert' }, message);
  const submit = h('button', { type: 'submit', class: 'button button--primary' }, 'Sign in');
  const form = h('form', { class: 'signin__form' },
    h('label', { class: 'field' }, h('span', { class: 'field__label' }, 'Username or email'), login),
    h('label', { class: 'field' }, h('span', { class: 'field__label' }, 'Password'), password),
    error, submit);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    submit.disabled = true;
    error.textContent = '';
    try {
      me = await api('/signin', { method: 'POST', body: { login: login.value, password: password.value }, quiet401: true });
      if (!location.hash) location.hash = '#overview';
      showRoute();
    } catch (problem) {
      error.textContent = problem.message;
      submit.disabled = false;
      password.select();
    }
  });
  app.replaceChildren(h('main', { class: 'signin' },
    h('h1', { class: 'signin__title' }, h('span', { class: 'wordmark' }, '3den'), ' admin'),
    h('p', { class: 'muted' }, 'For the people who run 3den. Sign in with your 3den username and password.'),
    form));
  login.focus();
}

async function signOut() {
  try {
    await api('/signout', { method: 'POST' });
  } catch {
    // Signed out already, or the server didn't answer: the screen says sign in either way.
  }
  me = null;
  showSignIn();
}

// ─── The frame ──────────────────────────────────────────────────────────────

function topBar() {
  const env = me.environment;
  const kind = env === 'production' ? 'danger' : env === 'testing' ? 'warn' : 'info';
  const others = (me.sites ?? []).filter((site) => site.url !== location.origin);
  return h('header', { class: 'topbar' },
    h('a', { class: 'topbar__brand', href: '#overview' }, h('span', { class: 'wordmark' }, '3den'), ' admin'),
    h('span', { class: `env env--${kind}`, title: 'Which server this is' }, env),
    others.length ? h('nav', { class: 'topbar__sites', 'aria-label': 'Other servers' },
      others.map((site) => h('a', { href: `${site.url}/` }, `Go to ${site.name}`))) : null,
    h('span', { class: 'topbar__spacer' }),
    h('span', { class: 'topbar__me', title: `Signed in until ${new Date(me.expires_at).toLocaleTimeString()}` }, me.name),
    h('button', { type: 'button', class: 'button button--quiet', onclick: signOut }, 'Sign out'));
}

function nav(current) {
  return h('nav', { class: 'sidenav', 'aria-label': 'Sections' },
    SECTIONS.map(([id, label]) => h('a', {
      href: `#${id}`, class: `sidenav__link${id === current ? ' is-on' : ''}`,
      'aria-current': id === current ? 'page' : null,
    }, label)));
}

function route() {
  const hash = location.hash.replace(/^#/, '') || 'overview';
  const person = hash.match(/^person-(.+)$/);
  if (person) return { section: 'people', show: (el) => showPerson(el, person[1]) };
  const group = hash.match(/^group-(.+)$/);
  if (group) return { section: 'groups', show: (el) => showGroup(el, group[1]) };
  const pages = {
    overview: showOverview,
    infrastructure: showInfrastructure,
    people: showPeople,
    groups: showGroups,
    usage: showUsage,
    features: showFeatures,
    log: showLog,
  };
  const section = hash in pages ? hash : 'overview';
  return { section, show: pages[section] };
}

async function showRoute() {
  if (!me) return;
  const { section, show } = route();
  const label = SECTIONS.find(([id]) => id === section)?.[1] ?? '';
  document.title = `${label} · 3den admin`;
  const main = h('main', { class: 'content', id: 'content', tabindex: '-1' }, h('p', { class: 'loading' }, 'Loading…'));
  app.replaceChildren(topBar(), h('div', { class: 'layout' }, nav(section), main));
  const mine = ++showing;
  const page = h('div', { class: 'page' });
  try {
    await show(page);
    if (mine !== showing) return;
    main.replaceChildren(page);
  } catch (error) {
    if (mine !== showing) return;
    if (error instanceof ApiError && error.status === 401) return; // the sign-in screen is up
    main.replaceChildren(notice(error.message, 'error'));
  }
}

window.addEventListener('hashchange', () => {
  showRoute();
  window.scrollTo(0, 0);
});

start();
