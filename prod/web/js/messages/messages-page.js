// @ts-check
/**
 * messages-page.js — Messages (#messages, or #messages-<id> for one conversation).
 *
 *   Messages                                              [ + New message ]
 *   ┌ conversations ───────────────┐ ┌ Anna A ──────────────────────────────┐
 *   │ [ Search ]                   │ │                                      │
 *   │ (AA) Anna A          9:14am  │ │  (the conversation: thread-view.js)  │
 *   │      Who's around Sat…   (2) │ │                                      │
 *   │ [237] 237 Hart Street · Chat │ │                                      │
 *   │      Leo: I'll bring…        │ │                                      │
 *   └──────────────────────────────┘ └──────────────────────────────────────┘
 *
 * Group chats that belong to a group's Chat module are listed here too:
 * they're the same conversation (see js/state/messages.js). Their header
 * links to the group's homepage.
 *
 * On a phone, the list and the conversation take turns filling the screen.
 *
 * Signed in to the 3den server (Cycle 14), the list is the server's
 * (js/api/messages-api.js), and New message starts the conversation there.
 * A direct conversation's header has Block.
 */

import { openMessage } from '../state/e2ee.js';
import { h, replaceChildren, debounce } from '../ui/dom.js';
import { icon } from '../ui/icons.js';
import { avatar, avatarStack } from '../ui/avatar.js';
import { showToast } from '../ui/toast.js';
import { createPeopleSearch } from '../ui/people-search.js';
import { timeAgo } from '../utils/dates.js';
import { groupMini } from '../ui/mini-picture.js';
import { getCurrentUser, getMember, getSpace, subscribe } from '../state/store.js';
import {
  getConversation, getConversationsFor, conversationTitle, conversationMemberIds, lastMessage, messagePreview, unreadCount,
  openDirectConversation, createGroupConversation, renameConversation, leaveConversation,
} from '../state/messages.js';
import { createThreadView } from './thread-view.js';
import { messageablePeople, suggestedIds, recipientContext } from './recipients.js';
import { goTo, spaceHref, blogHref } from '../router.js';
import { usesSocial } from '../state/friends.js';
import { setBlocked } from '../state/blocks.js';
import { isServerMode } from '../api/server-mode.js';
import { startServerConversation } from '../api/messages-api.js';

const SEARCH_DELAY_MS = 150;

/** The page keeps one thread open at a time; closing the page stops it listening. */
let openThread = null;
let stopListening = null;

export function messagesHref(conversationId = null) {
  return conversationId ? `#messages-${conversationId}` : '#messages';
}

export function clearMessagesPage() {
  openThread?.destroy();
  openThread = null;
  stopListening?.();
  stopListening = null;
}

/**
 * @param {HTMLElement} container
 * @param {string|null} conversationId  the open conversation, or null
 * @param {boolean}     isComposing     true for "New message"
 */
export function renderMessagesPage(container, conversationId, isComposing = false) {
  clearMessagesPage();
  const me = getCurrentUser();
  let search = '';

  // A conversation you're not in (or that's gone) shows the list only.
  const conversation = conversationId ? getConversation(conversationId) : null;
  const isOpen = Boolean(conversation && conversationMemberIds(conversation).includes(me.id));

  const listElement = h('ul', { class: 'conversations__list' });

  function drawList() {
    const query = search.trim().toLowerCase();
    const conversations = getConversationsFor(me.id)
      .filter((c) => !query || conversationTitle(c, me.id).toLowerCase().includes(query)
        || c.messages.some((m) => (openMessage(m)?.body ?? '').toLowerCase().includes(query)));

    replaceChildren(listElement, conversations.length
      ? conversations.map((c) => renderConversationRow(c, me, c.id === conversationId))
      : h('li', { class: 'module-empty conversations__empty' }, query ? 'No conversations match.' : 'No conversations yet.'));
  }

  const sidebar = h('aside', { class: 'conversations', 'aria-label': 'Conversations' },
    h('label', { class: 'page-search conversations__search' }, icon('search', 16), h('input', {
      type: 'search',
      class: 'input page-search__input',
      placeholder: 'Search messages',
      'aria-label': 'Search messages',
      onInput: debounce((event) => { search = event.target.value; drawList(); }, SEARCH_DELAY_MS),
    })),
    listElement,
  );

  const main = h('section', { class: 'messages-page__main' });
  if (isComposing) {
    main.append(renderNewConversation(me));
  } else if (isOpen) {
    openThread = createThreadView(conversation.id);
    main.append(renderThreadHeader(conversation, me, () => renderMessagesPage(container, conversationId)), openThread.element);
  } else {
    main.append(h('div', { class: 'messages-page__placeholder' },
      icon('forum', 32),
      h('p', {}, 'Pick a conversation, or start a new one.'),
      h('a', { class: 'button button--primary', href: '#messages-new' }, icon('plus', 14), ' New message')));
  }

  replaceChildren(container,
    h('header', { class: 'messages-page__header' },
      h('h1', { class: 'messages-page__title' }, 'Messages'),
      h('a', { class: 'button button--primary', href: '#messages-new' }, icon('plus', 14), ' New message'),
    ),
    h('div', { class: `messages-page${isOpen || isComposing ? ' has-open-thread' : ''}` }, sidebar, main),
  );

  drawList();
  // Keep the list's unread counts and order fresh as messages come and go.
  stopListening = subscribe('messages', () => { if (container.isConnected) drawList(); });
  if (isOpen) requestAnimationFrame(() => openThread?.focus());
}

// ─── The conversation list ───────────────────────────────────────────────────

function renderConversationRow(conversation, me, isCurrent) {
  const last = lastMessage(conversation);
  const unread = unreadCount(conversation, me.id);
  const author = last ? getMember(last.authorId) : null;
  const preview = !last ? 'No messages yet'
    : last.deleted ? 'Message deleted'
      : `${last.authorId === me.id ? 'You' : author?.name.split(' ')[0] ?? 'Someone'}: ${messagePreview(last)}`;

  return h('li', {},
    h('a', {
      href: messagesHref(conversation.id),
      class: `conversation-row${isCurrent ? ' is-current' : ''}${unread ? ' is-unread' : ''}`,
      'aria-current': isCurrent ? 'page' : null,
    },
      conversationPicture(conversation, me),
      h('span', { class: 'conversation-row__text' },
        h('span', { class: 'conversation-row__title' }, conversationTitle(conversation, me.id)),
        h('span', { class: 'conversation-row__preview' }, preview)),
      h('span', { class: 'conversation-row__side' },
        last ? h('span', { class: 'conversation-row__time' }, timeAgo(last.createdAt)) : null,
        unread ? h('span', { class: 'unread-badge', 'aria-label': `${unread} unread` }, String(unread)) : null),
    ),
  );
}

/** A direct conversation shows the other person; a group chat its group's badge or its people. */
function conversationPicture(conversation, me) {
  if (conversation.kind === 'direct') {
    const otherId = conversation.memberIds.find((id) => id !== me.id) ?? me.id;
    return avatar(getMember(otherId), 36);
  }
  if (conversation.spaceId) {
    // The group's small picture (Cycle 18): its cover, or its initials.
    return groupMini(getSpace(conversation.spaceId) ?? { id: conversation.spaceId, name: '?' }, { size: 36 });
  }
  const others = conversationMemberIds(conversation).filter((id) => id !== me.id).map(getMember).filter(Boolean);
  return h('span', { class: 'conversation-row__stack' }, avatarStack(others, 24, 2));
}

// ─── The open conversation's header ──────────────────────────────────────────

/**
 * In a direct conversation, the other person's name, underlined, links to
 * their blog (unless they've turned blogs off). Null for group conversations.
 */
function directTitle(conversation, me) {
  if (conversation.kind !== 'direct') return null;
  const other = conversationMemberIds(conversation).map(getMember).find((m) => m && m.id !== me.id);
  if (!other || !usesSocial(other.id)) return null;
  return h('a', { href: blogHref(other), class: 'thread-header__person', title: `Visit ${other.name.split(' ')[0]}’s blog` }, other.name);
}

function renderThreadHeader(conversation, me, redraw) {
  const members = conversationMemberIds(conversation).map(getMember).filter(Boolean);
  const space = conversation.spaceId ? getSpace(conversation.spaceId) : null;

  const details = conversation.kind === 'direct'
    ? `@${members.find((m) => m.id !== me.id)?.username ?? me.username}`
    : space
      ? `Everyone in ${space.name} · ${members.length} people`
      : `${members.length} people`;

  return h('header', { class: 'thread-header' },
    h('a', { class: 'link-button thread-header__back', href: messagesHref() }, icon('arrowLeft', 14), ' All messages'),
    h('div', { class: 'thread-header__title-row' },
      h('h2', { class: 'thread-header__title' }, directTitle(conversation, me) ?? conversationTitle(conversation, me.id)),
      conversation.kind === 'direct' ? null : avatarStack(members, 24, 6),
    ),
    h('p', { class: 'thread-header__details' },
      details,
      space ? [' · ', h('a', { href: spaceHref(space.id) }, 'Open the group’s homepage')] : null,
      conversation.kind === 'direct' ? blockButton(conversation, me) : null,
      conversation.kind === 'group' && !space ? [
        ' · ',
        h('button', {
          type: 'button',
          class: 'link-button',
          onClick: () => {
            const input = h('input', { type: 'text', class: 'input input--compact', value: conversation.name, placeholder: 'Name this conversation', 'aria-label': 'Conversation name' });
            const form = h('form', {
              class: 'thread-header__rename',
              onSubmit: (event) => {
                event.preventDefault();
                renameConversation(conversation.id, input.value);
                redraw();
              },
            }, input, h('button', { type: 'submit', class: 'button button--small' }, 'Save'));
            document.querySelector('.thread-header__details')?.replaceWith(form);
            input.focus();
          },
        }, 'Rename'),
        ' · ',
        h('button', {
          type: 'button',
          class: 'link-button link-button--danger',
          onClick: () => {
            leaveConversation(conversation.id, me.id);
            goTo(messagesHref());
            showToast('You left the conversation.');
          },
        }, 'Leave'),
      ] : null,
    ),
  );
}

/** "· Block": hides this conversation and stops messages both ways (they aren't told). */
function blockButton(conversation, me) {
  const other = getMember(conversation.memberIds.find((id) => id !== me.id));
  if (!other) return null;
  const first = other.name.split(' ')[0];
  return [' · ', h('button', {
    type: 'button',
    class: 'link-button link-button--danger',
    onClick: () => {
      if (!window.confirm(`Block ${other.name}? Neither of you can message the other, and this conversation is hidden until you unblock ${first} (Account → Privacy). ${first} isn’t told.`)) return;
      setBlocked(me.id, other.id, true);
      goTo(messagesHref());
      showToast(`Blocked ${other.name}.`);
    },
  }, 'Block')];
}

// ─── New message ─────────────────────────────────────────────────────────────

/**
 * "To": search by name or @username and pick one person for a direct
 * message, or several for a group conversation (people-search.js).
 */
function renderNewConversation(me) {
  const people = messageablePeople(me);
  let chosen = [];

  const nameField = h('label', { class: 'settings-field', hidden: true },
    h('span', { class: 'settings-field__label' }, 'Name (optional)'),
    h('input', { type: 'text', class: 'input', placeholder: 'e.g. Saturday ride', 'aria-label': 'Conversation name' }));
  const error = h('p', { class: 'form-error', role: 'alert' });
  const to = people.length ? createPeopleSearch({
    people,
    suggestedIds: suggestedIds(me),
    describe: (person) => recipientContext(me, person),
    label: 'To',
    emptyHint: 'You can message people in your groups, and your friends.',
    onChange: (ids) => {
      chosen = ids;
      nameField.hidden = chosen.length < 2;
      error.textContent = '';
    },
  }) : null;

  const form = h('form', {
    class: 'new-conversation',
    onSubmit: (event) => {
      event.preventDefault();
      if (chosen.length === 0) {
        error.textContent = 'Choose at least one person.';
        to?.focus();
        return;
      }
      const name = nameField.querySelector('input').value;
      if (isServerMode()) {
        // The server starts it (or finds your direct conversation), then it opens.
        const button = /** @type {HTMLButtonElement} */ (form.querySelector('button[type="submit"]'));
        button.disabled = true;
        startServerConversation(chosen, chosen.length > 1 ? name : '')
          .then((id) => goTo(messagesHref(id)))
          .catch((failure) => {
            button.disabled = false;
            error.textContent = failure?.message && failure.status ? failure.message : 'The 3den server didn’t answer. Try again.';
          });
        return;
      }
      const conversation = chosen.length === 1
        ? openDirectConversation(me.id, chosen[0])
        : createGroupConversation({ name, memberIds: [me.id, ...chosen] });
      goTo(messagesHref(conversation.id));
    },
  },
    h('h2', { class: 'thread-header__title' }, 'New message'),
    h('div', { class: 'settings-field' },
      h('span', { class: 'settings-field__label' }, 'To'),
      to ? to.element : h('p', { class: 'module-empty' }, 'Join a group or add a friend to message them.'),
      h('span', { class: 'settings-field__hint' }, 'One person starts a direct message; two or more start a group conversation.')),
    nameField,
    error,
    h('div', { class: 'form-row' },
      h('button', { type: 'submit', class: 'button button--primary' }, 'Start conversation'),
      h('a', { class: 'button button--quiet', href: messagesHref() }, 'Cancel')),
  );
  // Ready to type a name (not on phones, where the keyboard would cover the page).
  if (to && window.matchMedia('(min-width: 641px)').matches) requestAnimationFrame(() => to.focus());
  return form;
}
