// @ts-check
/**
 * join-page.js — what an invite link opens (#join-<code>).
 *
 *   (PL)  Porch Lights
 *         Private group · Invite only · 4 members
 *         Four friends, two guitars…
 *         [ Join Porch Lights ]  Not now
 *
 * Already in the group? It just opens the group. A link that was turned
 * off or replaced says so. Someone who isn't signed in sees this page too;
 * the button makes a full account (js/onboarding/guest.js; Nov 20: no more
 * quick name-and-phone accounts), then joins.
 * Signed out, the page shows one button, "Create an account and join", and
 * no blog choice or "Not now" (Nov 20).
 *
 * In server mode, a code that isn't a local group's is the 3den server's
 * (GET /v1/invites/{code}, Cycle 6): the same page, from the server's
 * answer, and Join accepts the invite there. Signed out, the button is
 * "Make an account to join" (Cycle 8): sign-up carries the invite, and the
 * new account is in the group as soon as it's made, which is also how
 * people get in when the server's sign-up is invite-only. Signing in
 * instead brings them back here to press Join.
 */

import { blogJoinCheckbox } from './blog-choice.js';
import { h, replaceChildren } from '../ui/dom.js';
import { icon } from '../ui/icons.js';
import { showToast } from '../ui/toast.js';
import { groupInitials } from '../utils/initials.js';
import { getCurrentUser, getSpaceMembers } from '../state/store.js';
import { findGroupByInviteCode, addMember, setBlogShownIn } from '../state/groups.js';
import { goTo, spaceHref } from '../router.js';
import { requireAccount } from '../onboarding/guest.js';
import { setAfterSignIn } from '../account/auth-view.js';
import { isServerMode } from '../api/server-mode.js';
import { previewServerInvite, acceptServerInvite } from '../api/groups-api.js';
import { syncFromServer } from '../api/sync.js';

export function renderJoinPage(container, inviteCode) {
  const me = getCurrentUser();
  const group = findGroupByInviteCode(inviteCode);

  if (!group && isServerMode()) {
    renderServerJoinPage(container, inviteCode);
    return;
  }
  if (!group) {
    renderBrokenLink(container);
    return;
  }

  if (group.memberIds.includes(me.id)) {
    history.replaceState(null, '', spaceHref(group.id));
    goTo(spaceHref(group.id));
    return;
  }

  const count = getSpaceMembers(group).length;
  const signedOut = Boolean(me?.isGuest);
  const blogChoice = signedOut ? { element: null, shown: () => true } : blogJoinCheckbox(me); // show your blog to the members? (blog-choice.js)
  replaceChildren(container, h('div', { class: 'settings-section join-page' },
    h('p', { class: 'join-page__kicker' }, 'You’re invited to join'),
    h('div', { class: 'join-page__group' },
      h('span', { class: 'groups-menu__badge join-page__badge', 'aria-hidden': 'true' }, groupInitials(group.name)),
      h('div', {},
        h('h1', { class: 'join-page__name' }, group.name),
        h('p', { class: 'join-page__meta' }, `${group.groupType ? `${group.groupType} · ` : ''}${count} ${count === 1 ? 'member' : 'members'}`),
        group.description ? h('p', { class: 'join-page__description' }, group.description) : null)),
    blogChoice.element,
    h('div', { class: 'form-row' },
      h('button', {
        type: 'button',
        class: 'button button--primary',
        onClick: () => {
          // Not signed in: sign up (or in) first, then join and open the group.
          if (requireAccount({
            reason: `to join ${group.name}`,
            action: 'join',
            arrival: { source: 'group', spaceId: group.id },
            then: (newId) => { addMember(group.id, newId); history.replaceState(null, '', spaceHref(group.id)); },
          })) return;
          if (addMember(group.id, me.id, 'member', { via: 'link' }) === 'asked') {
            showToast(`We asked your parent if you can join ${group.name}.`);
            goTo('#groups');
            return;
          }
          setBlogShownIn(group.id, me.id, blogChoice.shown());
          showToast(`Welcome to ${group.name}!`);
          goTo(spaceHref(group.id));
        },
      }, icon('plus', 14), signedOut ? ' Create an account and join' : ` Join ${group.name}`),
      signedOut ? null : h('a', { href: '#', class: 'button button--quiet' }, 'Not now'))));
}

function renderBrokenLink(container, text = 'It may have been turned off, replaced with a new one, or expired. Ask whoever sent it for a fresh link.') {
  replaceChildren(container, h('div', { class: 'settings-section join-page' },
    h('h1', { class: 'settings-page__title' }, 'This invite link doesn’t work'),
    h('p', {}, text),
    h('p', {}, h('a', { href: '#groups' }, 'Go to your groups'))));
}

/** Open `href` in place of the invite (so Back doesn't come back to it). */
function openInstead(href) {
  history.replaceState(null, '', href);
  window.dispatchEvent(new HashChangeEvent('hashchange'));
}

/** The same page, for an invite to a group on the 3den server. */
async function renderServerJoinPage(container, inviteCode) {
  const shownFor = `#join-${inviteCode}`;
  const stillHere = () => container.isConnected && window.location.hash === shownFor;
  replaceChildren(container, h('div', { class: 'settings-section join-page' }, h('p', { class: 'settings-field__hint' }, 'Checking the invite link…')));
  let invite;
  try {
    invite = await previewServerInvite(inviteCode);
  } catch {
    if (stillHere()) renderBrokenLink(container, 'Couldn’t reach the 3den server to check it. Try again in a moment.');
    return;
  }
  if (!stillHere()) return;
  if (!invite) { renderBrokenLink(container); return; }
  const group = invite.space;
  if (invite.role) {
    // In it already: open it.
    await syncFromServer().catch(() => {});
    openInstead(spaceHref(group.id));
    return;
  }

  const me = getCurrentUser();
  const signedOut = !me || Boolean(me.isGuest);
  const count = invite.member_count;
  const access = group.visibility === 'public' ? 'Public group' : 'Private group';
  const button = h('button', {
    type: 'button',
    class: 'button button--primary',
    onClick: async () => {
      // Not signed in: make an account with this invite (it joins the group
      // too), or sign in and come back here to press Join.
      if (signedOut) {
        setAfterSignIn(`#join-${inviteCode}`, `Sign in to join ${group.name}, then you’ll be brought back here.`, { code: inviteCode, groupName: group.name });
        goTo('#signup');
        return;
      }
      button.disabled = true;
      const id = await acceptServerInvite(inviteCode);
      button.disabled = false;
      if (!id) return;
      showToast(`Welcome to ${group.name}!`);
      openInstead(spaceHref(id));
    },
  }, icon('plus', 14), signedOut ? ' Make an account to join' : ` Join ${group.name}`);

  replaceChildren(container, h('div', { class: 'settings-section join-page' },
    h('p', { class: 'join-page__kicker' }, invite.invited_by ? `${invite.invited_by.name} invited you to join` : 'You’re invited to join'),
    h('div', { class: 'join-page__group' },
      h('span', { class: 'groups-menu__badge join-page__badge', 'aria-hidden': 'true' }, groupInitials(group.name)),
      h('div', {},
        h('h1', { class: 'join-page__name' }, group.name),
        h('p', { class: 'join-page__meta' }, `${access} · ${count} ${count === 1 ? 'member' : 'members'}`),
        invite.description ? h('p', { class: 'join-page__description' }, invite.description) : null)),
    h('div', { class: 'form-row' },
      button,
      signedOut ? null : h('a', { href: '#', class: 'button button--quiet' }, 'Not now'))));
}
