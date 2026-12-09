// @ts-check
/**
 * messages-api.js — Messages and a group's Chat on the 3den server (Cycle 14).
 *
 * The Messages page and the Chat module work on local conversations, as
 * always (js/state/messages.js). Signed in to the server, this file:
 *
 *   loadConversations()          your conversations from the server, with
 *                                their unread counts (after signing in, and
 *                                after a live message)
 *   loadConversation(id)         one conversation's newest messages (when
 *                                it's opened, and after a live message)
 *   loadEarlier(id)              the messages before the ones shown
 *   loadChats(spaceId, [ids])    a group's Chat modules (their conversations)
 *   refreshConversation(id)      a live message said it changed
 *   startServerConversation(memberIds, name)   New message
 *   loadBlocks()                 who you blocked (Account → Blocked)
 *
 * Group chats on Home (Cycle 16), for the Dashboard's Group chats part:
 *
 *   loadHomeMessages()           the newest messages from all your groups'
 *                                chats together, into state.homeMessages
 *   loadEarlierHomeMessages()    the next page of them
 *   replyFromHome(message, text) a reply in that message's chat, quoting it
 *   showChatOnHome(id, shown)    show or hide a group's chat on your Home
 *
 * and, through the hooks in js/state/messages.js and js/state/blocks.js,
 * sends what you do: a message, an edit, a delete, a reaction, "read", a
 * rename, leaving, and blocking. The server's answer replaces the local
 * copy, so what shows is what the server kept.
 *
 * A server conversation in local state has `server: true`, the website's
 * kind ('direct', or 'group' for both small conversations and a group's
 * chat), `serverUnread` (the server's count), `serverLast` (its newest
 * message, before the messages are loaded), `loaded`, `serverMore` (earlier
 * messages to load) and `serverAllowed`. docs/dev_plan_3.md, Cycle 14's
 * design note, has the rest.
 */

import { api, ApiError } from './client.js';
import { putPeople, memberIdOf, accountIdOf } from './sync.js';
import { newId } from './events-api.js';
import { isServerPage, whenPageSaved } from './page-api.js';
import { changeState, getCurrentUser, getModule, getSpace, getState } from '../state/store.js';
import { connectMessagesServer, getConversation } from '../state/messages.js';
import { connectBlocksServer } from '../state/blocks.js';
import { showToast } from '../ui/toast.js';

const CHAT = 'chat';
const LIST_AFTER_MS = 300;

const ms = (iso) => (iso ? Date.parse(iso) : null);
const failed = (error, what) => showToast(error instanceof ApiError && error.status ? `${what}: ${error.message}` : `${what}: the 3den server didn’t answer.`);
const signedIn = () => Boolean(getCurrentUser()?.server);

// ─── The server's copy into local data ──────────────────────────────────────

/** A message from the server, in the website's shape. */
function toLocalMessage(m) {
  return {
    id: m.id,
    server: true,
    authorId: m.author ? memberIdOf(m.author.id) : null,
    body: m.body,
    createdAt: ms(m.created_at),
    editedAt: ms(m.edited_at),
    deleted: m.deleted,
    reactions: Object.fromEntries(m.reactions.map((r) => [r.emoji, r.people.map(memberIdOf)])),
    attachment: null,
    replyToId: m.reply_to?.id ?? null,
    // The quoted message, for when it isn't among the messages loaded.
    quote: m.reply_to ? {
      id: m.reply_to.id, authorId: m.reply_to.author ? memberIdOf(m.reply_to.author.id) : null,
      body: m.reply_to.body, deleted: m.reply_to.deleted, attachment: null,
    } : null,
    serverAllowed: m.allowed,
  };
}

/** Everyone a conversation (or its messages) mentions, so their names show. */
function peopleOf(c) {
  const people = new Map();
  for (const p of c.people ?? []) people.set(p.id, p);
  for (const m of [...(c.messages ?? []), ...(c.last_message ? [c.last_message] : [])]) {
    if (m.author) people.set(m.author.id, m.author);
    if (m.reply_to?.author) people.set(m.reply_to.author.id, m.reply_to.author);
  }
  return [...people.values()];
}

/** A conversation from the server (a brief one, or with messages), over what's here. */
function toLocalConversation(c, before = null) {
  const meId = getCurrentUser()?.id;
  const conversation = {
    ...(before ?? { messages: [], loaded: false, serverMore: false }),
    id: c.id,
    server: true,
    e2ee: false, // not end to end yet (Question 4): the server can read them
    kind: c.kind === 'direct' ? 'direct' : 'group',
    serverKind: c.kind,
    name: c.name,
    memberIds: c.people.map((p) => memberIdOf(p.id)),
    spaceId: c.space?.id ?? null,
    moduleId: c.module_id ?? null,
    createdAt: ms(c.created_at),
    readAt: { ...(before?.readAt ?? {}), ...(meId && c.read_at ? { [meId]: ms(c.read_at) } : {}) },
    serverUnread: c.unread,
    serverLast: c.last_message ? toLocalMessage(c.last_message) : null,
    serverAllowed: c.allowed,
    blockedByMe: c.blocked_by_me,
    onHome: c.on_home,
  };
  if (c.messages) {
    // The newest page; earlier pages already loaded stay above it.
    const page = c.messages.map(toLocalMessage);
    const first = page[0]?.createdAt ?? Infinity;
    const earlier = before?.loaded ? before.messages.filter((m) => m.server && m.createdAt < first) : [];
    conversation.messages = [...earlier, ...page];
    conversation.serverMore = earlier.length ? before.serverMore : c.more;
    conversation.loaded = true;
  }
  return conversation;
}

/** Put a conversation from the server into local state (in a changeState). */
function put(state, c) {
  putPeople(state, peopleOf(c));
  const list = state.conversations ?? [];
  const before = list.find((x) => x.id === c.id) ?? null;
  const local = toLocalConversation(c, before);
  state.conversations = before ? list.map((x) => (x.id === c.id ? local : x)) : [...list, local];
  return local;
}

/** Put one message from the server into its conversation (in a changeState). */
function putMessage(state, m) {
  const conversation = (state.conversations ?? []).find((c) => c.id === m.conversation_id);
  if (!conversation) return;
  putPeople(state, peopleOf({ messages: [m] }));
  const local = toLocalMessage(m);
  const index = conversation.messages.findIndex((x) => x.id === local.id);
  if (index >= 0) conversation.messages[index] = local;
  else conversation.messages.push(local);
  if (!conversation.serverLast || local.createdAt >= conversation.serverLast.createdAt) conversation.serverLast = local;
}

// ─── Loading ────────────────────────────────────────────────────────────────

/** Your conversations, with their unread counts. Ones you're no longer in go. */
export async function loadConversations() {
  if (!signedIn()) return;
  const meId = getCurrentUser()?.id;
  const found = await api('/v1/conversations');
  if (getCurrentUser()?.id !== meId) return;
  const listed = new Set(found.conversations.map((c) => c.id));
  changeState((state) => {
    state.conversations = (state.conversations ?? []).filter((c) => !c.server || listed.has(c.id));
    for (const c of found.conversations) put(state, c);
  }, 'messages');
}

let listTimer = null;
/** The list again, once for several live messages close together. */
function loadConversationsSoon() {
  clearTimeout(listTimer);
  listTimer = setTimeout(() => loadConversations().catch(() => {}), LIST_AFTER_MS);
}

/** One conversation's newest messages. */
export async function loadConversation(conversationId) {
  if (!signedIn()) return;
  let found;
  try {
    found = await api(`/v1/conversations/${conversationId}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      // Gone, or you left: take it off the list.
      changeState((state) => { state.conversations = (state.conversations ?? []).filter((c) => c.id !== conversationId); }, 'messages');
      return;
    }
    throw error;
  }
  changeState((state) => { put(state, found); }, 'messages');
}

/** The messages before the earliest one shown. */
export async function loadEarlier(conversationId) {
  const conversation = getConversation(conversationId);
  const first = conversation?.messages.find((m) => m.server);
  if (!conversation?.server || !first) return;
  const page = await api(`/v1/conversations/${conversationId}/messages?${new URLSearchParams({ before: first.id })}`);
  changeState((state) => {
    const now = (state.conversations ?? []).find((c) => c.id === conversationId);
    if (!now) return;
    putPeople(state, peopleOf({ messages: page.messages }));
    const have = new Set(now.messages.map((m) => m.id));
    now.messages = [...page.messages.map(toLocalMessage).filter((m) => !have.has(m.id)), ...now.messages];
    now.serverMore = page.more;
  }, 'messages');
}

/**
 * A group's Chat modules: each one's conversation (made on the server the
 * first time it's asked for), and the module pointing at it.
 * @param {string} spaceId
 * @param {string[] | null} [onlyIds]  just these modules (new ones on the page)
 */
export async function loadChats(spaceId, onlyIds = null) {
  const space = getSpace(spaceId);
  if (!isServerPage(space)) return;
  const modules = space.modules.filter((m) => m.type === CHAT && (!onlyIds || onlyIds.includes(m.id)));
  await Promise.all(modules.map((m) => loadChat(spaceId, m.id).catch(() => {})));
}

const chatsLoading = new Map(); // module id → its load, so redraws don't ask twice

/** One Chat module's conversation. */
export function loadChat(spaceId, moduleId) {
  if (!chatsLoading.has(moduleId)) {
    chatsLoading.set(moduleId, fetchChat(spaceId, moduleId).finally(() => chatsLoading.delete(moduleId)));
  }
  return chatsLoading.get(moduleId);
}

async function fetchChat(spaceId, moduleId) {
  await whenPageSaved(spaceId); // a new Chat must be on the server's page first
  let found;
  try {
    found = await api(`/v1/spaces/${spaceId}/chats/${encodeURIComponent(moduleId)}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return; // not on the server's page yet
    throw error;
  }
  changeState((state) => {
    put(state, found);
    const module = getModule(moduleId);
    if (module && module.data?.conversationId !== found.id) module.data = { ...module.data, conversationId: found.id, channels: [] };
  }, 'messages', 'layout');
}

/** A live message: this conversation changed (or a new one started). */
export async function refreshConversation(conversationId) {
  if (!signedIn()) return;
  if (getConversation(conversationId)?.loaded) await loadConversation(conversationId).catch(() => {});
  loadConversationsSoon();
  if (getState().homeMessages) loadHomeMessagesSoon();
}

/** A live message: you blocked or unblocked someone (on another screen). */
export function refreshAllConversations() {
  if (!signedIn()) return;
  loadBlocks().catch(() => {});
  loadConversationsSoon();
}

// ─── Group chats on Home (Cycle 16) ─────────────────────────────────────────

/** A message for Home: its chat's group, and whether it's unread. */
function toHomeMessage(m) {
  return {
    ...toLocalMessage(m),
    conversationId: m.conversation_id,
    spaceId: m.space.id,
    spaceName: m.space.name,
    unread: m.unread,
  };
}

/** The newest messages from your groups' chats, into state.homeMessages. */
export async function loadHomeMessages() {
  if (!signedIn()) return;
  const meId = getCurrentUser()?.id;
  const found = await api('/v1/me/group-messages');
  if (getCurrentUser()?.id !== meId) return;
  changeState((state) => {
    putPeople(state, peopleOf({ messages: found.messages }));
    // Earlier pages already loaded stay below the newest page.
    const page = found.messages.map(toHomeMessage);
    const last = page.at(-1)?.createdAt ?? -Infinity;
    const earlier = (state.homeMessages?.messages ?? []).filter((m) => m.createdAt < last);
    state.homeMessages = { messages: [...page, ...earlier], more: earlier.length ? state.homeMessages.more : found.more };
  }, 'messages');
}

let homeTimer = null;
/** Home's list again, once for several live messages close together. */
function loadHomeMessagesSoon() {
  clearTimeout(homeTimer);
  homeTimer = setTimeout(() => loadHomeMessages().catch(() => {}), LIST_AFTER_MS);
}

/** The messages before the oldest one on Home. */
export async function loadEarlierHomeMessages() {
  const last = getState().homeMessages?.messages.at(-1);
  if (!last) return;
  const found = await api(`/v1/me/group-messages?${new URLSearchParams({ before: last.id })}`);
  changeState((state) => {
    if (!state.homeMessages) return;
    putPeople(state, peopleOf({ messages: found.messages }));
    const have = new Set(state.homeMessages.messages.map((m) => m.id));
    state.homeMessages.messages.push(...found.messages.map(toHomeMessage).filter((m) => !have.has(m.id)));
    state.homeMessages.more = found.more;
  }, 'messages');
}

/**
 * Reply from Home: a message in the same group's chat, quoting it. Sending
 * marks the chat read up to the reply. Resolves to true once it's sent.
 */
export async function replyFromHome(message, text) {
  try {
    const sent = await api(`/v1/conversations/${message.conversationId}/messages`, {
      method: 'POST', body: { id: newId(), body: text.trim(), reply_to_id: message.id },
    });
    changeState((state) => { putMessage(state, sent); }, 'messages');
  } catch (error) {
    failed(error, 'Your reply wasn’t sent');
    return false;
  }
  await Promise.all([loadHomeMessages(), loadConversations()].map((p) => p.catch(() => {})));
  return true;
}

/** Show a group's chat on your Home, or hide it. */
export async function showChatOnHome(conversationId, shown) {
  try {
    const answer = await api(`/v1/conversations/${conversationId}/home`, { method: 'PUT', body: { shown } });
    changeState((state) => { put(state, answer); }, 'messages');
  } catch (error) {
    failed(error, shown ? 'Not shown on Home' : 'Not hidden from Home');
    return;
  }
  // Hiding takes its messages away; showing brings them back.
  changeState((state) => { if (state.homeMessages) state.homeMessages = { messages: [], more: false }; });
  await loadHomeMessages().catch(() => {});
}

// ─── Starting one ───────────────────────────────────────────────────────────

/**
 * New message: one person opens your direct conversation with them; several
 * start a small conversation. Resolves to its id.
 * @param {string[]} memberIds  everyone but you
 * @param {string} [name]
 */
export async function startServerConversation(memberIds, name = '') {
  const people = memberIds.map(accountIdOf).filter(Boolean);
  const found = await api('/v1/conversations', { method: 'POST', body: { id: newId(), people, name: name.trim() } });
  changeState((state) => { put(state, found); }, 'messages');
  return found.id;
}

// ─── Sending what you do ────────────────────────────────────────────────────

/** Changes being sent, per conversation, one at a time. */
const queues = new Map();

function inTurn(conversationId, job) {
  const next = (queues.get(conversationId) ?? Promise.resolve()).then(job).catch(() => {});
  queues.set(conversationId, next);
}

/** Send one change; put what the server answers back here. On a refusal, the server's copy shows again. */
function send(conversationId, what, path, method, body, putAnswer) {
  inTurn(conversationId, async () => {
    try {
      const answer = await api(path, { method, ...(body === undefined ? {} : { body }) });
      if (putAnswer && answer) changeState((state) => putAnswer(state, answer), 'messages');
    } catch (error) {
      failed(error, what);
      await loadConversation(conversationId).catch(() => {});
    }
  });
}

const messagePath = (id) => `/v1/messages/${id}`;

connectMessagesServer({
  newId,
  sent(conversationId, message) {
    const body = { id: message.id, body: message.body, ...(message.replyToId ? { reply_to_id: message.replyToId } : {}) };
    send(conversationId, 'Your message wasn’t sent', `/v1/conversations/${conversationId}/messages`, 'POST', body, putMessage);
  },
  edited(conversationId, messageId, text) {
    send(conversationId, 'Your edit wasn’t saved', messagePath(messageId), 'PATCH', { body: text }, putMessage);
  },
  deleted(conversationId, messageId) {
    send(conversationId, 'Not deleted', messagePath(messageId), 'DELETE', undefined, putMessage);
  },
  reacted(conversationId, messageId, emoji, on) {
    send(conversationId, 'The reaction wasn’t saved', `${messagePath(messageId)}/reactions`, 'PUT', { emoji, on }, putMessage);
  },
  read(conversationId, messageId) {
    send(conversationId, 'Not marked read', `/v1/conversations/${conversationId}/read`, 'PUT', { up_to: messageId }, (state, answer) => {
      const conversation = (state.conversations ?? []).find((c) => c.id === conversationId);
      if (conversation) conversation.serverUnread = answer.unread;
    });
  },
  renamed(conversationId, name) {
    send(conversationId, 'The name wasn’t saved', `/v1/conversations/${conversationId}`, 'PATCH', { name }, put);
  },
  left(conversationId) {
    send(conversationId, 'You didn’t leave', `/v1/conversations/${conversationId}/leave`, 'POST', undefined, null);
  },
});

// ─── Blocking ───────────────────────────────────────────────────────────────

/** Who you blocked, from the server, into your member record. */
export async function loadBlocks() {
  if (!signedIn()) return;
  const meId = getCurrentUser()?.id;
  const found = await api('/v1/me/blocks');
  if (getCurrentUser()?.id !== meId) return;
  changeState((state) => {
    putPeople(state, found.people);
    const me = state.members.find((m) => m.id === meId);
    if (me) me.blocked = found.people.map((p) => memberIdOf(p.id));
  }, 'account', 'messages');
}

connectBlocksServer((otherId, on) => {
  const accountId = accountIdOf(otherId);
  if (!signedIn() || !accountId) return;
  api(`/v1/me/blocks/${accountId}`, { method: 'PUT', body: { blocked: on } })
    .then(() => loadConversations())
    .catch((error) => { failed(error, on ? 'Not blocked' : 'Not unblocked'); loadBlocks().catch(() => {}); });
});
