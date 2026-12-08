// @ts-check
/**
 * live.js — live updates (Cycle 10): while you're signed in to the server,
 * one connection (a WebSocket to /api/v1/live) on which the server says
 * what changed, the moment it changes. The page then asks for that thing
 * through the usual API, which checks permission again.
 *
 *   {"t":"event","event":…,"space":…}   that event again (refreshServerEvent)
 *   {"t":"space","space":…}             your groups again (syncFromServer)
 *   {"t":"bell"}                        the bell's count (and its list, if open)
 *   {"t":"tasks","list":…,"space":…}    that list again (refreshTaskList, Cycle 11)
 *   {"t":"chat","conversation":…}       that conversation and the list again (Cycle 14)
 *   {"t":"chats"}                       the list again: you blocked or unblocked someone
 *   {"t":"bye"}, closed with 4401       signed out (here, or from another device)
 *
 * While you're editing an event, its updates wait until you save or cancel
 * (isBeingEdited in sync.js), so saving still says when someone else
 * changed it meanwhile.
 *
 * If the connection drops, it tries again after 1, 2, 5 and 10 seconds, then
 * every 30 seconds. Once it's back, everything is loaded again once, so
 * nothing that happened meanwhile is missed.
 *
 *   startLive({ onSignedOut })   after signing in (server-mode.js)
 *   stopLive()                   signing out
 *   isLive()                     connected right now
 */

import { syncFromServer, refreshServerEvent, isBeingEdited } from './sync.js';
import { checkUnread, loadServerNotifications, setLiveCheck } from './notifications-api.js';
import { areNotificationsOpen } from '../editor/notification-bell.js';
import { refreshTaskList } from './tasks-api.js';
import { refreshPage } from './page-api.js';
import { refreshBoard } from './boards-api.js';
import { refreshFiles } from './files-api.js';
import { refreshConversation, refreshAllConversations } from './messages-api.js';

const RETRY_AFTER_MS = [1000, 2000, 5000, 10_000, 30_000];
const SIGNED_OUT = 4401;
const OTHER_SITE = 4403;
/** Several group changes close together bring one sync. */
const SYNC_AFTER_MS = 300;

/** @type {WebSocket | null} */
let socket = null;
let wanted = false;
let tries = 0;
let connectedBefore = false;
/** @type {ReturnType<typeof setTimeout> | null} */
let retryTimer = null;
/** @type {ReturnType<typeof setTimeout> | null} */
let syncTimer = null;
let syncAgain = false;
let syncing = false;
let onSignedOut = () => {};
let watchingTab = false;

export const isLive = () => socket?.readyState === WebSocket.OPEN;
setLiveCheck(isLive);

/** @param {{ onSignedOut?: () => void }} [options] */
export function startLive({ onSignedOut: whenSignedOut = () => {} } = {}) {
  onSignedOut = whenSignedOut;
  wanted = true;
  connectedBefore = false;
  tries = 0;
  if (!watchingTab) {
    watchingTab = true;
    // Back to the tab with no connection (a laptop waking up): try now.
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible' && wanted && !socket) { tries = 0; connect(); }
    });
  }
  connect();
}

export function stopLive() {
  wanted = false;
  if (retryTimer) clearTimeout(retryTimer);
  retryTimer = null;
  const closing = socket;
  socket = null;
  closing?.close(1000);
}

function connect() {
  if (!wanted || socket) return;
  if (retryTimer) clearTimeout(retryTimer);
  retryTimer = null;
  const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
  const opened = new WebSocket(`${scheme}://${window.location.host}/api/v1/live`);
  socket = opened;
  opened.addEventListener('message', (message) => {
    let data;
    try { data = JSON.parse(message.data); } catch { return; }
    handle(data);
  });
  opened.addEventListener('close', (closed) => {
    if (socket !== opened) return; // stopped, or replaced
    socket = null;
    if (closed.code === SIGNED_OUT) { wanted = false; onSignedOut(); return; }
    if (closed.code === OTHER_SITE || !wanted) return;
    const wait = RETRY_AFTER_MS[Math.min(tries, RETRY_AFTER_MS.length - 1)];
    tries += 1;
    retryTimer = setTimeout(connect, wait);
  });
}

/** @param {any} data */
function handle(data) {
  switch (data?.t) {
    case 'hello':
      tries = 0;
      // Back after a drop: load everything once, for what happened meanwhile.
      if (connectedBefore) { syncSoon(); checkBell(); }
      connectedBefore = true;
      break;
    case 'event':
      refreshServerEvent(data.event, data.space).catch(() => {});
      break;
    case 'space':
      syncSoon();
      break;
    case 'bell':
      checkBell();
      break;
    case 'tasks':
      refreshTaskList(data.list, data.space ?? null).catch(() => {});
      break;
    case 'page':
      refreshPage(data.space).catch(() => {});
      break;
    case 'board':
    case 'forum':
      refreshBoard(data.space, data.module).catch(() => {});
      break;
    case 'files':
      refreshFiles(data.space, data.module).catch(() => {});
      break;
    case 'chat':
      refreshConversation(data.conversation).catch(() => {});
      break;
    case 'chats':
      refreshAllConversations();
      break;
    case 'bye': {
      // Signed out (here, or from another device). The close (4401) follows.
      wanted = false;
      const closing = socket;
      socket = null;
      closing?.close(1000);
      onSignedOut();
      break;
    }
    default:
      break; // something newer than this page: ignore it
  }
}

async function checkBell() {
  await checkUnread();
  if (areNotificationsOpen()) loadServerNotifications();
}

function syncSoon() {
  if (syncTimer) clearTimeout(syncTimer);
  syncTimer = setTimeout(async () => {
    syncTimer = null;
    // An edit is open: a full sync would replace the copy it started from. Wait.
    if (isBeingEdited()) { syncSoon(); return; }
    if (syncing) { syncAgain = true; return; }
    syncing = true;
    try {
      await syncFromServer();
    } catch {
      // Offline: the next message or reconnect tries again.
    } finally {
      syncing = false;
      if (syncAgain) { syncAgain = false; syncSoon(); }
    }
  }, SYNC_AFTER_MS);
}
