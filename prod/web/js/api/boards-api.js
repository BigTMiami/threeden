// @ts-check
/**
 * boards-api.js — a server group's Board and Forum (Cycle 13).
 *
 * The Board (module type 'announcements') and Forum modules work on local
 * data, as always (js/modules/announcements/, js/modules/forum/). On a group
 * the 3den server keeps, this file:
 *
 *   loadBoards(spaceId)        puts the server's posts and threads into the
 *                              page's Board and Forum modules (after the page
 *                              loads: sync.js and page-api.js)
 *   refreshBoard(spaceId, moduleId)   the same for one module, after a live
 *                              message (live.js); waits while you're typing
 *   watchBoardChanges()        from then on, each change made here is sent:
 *                              a post, an edit, a delete, a pin, a like,
 *                              "seen", a comment; a thread, a reply, follow,
 *                              and the Forum's settings
 *
 * The server's answer replaces the local copy, so what shows is what the
 * server kept. docs/dev_plan_3.md, Cycle 13's design note, has the details.
 */

import { api, ApiError } from './client.js';
import { putPeople, memberIdOf, isServerId } from './sync.js';
import { newId } from './events-api.js';
import { isServerPage, whenPageSaved } from './page-api.js';
import { changeState, getCurrentUser, getModule, getSpace, getSpaceOfModule, onModuleDataChange } from '../state/store.js';
import { normalizePost, PIN_DURATIONS } from '../modules/announcements/announcements-data.js';
import { normalizeThread } from '../modules/forum/forum-data.js';
import { showToast } from '../ui/toast.js';

const BOARD = 'announcements';
const FORUM = 'forum';

const ms = (iso) => (iso ? Date.parse(iso) : null);
const authorOf = (item) => (item.author ? memberIdOf(item.author.id) : null);
const failed = (error, what) => showToast(error instanceof ApiError && error.status ? `${what}: ${error.message}` : `${what}: the 3den server didn’t answer.`);

// ─── The server's copy into local data ──────────────────────────────────────

/** A post from the server, in the website's shape. */
function toLocalPost(p, meId) {
  return normalizePost({
    id: p.id, server: true, authorId: authorOf(p),
    title: p.title, body: p.body,
    pin: p.pinned_at ? { until: ms(p.pin_until), by: null, at: ms(p.pinned_at) } : null,
    toFeed: false,
    likes: p.liked_by.map(memberIdOf),
    createdAt: ms(p.created_at), editedAt: ms(p.edited_at),
    seenBy: p.seen ? [meId] : [],
    comments: p.comments.map((c) => ({ id: c.id, server: true, authorId: authorOf(c), body: c.body, createdAt: ms(c.created_at), editedAt: ms(c.edited_at) })),
    serverAllowed: p.allowed,
  });
}

/** A thread from the server, in the website's shape. */
function toLocalThread(t, meId) {
  return normalizeThread({
    id: t.id, server: true, authorId: authorOf(t),
    title: t.title, body: t.body, tag: t.tag,
    createdAt: ms(t.created_at), editedAt: ms(t.edited_at),
    pinned: t.pinned, locked: t.locked,
    followers: t.following ? [meId] : [],
    seenAt: t.seen_at ? { [meId]: ms(t.seen_at) } : {},
    replies: t.replies.map((r) => ({
      id: r.id, server: true, authorId: authorOf(r), body: r.body, parentId: r.parent_id, deleted: r.deleted,
      createdAt: ms(r.created_at), editedAt: ms(r.edited_at),
    })),
    serverAllowed: t.allowed,
  });
}

/** The people a Board or Forum mentions by author, so their names show. */
function peopleOf(items) {
  const people = new Map();
  for (const item of items) {
    if (item.author) people.set(item.author.id, item.author);
    for (const child of [...(item.comments ?? []), ...(item.replies ?? [])]) if (child.author) people.set(child.author.id, child.author);
  }
  return [...people.values()];
}

/** The Forum's settings, in the website's shape; what the server doesn't keep yet is off. */
const localSettings = (s, before = {}) => ({
  ...before,
  whoCanStart: s.who_can_start, whoCanReply: s.who_can_reply, notifyNewThreads: s.notify_new_threads, guidelines: s.guidelines,
  anonymous: false, requireApproval: false, qa: false, showInFeed: false, downvotes: false,
});

/** Put a Board or Forum from the server into its module (in a changeState). */
function putModule(state, module, found) {
  const meId = getCurrentUser()?.id;
  if (module.type === BOARD) {
    putPeople(state, peopleOf(found.posts));
    module.data = { ...module.data, posts: found.posts.map((p) => toLocalPost(p, meId)) };
  } else {
    putPeople(state, peopleOf(found.threads));
    module.data = {
      ...module.data,
      tags: found.settings.tags,
      settings: localSettings(found.settings, module.data?.settings),
      threads: found.threads.map((t) => toLocalThread(t, meId)),
    };
  }
  module.serverBoardAllowed = found.allowed;
}

const pathOf = (module, spaceId) => (module.type === BOARD ? `/v1/spaces/${spaceId}/boards/${encodeURIComponent(module.id)}` : `/v1/spaces/${spaceId}/forums/${encodeURIComponent(module.id)}`);

/** One Board or Forum, from the server. */
async function loadModule(spaceId, moduleId) {
  const module = getModule(moduleId);
  if (!module) return;
  let found;
  try {
    found = await api(pathOf(module, spaceId));
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return; // not on the server's page yet
    throw error;
  }
  putQuietly(moduleId, (state) => {
    const now = getModule(moduleId);
    if (now) putModule(state, now, found);
  });
}

/**
 * Every Board and Forum on a group's page, from the server.
 * @param {string} spaceId
 * @param {string[]} [onlyIds]  just these modules (new ones on the page)
 */
export async function loadBoards(spaceId, onlyIds = null) {
  const space = getSpace(spaceId);
  if (!isServerPage(space)) return;
  const modules = space.modules.filter((m) => (m.type === BOARD || m.type === FORUM) && (!onlyIds || onlyIds.includes(m.id)));
  await Promise.all(modules.map((m) => loadModule(spaceId, m.id).catch(() => {})));
}

// ─── Live updates ───────────────────────────────────────────────────────────

/** Is someone typing right now (a post, a comment, a reply)? */
function isTyping() {
  if (typeof document === 'undefined') return false;
  const el = /** @type {HTMLElement | null} */ (document.activeElement);
  return Boolean(el && (el.isContentEditable || el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && /** @type {HTMLInputElement} */ (el).type === 'text')));
}

const waiting = new Map(); // module id → space id
let typingWatch = null;

/** A Board or Forum changed on the server (a live message): load it again, once you stop typing. */
export async function refreshBoard(spaceId, moduleId) {
  if (!getCurrentUser()?.server) return;
  if (isTyping() || pending.has(moduleId)) {
    waiting.set(moduleId, spaceId);
    typingWatch ??= setInterval(() => {
      if (isTyping() || [...waiting.keys()].some((id) => pending.has(id))) return;
      const all = [...waiting];
      waiting.clear();
      clearInterval(typingWatch);
      typingWatch = null;
      for (const [id, space] of all) refreshBoard(space, id).catch(() => {});
    }, 1000);
    return;
  }
  await loadModule(spaceId, moduleId);
}

// ─── Sending changes ────────────────────────────────────────────────────────

/** Changes being sent, per module, one at a time; and how many are still going. */
const queues = new Map();
const inFlight = new Map();
const pending = { has: (moduleId) => (inFlight.get(moduleId) ?? 0) > 0 };

function inTurn(moduleId, job) {
  inFlight.set(moduleId, (inFlight.get(moduleId) ?? 0) + 1);
  const next = (queues.get(moduleId) ?? Promise.resolve()).then(job).catch(() => {});
  queues.set(moduleId, next);
  next.finally(() => inFlight.set(moduleId, inFlight.get(moduleId) - 1));
}

/**
 * What a Board or Forum shows, without the times that differ between this
 * browser and the server by a moment (when it was posted, seen or pinned).
 * When this doesn't change, the server's answer goes in without a redraw.
 */
const visible = (data) => JSON.stringify(data ?? null, (key, value) => (['createdAt', 'editedAt', 'seenAt', 'at', 'until'].includes(key) ? undefined : value));

/** Put the server's copy into a module (in a changeState), and redraw only if what shows changed. */
function putQuietly(moduleId, put) {
  const before = visible(getModule(moduleId)?.data);
  changeState(put);
  if (visible(getModule(moduleId)?.data) !== before) changeState(() => {}, 'account', 'layout');
}

/** Send one change; put what the server answers back here. On a refusal, the server's copy shows again. */
function send(module, spaceId, what, path, method, body, put) {
  inTurn(module.id, async () => {
    await whenPageSaved(spaceId); // a new Board or Forum must be on the server's page first
    try {
      const answer = await api(path, { method, ...(body === undefined ? {} : { body }) });
      if (put && answer) putQuietly(module.id, (state) => put(state, answer));
    } catch (error) {
      failed(error, what);
      await loadModule(spaceId, module.id).catch(() => {});
    }
  });
}

/** Put one post (or thread) from the server into its module. */
function putItem(moduleId, key, toLocal) {
  return (state, saved) => {
    const module = getModule(moduleId);
    if (!module) return;
    putPeople(state, peopleOf([saved]));
    const local = toLocal(saved, getCurrentUser()?.id);
    const items = module.data[key] ?? [];
    module.data = { ...module.data, [key]: items.some((i) => i.id === local.id) ? items.map((i) => (i.id === local.id ? local : i)) : [...items, local] };
  };
}

/** A new post, comment, thread or reply made here gets an id the server takes (a UUID). */
function serverId(list, raw) {
  if (isServerId(raw.id)) return raw;
  const item = { ...raw, id: newId() };
  const index = list.indexOf(raw);
  if (index !== -1) list[index] = item;
  return item;
}

/** The pin choice ('1w', 'forever', …) closest to a local pin. */
function pinChoice(pin) {
  if (!pin) return null;
  if (pin.until == null) return 'forever';
  const length = pin.until - (pin.at ?? Date.now());
  const timed = PIN_DURATIONS.filter((d) => d.ms != null);
  return timed.reduce((best, d) => (Math.abs(d.ms - length) < Math.abs(best.ms - length) ? d : best), timed[0]).id;
}

const pinKey = (pin) => (pin ? `${pin.at}:${pin.until}` : '');

function boardChanges(module, spaceId, before, after, meId) {
  const sends = [];
  const put = putItem(module.id, 'posts', toLocalPost);
  const posts = after.posts ?? [];
  const old = new Map((before?.posts ?? []).map((p) => [p.id, normalizePost(p)]));
  for (const raw of [...posts]) {
    const was = old.get(raw.id);
    if (!was) {
      if (raw.server) continue;
      const post = serverId(posts, raw);
      sends.push(() => send(module, spaceId, 'Your post wasn’t saved', `${pathOf(module, spaceId)}/posts`, 'POST', { id: post.id, title: post.title ?? '', body: post.body ?? '' }, put));
      if (post.pin) sends.push(() => send(module, spaceId, 'The pin wasn’t saved', `/v1/board-posts/${post.id}/pin`, 'PUT', { pin: pinChoice(post.pin) }, put));
      continue;
    }
    const p = normalizePost(raw);
    const url = `/v1/board-posts/${p.id}`;
    if (p.title !== was.title || p.body !== was.body) sends.push(() => send(module, spaceId, 'Your edit wasn’t saved', url, 'PATCH', { title: p.title, body: p.body }, put));
    if (pinKey(p.pin) !== pinKey(was.pin)) sends.push(() => send(module, spaceId, 'The pin wasn’t saved', `${url}/pin`, 'PUT', { pin: pinChoice(p.pin) }, put));
    if (p.likes.includes(meId) !== was.likes.includes(meId)) sends.push(() => send(module, spaceId, 'The like wasn’t saved', `${url}/like`, 'PUT', { like: p.likes.includes(meId) }, put));
    if (p.seenBy.includes(meId) !== was.seenBy.includes(meId)) sends.push(() => send(module, spaceId, 'Not marked', `${url}/seen`, 'PUT', { seen: p.seenBy.includes(meId) }, put));
    const oldComments = new Map(was.comments.map((c) => [c.id, c]));
    for (const c of [...p.comments]) {
      const before = oldComments.get(c.id);
      if (!before && !c.server) {
        const comment = serverId(raw.comments, c);
        sends.push(() => send(module, spaceId, 'Your comment wasn’t saved', `${url}/comments`, 'POST', { id: comment.id, body: comment.body }, put));
      } else if (before && before.body !== c.body) {
        sends.push(() => send(module, spaceId, 'Your edit wasn’t saved', `/v1/board-comments/${c.id}`, 'PATCH', { body: c.body }, put));
      }
    }
    for (const c of was.comments) {
      if (c.server && !p.comments.some((x) => x.id === c.id)) sends.push(() => send(module, spaceId, 'Not deleted', `/v1/board-comments/${c.id}`, 'DELETE', undefined, put));
    }
  }
  for (const was of old.values()) {
    if (was.server && !posts.some((p) => p.id === was.id)) sends.push(() => send(module, spaceId, 'Not deleted', `/v1/board-posts/${was.id}`, 'DELETE', undefined, null));
  }
  return sends;
}

/** The Forum's settings, as the server takes them. */
const serverSettings = (data) => {
  const s = data.settings ?? {};
  return { tags: data.tags ?? [], who_can_start: s.whoCanStart ?? 'everyone', who_can_reply: s.whoCanReply ?? 'everyone', notify_new_threads: Boolean(s.notifyNewThreads), guidelines: s.guidelines ?? '' };
};

function forumChanges(module, spaceId, before, after, meId) {
  const sends = [];
  const put = putItem(module.id, 'threads', toLocalThread);
  if (before && JSON.stringify(serverSettings(before)) !== JSON.stringify(serverSettings(after)) && module.serverBoardAllowed?.moderate) {
    sends.push(() => send(module, spaceId, 'The Forum’s settings weren’t saved', `${pathOf(module, spaceId)}/settings`, 'PUT', serverSettings(after),
      (state, found) => { const now = getModule(module.id); if (now) putModule(state, now, found); }));
  }
  const threads = after.threads ?? [];
  const old = new Map((before?.threads ?? []).map((t) => [t.id, normalizeThread(t)]));
  for (const raw of [...threads]) {
    const was = old.get(raw.id);
    if (!was) {
      if (raw.server) continue;
      const thread = serverId(threads, raw);
      sends.push(() => send(module, spaceId, 'Your thread wasn’t saved', `${pathOf(module, spaceId)}/threads`, 'POST', { id: thread.id, title: thread.title, body: thread.body ?? '', tag: thread.tag ?? '' }, put));
      continue;
    }
    const t = normalizeThread(raw);
    const url = `/v1/forum-threads/${t.id}`;
    const words = ['title', 'body', 'tag'].filter((k) => t[k] !== was[k]);
    const flags = ['pinned', 'locked'].filter((k) => Boolean(t[k]) !== Boolean(was[k]));
    if (words.length || flags.length) {
      const body = Object.fromEntries([...words.map((k) => [k, t[k]]), ...flags.map((k) => [k, Boolean(t[k])])]);
      sends.push(() => send(module, spaceId, 'Your change wasn’t saved', url, 'PATCH', body, put));
    }
    if (t.followers.includes(meId) !== was.followers.includes(meId)) sends.push(() => send(module, spaceId, 'Not saved', `${url}/follow`, 'PUT', { follow: t.followers.includes(meId) }, put));
    if ((t.seenAt[meId] ?? 0) > (was.seenAt[meId] ?? 0)) sends.push(() => send(module, spaceId, 'Not saved', `${url}/seen`, 'PUT', undefined, put));
    const oldReplies = new Map(was.replies.map((r) => [r.id, r]));
    for (const r of [...t.replies]) {
      const before = oldReplies.get(r.id);
      if (!before && !r.server) {
        const reply = serverId(raw.replies, r);
        const parent = reply.parentId && isServerId(reply.parentId) ? reply.parentId : null;
        sends.push(() => send(module, spaceId, 'Your reply wasn’t saved', `${url}/replies`, 'POST', { id: reply.id, body: reply.body, parent_id: parent }, put));
      } else if (before && !before.deleted && (r.deleted || before.body !== r.body)) {
        sends.push(() => (r.deleted
          ? send(module, spaceId, 'Not deleted', `/v1/forum-replies/${r.id}`, 'DELETE', undefined, put)
          : send(module, spaceId, 'Your edit wasn’t saved', `/v1/forum-replies/${r.id}`, 'PATCH', { body: r.body }, put)));
      }
    }
    for (const r of was.replies) {
      if (r.server && !r.deleted && !t.replies.some((x) => x.id === r.id)) sends.push(() => send(module, spaceId, 'Not deleted', `/v1/forum-replies/${r.id}`, 'DELETE', undefined, put));
    }
  }
  for (const was of old.values()) {
    if (was.server && !threads.some((t) => t.id === was.id)) sends.push(() => send(module, spaceId, 'Not deleted', `/v1/forum-threads/${was.id}`, 'DELETE', undefined, null));
  }
  return sends;
}

/** From now on, send each change made to a Board or Forum on a server group's page. */
export function watchBoardChanges() {
  onModuleDataChange((module, before, after) => {
    if (module.type !== BOARD && module.type !== FORUM) return;
    const space = getSpaceOfModule(module.id);
    const meId = getCurrentUser()?.id;
    if (!isServerPage(space) || !meId || !after) return;
    const sends = module.type === BOARD ? boardChanges(module, space.id, before, after, meId) : forumChanges(module, space.id, before, after, meId);
    for (const go of sends) go();
  });
}
