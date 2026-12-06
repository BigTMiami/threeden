// @ts-check
/**
 * notifications-api.js — the bell in server mode (Cycle 9).
 *
 * In server mode the bell shows the server's notifications, not this
 * browser's own (js/state/notifications.js). The server groups them already
 * (the three-day rule), so the website and the iPhone app show the same
 * lines.
 *
 *   startNotificationChecks()    asks for the unread count now, then every
 *                                5 minutes while the tab is in front, and as
 *                                soon as you come back to the tab
 *   loadServerNotifications()    the list, when the bell opens
 *   markServerLineRead(line)     clicking a line marks all its rows read
 *   markAllServerRead()
 *   serverUnread(), serverLines(), serverBellLoaded()   what the bell draws
 *   forgetServerNotifications()  signing out
 *   serverNotificationSettings(), saveServerNotificationSettings(changes)
 *   muteServerGroup(spaceId, muted)
 *
 * The live connection (js/api/live.js, Cycle 10) says at once when your
 * notifications change; the 5-minute check is in case it dies quietly.
 * Without it, a rising unread count means something happened in your
 * groups, so your groups are synced too.
 *
 *   setLiveCheck(isLive)         live.js says whether it's connected
 */

import { api } from './client.js';
import { changeState, getCurrentUser } from '../state/store.js';
import { syncFromServer } from './sync.js';

const CHECK_EVERY_MS = 5 * 60_000;

/** Is the live connection up? (Set by live.js; this file can't import it.) */
let isLive = () => false;
/** @param {() => boolean} check */
export function setLiveCheck(check) { isLive = check; }

/** @type {any[]} the server's lines, newest first */
let lines = [];
let unread = 0;
let loaded = false;
let started = false;
/** @type {{ email: 'on' | 'off', push: 'needs' | 'all' } | null} */
let settings = null;

export const serverUnread = () => unread;
export const serverLines = () => lines;
export const serverBellLoaded = () => loaded;

/** Signed in with a server account (not a demo one). */
const signedIn = () => Boolean(getCurrentUser()?.server);

/** Tell the bell (and anything else showing the count) to redraw. */
function redraw() {
  changeState(() => {}, 'notifications');
}

/** Ask for the unread count. If it went up, sync your groups too. */
export async function checkUnread() {
  if (!signedIn()) return;
  try {
    const { count } = await api('/v1/me/notifications/unread-count');
    if (count === unread) return;
    const more = count > unread;
    unread = count;
    redraw();
    if (more) {
      loaded = false; // the list is out of date; the bell reloads it when it opens
      // Live, the changes themselves come as they happen (live.js).
      if (!isLive()) syncFromServer().catch(() => {});
    }
  } catch {
    // Offline, or signed out elsewhere: try again next time.
  }
}

/** Start checking (once; it keeps going until the page closes). */
export function startNotificationChecks() {
  checkUnread();
  if (started) return;
  started = true;
  setInterval(() => {
    if (document.visibilityState === 'visible') checkUnread();
  }, CHECK_EVERY_MS);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') checkUnread();
  });
}

export async function loadServerNotifications() {
  if (!signedIn()) return;
  try {
    const page = await api('/v1/me/notifications');
    lines = page.lines;
    unread = lines.filter((line) => !line.read).length;
    loaded = true;
    redraw();
  } catch (error) {
    console.warn('[3den] Couldn’t load notifications:', error);
  }
}

/** @param {{ ids: string[], read: boolean }} line */
export async function markServerLineRead(line) {
  if (line.read) return;
  line.read = true;
  unread = Math.max(0, unread - 1);
  redraw();
  try {
    ({ count: unread } = await api('/v1/me/notifications/read', { method: 'POST', body: { ids: line.ids } }));
    redraw();
  } catch { /* it stays unread on the server; the next check puts the count right */ }
}

export async function markAllServerRead() {
  for (const line of lines) line.read = true;
  unread = 0;
  redraw();
  await api('/v1/me/notifications/read-all', { method: 'POST' }).catch(() => {});
}

export function forgetServerNotifications() {
  lines = [];
  unread = 0;
  loaded = false;
  settings = null;
}

// ─── Settings and muting ────────────────────────────────────────────────────

/** Your settings, or null until they've loaded (then `onLoad` runs). */
export function serverNotificationSettings(onLoad = () => {}) {
  if (!settings) {
    api('/v1/me/notification-settings').then((answer) => { settings = answer; onLoad(); }).catch(() => {});
  }
  return settings;
}

/** @param {{ email?: 'on' | 'off', push?: 'needs' | 'all' }} changes  @returns {Promise<boolean>} */
export async function saveServerNotificationSettings(changes) {
  try {
    settings = await api('/v1/me/notification-settings', { method: 'PATCH', body: changes });
    return true;
  } catch {
    return false;
  }
}

/** @returns {Promise<boolean>} whether the server saved it */
export async function muteServerGroup(spaceId, muted) {
  try {
    await api(`/v1/spaces/${spaceId}/mute`, { method: 'PUT', body: { muted } });
    return true;
  } catch {
    return false;
  }
}
