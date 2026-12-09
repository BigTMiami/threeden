// @ts-check
/**
 * new-group-page.js — "Create a group" (#new-group).
 *
 * One page (no steps): name, type, description, an optional cover photo
 * (Cycle 17), and one question (Nov 20):
 *
 *   Do you want a searchable, public page for this group?
 *   This is useful for public facing groups like bands, businesses, official groups, and more.
 *   ( ) No, keep it private      ( ) Yes, give it a public page
 *
 * Every new group is invite only. No: private, one tab, "Home". Yes:
 * public, still invite only, two tabs: "Public" (Up next big, Upcoming
 * events to its right) and "Private" (members only). Then "Set up your
 * group's page" asks which modules go on the members' tab, and shows how
 * to move and resize them (group-setup.js). There's no template picker
 * and no "Who can see it" / "How people join" here any more; both can be
 * changed later in Group settings. You become the group's owner.
 *
 * Signed in to the 3den server, the group is made there (js/api/groups-api.js)
 * and opened; its homepage is the server copy's (Up next, Upcoming events,
 * Calendar), so the module setup step is skipped.
 */

import { isChild } from '../state/children.js';
import { h, replaceChildren } from '../ui/dom.js';
import { showToast } from '../ui/toast.js';
import { createGroup, updateAppearance } from '../state/groups.js';
import { goTo, spaceHref } from '../router.js';
import { section, field, groupTypeInput } from './settings-page.js';
import { getOnboarding, updateOnboarding } from '../onboarding/onboarding-state.js';
import { getCurrentUser } from '../state/store.js';
import { usernameProblem, suggestUsername, finishAccount } from '../state/accounts.js';
import { hashPassword, passwordProblem, MIN_PASSWORD_LENGTH } from '../account/password.js';
import { startGroupSetup } from './group-setup.js';
import { isServerMode } from '../api/server-mode.js';
import { createServerGroup, setServerCoverPhoto } from '../api/groups-api.js';
import { readCoverImage } from './appearance.js';

/** The modules a new group starts with (Nov 20: no template picker). */
const PRIVATE_TEMPLATE = 'friends';
const PUBLIC_TEMPLATE = 'public-page';

export function renderNewGroupPage(container) {
  if (isChild(getCurrentUser())) {
    replaceChildren(container, h('header', { class: 'settings-page__header' }, h('h1', { class: 'settings-page__title' }, 'Create a group')),
      h('p', { class: 'module-empty' }, 'Groups are started by grown-ups on 3den. Ask your parent to start one and add you.'));
    return;
  }
  const nameInput = h('input', { type: 'text', class: 'input', placeholder: 'e.g. Maple Ave Tenants Union', 'aria-label': 'Group name' });
  const [groupTypeField, groupTypeOptions] = groupTypeInput('', { id: 'new-group-type-options' });
  const descriptionInput = h('textarea', { class: 'input', rows: '3', placeholder: 'What the group is for, who it’s for', 'aria-label': 'Description' });
  const error = h('p', { class: 'form-error', role: 'alert' });
  const cover = coverField();
  // Someone on a quick account (from answering an event) picks a username and
  // password right here, so starting a group is one step, not two.
  const me = getCurrentUser();
  const isQuick = Boolean(me?.quick);
  const usernameInput = isQuick ? h('input', { type: 'text', class: 'input', value: suggestUsername(me.name), autocomplete: 'username', spellcheck: 'false', 'aria-label': 'Username' }) : null;
  const passwordInput = isQuick ? h('input', { type: 'password', class: 'input', autocomplete: 'new-password', 'aria-label': 'Password' }) : null;

  const form = h('form', {
    class: 'settings-form new-group-form',
    onSubmit: async (event) => {
      event.preventDefault();
      const name = nameInput.value.trim();
      if (!name) {
        error.textContent = 'Give the group a name.';
        nameInput.focus();
        return;
      }
      if (isQuick) {
        const problem = usernameProblem(usernameInput.value.trim(), me.id) || passwordProblem(passwordInput.value);
        if (problem) { error.textContent = problem; return; }
        finishAccount(me.id, { name: me.name, username: usernameInput.value.trim(), password: await hashPassword(passwordInput.value) });
      }
      const wantsPublic = form.querySelector('input[name=new-public]:checked')?.value === 'yes';
      if (isServerMode() && me?.server) {
        const button = form.querySelector('button[type=submit]');
        button.disabled = true;
        const id = await createServerGroup({
          name, description: descriptionInput.value.trim(), visibility: wantsPublic ? 'public' : 'private', joining: 'invite', groupType: groupTypeField.value,
        });
        if (!id) { button.disabled = false; return; }
        // The cover photo, if one was picked (Cycle 17): uploaded once the group exists.
        const coverSaved = cover.image() ? await setServerCoverPhoto(id, dataUrlToFile(cover.image())) : true;
        button.disabled = false;
        goTo(spaceHref(id));
        showToast(coverSaved
          ? `Created ${name}. Invite people from Group settings › Members.`
          : `Created ${name}, but the cover photo wasn’t saved. Try again in Group settings › Cover.`);
        return;
      }
      const group = createGroup({
        name,
        description: descriptionInput.value,
        visibility: wantsPublic ? 'public' : 'private',
        joining: 'invite', // every new group is invite only
        template: wantsPublic ? PUBLIC_TEMPLATE : PRIVATE_TEMPLATE,
        groupType: groupTypeField.value,
        setup: true, // tabs only: the setup picker chooses the members' modules
      });
      if (cover.image()) updateAppearance(group.id, { ...group.appearance, cover: { kind: 'image', image: cover.image(), focus: 50, height: 'short' } });
      // Someone who came to 3den to organize: their Get started card follows this group.
      if (getOnboarding()?.source === 'organizer' && !getOnboarding().spaceId) updateOnboarding({ spaceId: group.id });
      goTo(spaceHref(group.id));
      showToast(`Created ${group.name}.`);
      startGroupSetup(group.id);
    },
  },
    isQuick ? h('fieldset', { class: 'settings-field settings-fieldset new-group__account' },
      h('legend', { class: 'settings-field__label' }, 'Your account'),
      h('p', { class: 'settings-field__hint' }, 'Running a group needs a username and password. Pick them here, and you’re done.'),
      field('Username', usernameInput),
      field(`Password (at least ${MIN_PASSWORD_LENGTH} characters)`, passwordInput)) : null,
    field('Group name', nameInput),
    h('label', { class: 'settings-field' },
      h('span', { class: 'settings-field__label' }, 'Group type (optional)'),
      groupTypeField, groupTypeOptions,
      h('span', { class: 'settings-field__hint' }, 'What it is, in a word or two, like “Band” or “News outlet”. Shown with its name.')),
    field('Description (optional)', descriptionInput),
    cover.element,
    // The one access question (Nov 20). Either way it's invite only.
    h('fieldset', { class: 'settings-field settings-fieldset new-group__public' },
      h('legend', { class: 'settings-field__label' }, 'Do you want a searchable, public page for this group?'),
      h('p', { class: 'settings-field__hint' }, 'This is useful for public facing groups like bands, businesses, official groups, and more.'),
      h('div', { class: 'new-group__public-choices' },
        h('label', { class: 'template-choice' },
          h('input', { type: 'radio', name: 'new-public', value: 'no', checked: true }),
          h('span', {}, h('strong', {}, 'No, keep it private'), h('span', { class: 'settings-field__hint' }, 'Only members can see it or find it.'))),
        h('label', { class: 'template-choice' },
          h('input', { type: 'radio', name: 'new-public', value: 'yes' }),
          h('span', {}, h('strong', {}, 'Yes, give it a public page'), h('span', { class: 'settings-field__hint' }, 'Anyone can find it and see its Public tab. It’s still invite only, and members get a Private tab of their own.')))),
      h('p', { class: 'settings-field__hint' }, 'New groups are invite only. You can change who can see it and how people join later, in Group settings.')),
    error,
    h('div', { class: 'form-row' },
      h('button', { type: 'submit', class: 'button button--primary' }, 'Create group'),
      h('a', { class: 'button button--quiet', href: '#' }, 'Cancel')),
  );

  replaceChildren(container,
    h('header', { class: 'settings-page__header' },
      h('h1', { class: 'settings-page__title' }, 'Create a group'),
      h('p', { class: 'settings-page__subtitle' }, 'You’ll be its owner. You can change everything later.'),
    ),
    section('About the group', null, form),
  );
  requestAnimationFrame(() => nameInput.focus());
}

/** The biggest cover photo kept in this browser (the prototype, without the server). */
const MAX_LOCAL_COVER = 1_500_000;

/**
 * "Cover photo (optional)": pick a photo, see it, or remove it. The photo
 * is shrunk here (readCoverImage) and saved once the group exists.
 * @returns {{ element: HTMLElement, image: () => string | null }}
 */
function coverField() {
  /** @type {string | null} */
  let image = null;
  const preview = h('div', { class: 'new-group__cover-preview', hidden: true });
  const remove = h('button', { type: 'button', class: 'link-button', hidden: true, onClick: () => show(null) }, 'Remove');
  const choose = h('button', { type: 'button', class: 'button button--small', onClick: () => input.click() }, 'Choose a photo');
  const input = h('input', {
    type: 'file', accept: 'image/*', class: 'visually-hidden', tabindex: '-1', 'aria-hidden': 'true',
    onChange: async (event) => {
      const [file] = event.target.files;
      event.target.value = '';
      if (!file) return;
      try {
        const shrunk = await readCoverImage(file);
        if (!isServerMode() && shrunk.length > MAX_LOCAL_COVER) { showToast('That photo is too detailed to store in this prototype. Try a smaller one.'); return; }
        show(shrunk);
      } catch (problem) {
        showToast(problem.message);
      }
    },
  });
  function show(next) {
    image = next;
    preview.hidden = !image;
    preview.style.backgroundImage = image ? `url("${image}")` : '';
    remove.hidden = !image;
    choose.textContent = image ? 'Choose another' : 'Choose a photo';
  }
  const element = h('div', { class: 'settings-field new-group__cover' },
    h('span', { class: 'settings-field__label' }, 'Cover photo (optional)'),
    preview,
    h('div', { class: 'form-row' }, choose, remove, input),
    h('span', { class: 'settings-field__hint' }, 'The wide picture across the top of the group’s page. You can change it later in Group settings › Cover.'));
  return { element, image: () => image };
}

/** A shrunk photo ("data:image/jpeg;…") as a file to upload. */
function dataUrlToFile(dataUrl) {
  const [head, body] = dataUrl.split(',');
  const type = head.match(/data:([^;]+)/)?.[1] ?? 'image/jpeg';
  const bytes = Uint8Array.from(atob(body), (c) => c.charCodeAt(0));
  return new File([bytes], 'cover.jpg', { type });
}
