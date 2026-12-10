// @ts-check
/**
 * page-api.js — a server group's page, saved on the 3den server (Cycle 12).
 *
 * Before Cycle 12, a server group's page was built in each browser, and
 * changes to it stayed there. Now the server keeps one page for everyone:
 * its tabs, its cover, and its modules (Up next, Upcoming events, Calendar,
 * Tasks and Document). docs/dev_plan_3.md, Cycle 12's design note, has the
 * details.
 *
 *   applyPage(state, copy, page)   the server's page into a group's local copy
 *                                  (sync.js, after loading it)
 *   watchPageChanges()             from then on, changes made here are sent:
 *                                  the layout as one whole (PUT …/page), and
 *                                  a Document's words on their own
 *   refreshPage(spaceId)           the page again, after a live message
 *                                  (live.js) or deleting a list (tasks-api.js)
 *   SERVER_TYPES, isServerPage     what the module list may offer here
 *
 * Saving: the views change local data as always (js/state/store.js). After
 * each change, the page as it would be sent is compared with what the
 * server last had; if it differs, it's sent shortly after, with the version
 * it started from. Someone else saving first is a 409: their page shows,
 * and you're asked to make your change again.
 */

import { api, ApiError } from './client.js';
import { memberIdOf } from './sync.js';
import { ask } from './events-api.js';
import { listCreated, refreshTaskList } from './tasks-api.js';
import { loadBoards } from './boards-api.js';
import { loadFiles, openUrl } from './files-api.js';
import { loadChats } from './messages-api.js';
import {
  changeState, getState, getCurrentUser, getCurrentSpace, getMember, getModule, getSpace,
  getSpaceOfModule, getRows, onModuleDataChange, subscribe, HOME_TAB_ID,
} from '../state/store.js';
import { getModuleType } from '../modules/registry.js';
import { showToast } from '../ui/toast.js';

/** The module types the server keeps (the Board and Forum since Cycle 13, Files since 15, Chat since 14). */
export const SERVER_TYPES = ['upnext', 'events', 'calendar', 'todo', 'note', 'announcements', 'forum', 'vault', 'chat'];
/** What the module list offers on these pages: the Calendar is already there, and stays. */
export const OFFERED_TYPES = ['upnext', 'announcements', 'forum', 'chat', 'events', 'todo', 'note', 'vault'];

const SAVE_DELAY_MS = 400;
const DOCUMENT_DELAY_MS = 800;

/** Is this a group whose page the server keeps (one you're in)? */
export const isServerPage = (space) => Boolean(space?.server && space.kind === 'group' && !space.serverVisit);

/** What the server has of each page, as sent: space id → JSON. */
const onServer = new Map();
/** Saves waiting to go (space id → timer) and saves under way (space id → promise). */
const timers = new Map();
const saving = new Map();

/** Is a change to this page waiting to be sent, or being sent? (sync.js leaves the page alone meanwhile.) */
export const pageBusy = (spaceId) => timers.has(spaceId) || saving.has(spaceId);

/** Resolves once changes to this page are saved (a new Board's first post waits for its Board). */
export async function whenPageSaved(spaceId) {
  for (let tries = 0; pageBusy(spaceId) && tries < 50; tries += 1) {
    await (saving.get(spaceId) ?? new Promise((resolve) => setTimeout(resolve, 200)));
  }
}

// ─── The server's page into local data ──────────────────────────────────────

/**
 * Put the server's page into a group's local copy (in a changeState).
 * Modules already here keep their contents (events, tasks); new ones start
 * empty and are filled by sync.js and tasks-api.js.
 * @param {any} state
 * @param {any} copy
 * @param {any} page  GET /v1/spaces/{id}/page
 */
export function applyPage(state, copy, page) {
  copy.tabs = page.tabs.map((tab) => ({ id: tab.id, name: tab.name }));
  const old = new Map(copy.modules.map((m) => [m.id, m]));
  copy.modules = page.modules.map((m) => {
    const kept = old.get(m.id);
    const module = kept?.type === m.type ? kept : { id: m.id, type: m.type, data: getModuleType(m.type)?.createInitialData?.(state) ?? {} };
    Object.assign(module, { title: m.title, span: m.span, rows: m.rows });
    if (m.tab === HOME_TAB_ID) delete module.tabId;
    else module.tabId = m.tab;
    if (m.type === 'todo') { module.serverList = m.list_id; module.data ??= { tasks: [] }; }
    if (m.type === 'events') module.data = { events: [], ...module.data, ownEvents: false };
    if (m.type === 'note') putDocument(module, m.document);
    return module;
  });
  const cover = copy.appearance?.cover ?? {};
  copy.appearance = { ...copy.appearance, cover: localCover(page.cover, cover) };
  copy.serverPageVersion = page.version;
  copy.serverPageAllowed = page.allowed;
  onServer.set(copy.id, JSON.stringify(sentFrom(page)));
}

/**
 * A Document's words from the server, unless what's here is as new or newer.
 * @param {any} module
 * @param {any} doc
 * @param {{ force?: boolean }} [options]
 */
function putDocument(module, doc, { force = false } = {}) {
  if (!doc) return;
  const data = module.data ?? {};
  if (!force && (data.serverDocVersion ?? 0) >= doc.version) return;
  module.data = {
    ...data,
    title: doc.title,
    html: doc.html,
    serverDocVersion: doc.version,
    lastEditedBy: doc.edited_by ? memberIdOf(doc.edited_by.id) : (data.lastEditedBy ?? null),
    lastEditedAt: doc.edited_at ? Date.parse(doc.edited_at) : (data.lastEditedAt ?? null),
    updatedAt: doc.edited_at ? Date.parse(doc.edited_at) : (data.updatedAt ?? null),
  };
}

// ─── What's sent ────────────────────────────────────────────────────────────

/**
 * The server's cover, in the website's shape. An uploaded photo (Cycle 15)
 * is shown from its address on our server.
 */
function localCover(server, before = {}) {
  if (server.kind === 'preset') return { ...before, kind: 'preset', preset: server.preset, height: server.height };
  if (server.kind === 'photo' && server.file_id) {
    return { ...before, kind: 'image', image: openUrl(server.file_id), fileId: server.file_id, smallFileId: server.small_file_id ?? null, height: server.height };
  }
  return { ...before, kind: 'none', image: null, fileId: null, smallFileId: null };
}

/** The cover as the server takes it. */
function serverCover(cover) {
  const height = cover.height === 'tall' ? 'tall' : 'short';
  if (cover.kind === 'preset') return { kind: 'preset', preset: cover.preset ?? '', file_id: null, small_file_id: null, height };
  if (cover.kind === 'image' && cover.fileId) return { kind: 'photo', preset: '', file_id: cover.fileId, small_file_id: cover.smallFileId ?? null, height };
  return NO_COVER;
}

/** The page as it would be sent (PUT …/page, without the version). */
function pageOf(copy) {
  const tabs = (copy.tabs?.length ? copy.tabs : [{ id: HOME_TAB_ID, name: 'Home' }]).map((t) => ({ id: t.id, name: t.name }));
  return {
    tabs,
    cover: serverCover(copy.appearance?.cover ?? {}),
    modules: copy.modules
      // Every module the server sent is sent back, even a kind this code doesn't
      // know yet (a newer website or app added it), so saving never drops it.
      // A Tasks module whose list isn't made yet, or couldn't be, isn't sent.
      .filter((m) => m.type !== 'todo' || m.serverList)
      .map((m) => ({
        id: m.id, type: m.type, title: m.title ?? '', span: m.span, rows: m.rows ?? getRows(m),
        tab: m.tabId ?? HOME_TAB_ID, list_id: m.type === 'todo' ? m.serverList : null,
      })),
  };
}

const NO_COVER = { kind: 'none', preset: '', file_id: null, small_file_id: null, height: 'short' };

/** The same shape, from the server's page. */
function sentFrom(page) {
  return {
    tabs: page.tabs.map((t) => ({ id: t.id, name: t.name })),
    cover: serverCover(localCover(page.cover)),
    modules: page.modules.map((m) => ({ id: m.id, type: m.type, title: m.title, span: m.span, rows: m.rows, tab: m.tab, list_id: m.list_id ?? null })),
  };
}

// ─── Saving ─────────────────────────────────────────────────────────────────

/**
 * Send changes made here from now on: the layout (after any change to a
 * page, a tab, a name or the cover) and Documents' words.
 * @param {() => boolean} isConnected
 */
export function watchPageChanges(isConnected) {
  const notice = () => noticeChanges(isConnected);
  subscribe('layout', notice);
  subscribe('space', notice);
  subscribe('title', notice);
  onModuleDataChange((module, before, after) => {
    if (module.type !== 'note' || !isServerPage(getSpaceOfModule(module.id))) return;
    if (after?.html === before?.html && after?.title === before?.title) return;
    clearTimeout(documentTimers.get(module.id));
    documentTimers.set(module.id, setTimeout(() => { documentTimers.delete(module.id); sendDocument(module.id); }, DOCUMENT_DELAY_MS));
  });
}

/** @param {() => boolean} isConnected */
function noticeChanges(isConnected) {
  if (!getCurrentUser()?.server) return;
  for (const space of getState().spaces) {
    if (!isServerPage(space) || !onServer.has(space.id)) continue;
    if (JSON.stringify(pageOf(space)) === onServer.get(space.id)) continue;
    // Members who can't change the page never send it; the server's copy shows again.
    if (!space.serverPageAllowed?.edit && !space.serverPageAllowed?.customize) {
      refreshPage(space.id).catch(() => {});
      continue;
    }
    if (!isConnected()) {
      showToast('Couldn’t reach the 3den server, so your change to the page wasn’t saved.');
      refreshPage(space.id).catch(() => {});
      continue;
    }
    clearTimeout(timers.get(space.id));
    timers.set(space.id, setTimeout(() => { timers.delete(space.id); save(space.id); }, SAVE_DELAY_MS));
  }
}

/** Saves of one page take turns. @param {string} spaceId */
function save(spaceId) {
  const before = saving.get(spaceId) ?? Promise.resolve();
  const turn = before.then(() => sendPage(spaceId)).catch(() => {}).finally(() => {
    if (saving.get(spaceId) === turn) saving.delete(spaceId);
  });
  saving.set(spaceId, turn);
  return turn;
}

/** @param {string} spaceId */
async function sendPage(spaceId) {
  const first = getSpace(spaceId);
  if (!isServerPage(first)) return;
  // A new Tasks module's list must be on the server first.
  await Promise.all(first.modules.filter((m) => m.serverList).map((m) => listCreated(m.serverList)));
  const space = getSpace(spaceId);
  if (!isServerPage(space)) return;
  const body = pageOf(space);
  if (JSON.stringify(body) === onServer.get(spaceId)) return;
  try {
    const page = await api(`/v1/spaces/${spaceId}/page`, { method: 'PUT', body: { version: space.serverPageVersion, ...body } });
    changeState(() => {
      const copy = getSpace(spaceId);
      if (!copy) return;
      copy.serverPageVersion = page.version;
      copy.serverPageAllowed = page.allowed;
    });
    onServer.set(spaceId, JSON.stringify(sentFrom(page)));
  } catch (error) {
    if (error instanceof ApiError && error.status === 409 && error.data?.page) {
      showPage(spaceId, error.data.page);
      showToast('Someone else changed this page at the same time. This is their version: make your change again.');
      return;
    }
    const why = error instanceof ApiError && error.status ? error.message : 'the 3den server didn’t answer';
    showToast(`That change to the page wasn’t saved: ${why}`);
    await refreshPage(spaceId).catch(() => {});
  }
}

/** Show the server's page, and fill new modules. */
function showPage(spaceId, page) {
  const newLists = page.modules.filter((m) => m.list_id && !getModule(m.id)).map((m) => m.list_id);
  const newBoards = page.modules.filter((m) => (m.type === 'announcements' || m.type === 'forum') && !getModule(m.id)).map((m) => m.id);
  const newFiles = page.modules.filter((m) => m.type === 'vault' && !getModule(m.id)).map((m) => m.id);
  const newChats = page.modules.filter((m) => m.type === 'chat' && !getModule(m.id)).map((m) => m.id);
  changeState((state) => {
    const copy = getSpace(spaceId);
    if (copy) applyPage(state, copy, page);
  }, 'space', 'layout');
  if (newLists.length) refreshTaskList(newLists[0], spaceId).catch(() => {});
  if (newBoards.length) loadBoards(spaceId, newBoards).catch(() => {});
  if (newFiles.length) loadFiles(spaceId, newFiles).catch(() => {});
  if (newChats.length) loadChats(spaceId, newChats).catch(() => {});
}

// ─── A Document's words ─────────────────────────────────────────────────────

const documentTimers = new Map();

/** @param {string} moduleId */
async function sendDocument(moduleId, tries = 0) {
  const space = getSpaceOfModule(moduleId);
  if (!isServerPage(space)) return;
  // A new Document goes on the server's page first.
  await (saving.get(space.id) ?? Promise.resolve());
  const module = getModule(moduleId);
  if (!module) return;
  const sent = { title: module.data?.title ?? '', html: module.data?.html ?? '' };
  try {
    const doc = await api(`/v1/spaces/${space.id}/page/modules/${encodeURIComponent(moduleId)}/document`, {
      method: 'PUT', body: { version: module.data?.serverDocVersion ?? 1, ...sent },
    });
    // Words typed while it was sending stay; they go next time.
    changeState(() => { module.data = { ...module.data, serverDocVersion: doc.version }; });
  } catch (error) {
    if (error instanceof ApiError && error.status === 404 && tries < 5) {
      setTimeout(() => sendDocument(moduleId, tries + 1), 1000); // its page isn't saved yet
      return;
    }
    if (error instanceof ApiError && error.status === 409 && error.data?.document) {
      await documentClash(moduleId, error.data.document);
      return;
    }
    const why = error instanceof ApiError && error.status ? error.message : 'the 3den server didn’t answer';
    showToast(`Your writing wasn’t saved: ${why}`);
  }
}

/** Someone else saved the Document first: keep yours, or use theirs. */
async function documentClash(moduleId, theirs) {
  const who = theirs.edited_by?.name?.split(' ')[0] ?? 'Someone';
  const choice = await ask({
    title: 'Someone else changed this Document',
    text: `${who} saved a change while you were writing. Keep yours (theirs is replaced), or use theirs (yours is lost)?`,
    choices: [{ id: 'mine', label: 'Keep mine', primary: true }, { id: 'theirs', label: 'Use theirs' }],
  });
  const module = getModule(moduleId);
  if (!module) return;
  if (choice === 'mine') {
    changeState(() => { module.data = { ...module.data, serverDocVersion: theirs.version }; });
    sendDocument(moduleId);
  } else {
    changeState(() => putDocument(module, theirs, { force: true }), 'layout');
  }
}

// ─── Live updates ───────────────────────────────────────────────────────────

/** Is someone typing on this page right now (a Document, a name, a tab)? */
function isTyping() {
  if (typeof document === 'undefined') return false;
  const el = /** @type {HTMLElement | null} */ (document.activeElement);
  return Boolean(el && (el.isContentEditable || el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && /** @type {HTMLInputElement} */ (el).type === 'text')));
}

const waitingToRefresh = new Set();
let typingWatch = null;

/**
 * The page again (a live message said it changed, or a list was deleted).
 * Waits while you're typing, and while your own change is being saved.
 * @param {string} spaceId
 */
export async function refreshPage(spaceId) {
  const space = getSpace(spaceId);
  if (!isServerPage(space) || !getCurrentUser()?.server) return;
  if (isTyping() || pageBusy(spaceId)) {
    waitingToRefresh.add(spaceId);
    typingWatch ??= setInterval(() => {
      if (isTyping() || [...waitingToRefresh].some(pageBusy)) return;
      const all = [...waitingToRefresh];
      waitingToRefresh.clear();
      clearInterval(typingWatch);
      typingWatch = null;
      for (const id of all) refreshPage(id).catch(() => {});
    }, 1000);
    return;
  }
  const page = await api(`/v1/spaces/${spaceId}/page`);
  const copy = getSpace(spaceId);
  if (!copy || pageBusy(spaceId)) return;
  if (page.version === copy.serverPageVersion) {
    // The layout is as it was (your own save, say): only Documents may have changed.
    changeState(() => {
      for (const m of page.modules) {
        const module = getModule(m.id);
        if (m.type === 'note' && module) putDocument(module, m.document);
      }
    }, 'layout');
    return;
  }
  const before = new Set(copy.modules.map((m) => m.id));
  showPage(spaceId, page);
  tellWhatWasAdded(spaceId, page, before);
}

/** "Maya added “Chores” to this page", so a module added below the fold isn't missed (docs/Feedback.md). */
function tellWhatWasAdded(spaceId, page, before) {
  const by = page.updated_by;
  if (!by || memberIdOf(by.id) === getCurrentUser()?.id || getCurrentSpace()?.id !== spaceId) return;
  const added = page.modules.filter((m) => !before.has(m.id));
  if (!added.length) return;
  const who = getMember(memberIdOf(by.id))?.name?.split(' ')[0] ?? by.name.split(' ')[0];
  const tab = added[0].tab === HOME_TAB_ID ? null : page.tabs.find((t) => t.id === added[0].tab)?.name;
  const what = added.length === 1 ? `“${added[0].title}”` : `${added.length} modules`;
  showToast(`${who} added ${what} to ${tab ? `the ${tab} tab` : 'this page'}.`);
}
