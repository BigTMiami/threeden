// @ts-check
/**
 * events-api.js — sending your changes to a server group's events (Cycle 7).
 *
 * Every screen that changes an event (the Calendar's editor and drag, the
 * phone sheet, Upcoming events, #new-event, the event page's title, time and
 * host tools, RSVP buttons, Delete and its Undo) saves it into its calendar
 * module through the store. One watcher (onModuleDataChange) compares the
 * calendar before and after, and sends what changed:
 *
 *   a new item           POST /v1/spaces/{id}/events (with an id made here,
 *                        so the screens keep the one they have)
 *   an edited one        PATCH /v1/events/{id}, only the fields you changed
 *                        and the version you started from
 *   a deleted one        DELETE /v1/events/{id}; Undo puts it back
 *                        (POST …/restore)
 *   your answer          PUT /v1/events/{id}/rsvp (the waitlist too)
 *
 * Changes show at once; the server's answer then replaces them. One
 * event's sends go in order.
 *
 * Editing at the same time (dev_plan_2.md's Cycle 7 note): a 409 brings the
 * event as it is now. Compared with the copy you started from:
 *   - they changed other fields: yours are sent again on top, without asking
 *   - the same field: "Maya changed this event while you were editing"
 *     (Use mine / Use Maya's)
 *   - they deleted it: Put it back with my changes / Leave it deleted
 *
 *   watchEventChanges(isConnected)   once, from server-mode.js
 *   findPersonByUsername('@maya')    → a local person, from the server (to invite)
 *
 * A new item gets a server id as it's saved; screens still holding the one
 * they made find it through resolveEventId (js/state/events.js).
 */

import { api, ApiError } from './client.js';
import { toLocalEvent, putEvent, dropEvent, putPeople, memberIdOf, accountIdOf, isServerId, calendarIdOf } from './sync.js';
import { changeState, getCurrentUser, getMember, getModule, getSpaceOfModule, onModuleDataChange } from '../state/store.js';
import { normalizeEvent, rsvpOf, timeRangeLabel, VISIBILITY } from '../modules/calendar/calendar-data.js';
import { addDays, formatShortDate } from '../utils/dates.js';
import { rememberSavedId } from '../state/events.js';
import { showToast } from '../ui/toast.js';
import { openModal } from '../ui/modal.js';
import { h } from '../ui/dom.js';
import { normalizeCover } from '../events/event-cover.js';
import { sendCoverPhoto } from './covers-api.js';

// ─── Times ───────────────────────────────────────────────────────────────────

/** The browser's time zone (an IANA name), for new events. */
export const browserTimeZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

/** How far `timeZone`'s clocks are ahead of UTC at this moment, in ms. */
function offsetAt(utcMs, timeZone) {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', {
    timeZone, year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric', second: 'numeric', hourCycle: 'h23',
  }).formatToParts(new Date(utcMs)).map((x) => [x.type, x.value]));
  return Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second) - Math.floor(utcMs / 1000) * 1000;
}

/** 'YYYY-MM-DD' at 'HH:MM' on `timeZone`'s clocks, as an ISO time (UTC). */
export function zonedIso(date, time, timeZone) {
  const [y, m, d] = date.split('-').map(Number);
  const [hh, mm] = (time || '00:00').split(':').map(Number);
  const wall = Date.UTC(y, m - 1, d, hh, mm);
  let utc = wall - offsetAt(wall, timeZone);
  const again = wall - offsetAt(utc, timeZone); // across a clock change, the offset then
  if (again !== utc) utc = again;
  return new Date(utc).toISOString().replace('.000Z', 'Z');
}

// ─── Local item → the server's fields ────────────────────────────────────────

const accountIds = (memberIds) => [...new Set((memberIds ?? []).map(accountIdOf).filter(Boolean))].sort();

/** A local item (calendar-data.js) as the server's fields. */
export function serverFields(raw) {
  const e = normalizeEvent(raw);
  const timeZone = e.timeZone || browserTimeZone();
  let startsAt;
  let endsAt;
  if (e.allDay) {
    startsAt = zonedIso(e.date, '00:00', timeZone);
    endsAt = zonedIso(addDays(e.endDate, 1), '00:00', timeZone);
  } else {
    startsAt = zonedIso(e.date, e.time, timeZone);
    endsAt = zonedIso(e.endDate, e.endTime || e.time, timeZone);
    // Ends at or before it starts on the same day (10pm – 1am): it ends the next day.
    if (endsAt < startsAt && e.endDate === e.date) endsAt = zonedIso(addDays(e.endDate, 1), e.endTime, timeZone);
  }
  const isEvent = e.kind === 'event';
  return {
    kind: e.kind,
    title: e.title,
    starts_at: startsAt,
    ends_at: endsAt,
    all_day: Boolean(e.allDay),
    time_zone: timeZone,
    location: e.location ?? '',
    notes: e.notes ?? '',
    color: e.color ?? 'blue',
    visibility: isEvent ? e.visibility : 'group',
    capacity: isEvent && e.capacity ? Number(e.capacity) : null,
    cohosts: isEvent ? accountIds((e.cohostIds ?? []).filter((id) => id !== e.createdBy)) : [],
    invitees: isEvent ? accountIds(e.inviteeIds) : [],
    cover: serverCover(e.cover),
  };
}

/**
 * An event's cover as the server takes it (Cycle 18). A photo picked here
 * and not uploaded yet (a data URL) gets `pending`, so it counts as a
 * change; it's uploaded just before sending (withCoverUploaded).
 */
function serverCover(raw) {
  const cover = normalizeCover(raw);
  if (cover.kind !== 'image' || !cover.image) return { kind: 'none' };
  const framing = {
    width: Math.round(cover.width || 0), height: Math.round(cover.height || 0),
    x: round(cover.x), y: round(cover.y), zoom: round(cover.zoom || 1),
  };
  if (!cover.fileId) return { kind: 'photo', pending: cover.image.length, ...framing };
  return { kind: 'photo', file_id: cover.fileId, small_file_id: cover.smallFileId ?? null, ...framing };
}

/** Two places after the point, as the server keeps them. */
const round = (n) => Math.round((Number(n) || 0) * 100) / 100;

/**
 * Upload a cover photo picked here (and its small square), and point the
 * event's cover at them. Returns the item to send, or null if the upload
 * failed (a toast says so; the rest of the change is still sent).
 */
async function withCoverUploaded(spaceId, raw) {
  const cover = normalizeCover(raw.cover);
  if (cover.kind !== 'image' || !cover.image || cover.fileId || !cover.image.startsWith('data:')) return raw;
  try {
    const { photo, small } = await sendCoverPhoto(`/v1/spaces/${spaceId}/event-covers/uploads`, cover.image, cover);
    return { ...raw, cover: { ...cover, fileId: photo.id, smallFileId: small?.id ?? null } };
  } catch (error) {
    showToast(error instanceof ApiError ? `The cover photo wasn’t saved: ${error.message}` : 'The cover photo wasn’t saved.');
    return null;
  }
}

/** An edit's fields with the cover uploaded first. A failed upload leaves the cover as it was. */
async function readyToSend(spaceId, mine, groupIds) {
  if (!groupIds.includes('cover')) return { ready: mine, groups: groupIds };
  const ready = await withCoverUploaded(spaceId, mine);
  return ready ? { ready, groups: groupIds } : { ready: mine, groups: groupIds.filter((g) => g !== 'cover') };
}

/** The fields, in the groups people think of them in (and the conflict dialog shows). */
const FIELDS = [
  { id: 'title', label: 'Name', keys: ['title'] },
  { id: 'when', label: 'When', keys: ['starts_at', 'ends_at', 'all_day', 'time_zone'] },
  { id: 'location', label: 'Place', keys: ['location'] },
  { id: 'notes', label: 'Notes', keys: ['notes'] },
  { id: 'visibility', label: 'Who can see it', keys: ['visibility'] },
  { id: 'capacity', label: 'Limit', keys: ['capacity'] },
  { id: 'cohosts', label: 'Co-hosts', keys: ['cohosts'] },
  { id: 'invitees', label: 'Invited', keys: ['invitees'] },
  { id: 'kind', label: 'Kind', keys: ['kind'] },
  { id: 'color', label: 'Color', keys: ['color'] },
  { id: 'cover', label: 'Cover photo', keys: ['cover'] },
];

const valueOf = (fields, group) => JSON.stringify(group.keys.map((k) => fields[k]));

/** Which field groups differ between two local items. */
function changedGroups(a, b) {
  const fa = serverFields(a);
  const fb = serverFields(b);
  return FIELDS.filter((g) => valueOf(fa, g) !== valueOf(fb, g)).map((g) => g.id);
}

/** The PATCH body for these groups, from a local item. */
function bodyFor(groupIds, raw) {
  const fields = serverFields(raw);
  const body = {};
  for (const group of FIELDS.filter((g) => groupIds.includes(g.id))) {
    for (const key of group.keys) body[key] = fields[key];
  }
  return body;
}

/** A field group's value, in words, for the conflict dialog. */
function describe(groupId, raw) {
  const e = normalizeEvent(raw);
  const names = (ids) => ids.map((id) => getMember(id)?.name ?? 'someone').join(', ') || 'Nobody';
  switch (groupId) {
    case 'title': return e.title;
    case 'when': return `${formatShortDate(e.date)}, ${timeRangeLabel(e)}`;
    case 'location': return e.location || 'No place';
    case 'notes': return e.notes ? (e.notes.length > 80 ? `${e.notes.slice(0, 80)}…` : e.notes) : 'No notes';
    case 'visibility': return VISIBILITY.find((v) => v.id === e.visibility)?.label ?? e.visibility;
    case 'capacity': return e.capacity ? `${e.capacity} people` : 'No limit';
    case 'cohosts': return names(e.cohostIds ?? []);
    case 'invitees': return names(e.inviteeIds ?? []);
    case 'kind': return e.kind === 'event' ? 'Event' : 'Calendar entry';
    case 'cover': return normalizeCover(e.cover).kind === 'image' ? 'A cover photo' : 'No cover photo';
    default: return String(e[groupId] ?? '');
  }
}

// ─── Sending, one event at a time ────────────────────────────────────────────

const queues = new Map(); // eventId → the last send
/** Versions your own saves made: eventId → Map(version sent → version it became). */
const ownVersions = new Map();

function inTurn(eventId, task) {
  const next = (queues.get(eventId) ?? Promise.resolve()).then(task).catch((error) => { console.error(error); });
  queues.set(eventId, next);
  next.finally(() => { if (queues.get(eventId) === next) queues.delete(eventId); });
  return next;
}

/** The version to send for an edit that started from `version` (past your own saves since). */
function versionFor(eventId, version) {
  const chain = ownVersions.get(eventId);
  let v = version;
  while (chain?.has(v)) v = chain.get(v);
  return v;
}

function remember(eventId, from, to) {
  if (from === to) return;
  if (!ownVersions.has(eventId)) ownVersions.set(eventId, new Map());
  ownVersions.get(eventId).set(from, to);
}

const firstName = (person) => person?.name?.split(' ')[0] ?? 'Someone';

/** Save the server's copy here, in the group's Calendar (where the next sync puts it). */
function putSaved(moduleId, saved) {
  const space = getSpaceOfModule(moduleId);
  const calendarId = space && getModule(calendarIdOf(space.id)) ? calendarIdOf(space.id) : moduleId;
  if (calendarId !== moduleId) dropEvent(moduleId, saved.id);
  putEvent(calendarId, toLocalEvent(saved), saved);
}

// A new item.
function sendNew(moduleId, spaceId, raw) {
  const me = getCurrentUser();
  const answer = raw.kind === 'event' ? rsvpOf(normalizeEvent(raw), me?.id) : null;
  inTurn(raw.id, async () => {
    try {
      const ready = (await withCoverUploaded(spaceId, raw)) ?? { ...raw, cover: null };
      const saved = await api(`/v1/spaces/${spaceId}/events`, { method: 'POST', body: { id: raw.id, ...serverFields(ready) } });
      // Edits made while it was on its way are sent after this (same queue), from version 1.
      putSaved(moduleId, saved);
      if (answer) await sendAnswer(moduleId, saved.id, answer, saved.version);
    } catch (error) {
      dropEvent(moduleId, raw.id);
      showToast(error instanceof ApiError ? `“${raw.title}” wasn’t added: ${error.message}` : `“${raw.title}” wasn’t added.`);
    }
  });
}

// An edit: `base` is the copy you started from, `mine` what you saved.
function sendEdit(moduleId, base, mine, groupIds) {
  inTurn(mine.id, async () => {
    const version = versionFor(mine.id, base.version);
    try {
      const { ready, groups } = await readyToSend(getSpaceOfModule(moduleId)?.id, mine, groupIds);
      if (!groups.length) { putEvent(moduleId, base); return; }
      const saved = await api(`/v1/events/${mine.id}`, { method: 'PATCH', body: { version, ...bodyFor(groups, ready) } });
      remember(mine.id, version, saved.version);
      putSaved(moduleId, saved);
    } catch (error) {
      if (error instanceof ApiError && error.status === 409 && error.data?.event) {
        await resolveConflict(moduleId, base, mine, error.data.event);
        return;
      }
      putEvent(moduleId, base);
      showToast(error instanceof ApiError ? `Not saved: ${error.message}` : 'Your change wasn’t saved.');
    }
  });
}

/** Send `groupIds` of `mine` on top of the server's `theirs`. */
async function sendOnTop(moduleId, mine, groupIds, theirs) {
  if (!groupIds.length) { putSaved(moduleId, theirs); return; }
  try {
    const { ready, groups } = await readyToSend(theirs.space.id, mine, groupIds);
    if (!groups.length) { putSaved(moduleId, theirs); return; }
    const saved = await api(`/v1/events/${mine.id}`, { method: 'PATCH', body: { version: theirs.version, ...bodyFor(groups, ready) } });
    remember(mine.id, theirs.version, saved.version);
    putSaved(moduleId, saved);
  } catch (error) {
    if (error instanceof ApiError && error.status === 409 && error.data?.event) {
      // Changed again in the meantime: compare with the newer copy.
      await resolveConflict(moduleId, toLocalEvent(theirs), mine, error.data.event);
      return;
    }
    putSaved(moduleId, theirs);
    showToast(error instanceof ApiError ? `Not saved: ${error.message}` : 'Your change wasn’t saved.');
  }
}

/**
 * Someone else saved (or deleted) the event since you opened it. `theirs`
 * is the server's copy now.
 */
async function resolveConflict(moduleId, base, mine, theirs) {
  const who = firstName(theirs.updated_by);
  const mineGroups = changedGroups(base, mine);

  if (theirs.deleted_at) {
    const choice = await ask({
      title: `${who} deleted this event`,
      text: `“${mine.title}” was deleted while you were editing it.`,
      choices: [{ id: 'restore', label: 'Put it back with my changes', primary: true }, { id: 'leave', label: 'Leave it deleted' }],
    });
    if (choice !== 'restore') {
      dropEvent(moduleId, mine.id);
      showToast(`“${mine.title}” stays deleted.`);
      return;
    }
    try {
      const restored = await api(`/v1/events/${mine.id}/restore`, { method: 'POST' });
      await sendOnTop(moduleId, mine, changedGroups(toLocalEvent(restored), mine), restored);
      showToast(`Put “${mine.title}” back.`);
    } catch (error) {
      dropEvent(moduleId, mine.id);
      showToast(error instanceof ApiError ? error.message : 'It couldn’t be put back.');
    }
    return;
  }

  const theirsLocal = toLocalEvent(theirs);
  const theirGroups = changedGroups(base, theirsLocal);
  const mineFields = serverFields(mine);
  const theirFields = serverFields(theirsLocal);
  const clashes = FIELDS.filter((g) => mineGroups.includes(g.id) && theirGroups.includes(g.id) && valueOf(mineFields, g) !== valueOf(theirFields, g));
  if (!clashes.length) {
    // Different fields (or the same change): both stick.
    await sendOnTop(moduleId, mine, mineGroups, theirs);
    return;
  }

  const choice = await ask({
    title: `${who} changed this event while you were editing`,
    text: `You both changed ${clashes.length === 1 ? 'this' : 'these'}. Which should it be?`,
    rows: clashes.map((g) => ({ label: g.label, theirs: describe(g.id, theirsLocal), mine: describe(g.id, mine) })),
    theirsLabel: `${who}’s`,
    choices: [{ id: 'mine', label: 'Use mine', primary: true }, { id: 'theirs', label: `Use ${who}’s` }],
  });
  const keep = choice === 'mine' ? mineGroups : mineGroups.filter((id) => !clashes.some((g) => g.id === id));
  await sendOnTop(moduleId, mine, keep, theirs);
}

/**
 * A choice in a dialog; resolves with the chosen id (or the last choice's,
 * if it's closed another way).
 * @param {{ title: string, text: string, rows?: { label: string, theirs: string, mine: string }[], theirsLabel?: string, choices: { id: string, label: string, primary?: boolean }[] }} options
 * @returns {Promise<string>}
 */
export function ask({ title, text, rows = [], theirsLabel = 'Theirs', choices }) {
  return new Promise((resolve) => {
    const pick = (id) => { modal.close(); resolve(id); };
    const content = h('div', { class: 'event-conflict', role: 'alertdialog', 'aria-label': title },
      h('h2', { class: 'event-conflict__title' }, title),
      h('p', {}, text),
      rows.length ? h('table', { class: 'event-conflict__table' },
        h('thead', {}, h('tr', {}, h('th', {}), h('th', { scope: 'col' }, theirsLabel), h('th', { scope: 'col' }, 'Yours'))),
        h('tbody', {}, rows.map((row) => h('tr', {},
          h('th', { scope: 'row' }, row.label), h('td', {}, row.theirs), h('td', {}, row.mine))))) : null,
      h('div', { class: 'event-conflict__actions' }, choices.map((c) => h('button', {
        type: 'button', class: `button${c.primary ? ' button--primary' : ''}`, onClick: () => pick(c.id),
      }, c.label))));
    const modal = openModal(content, { label: title, className: 'event-conflict-modal', onDismiss: () => pick(choices[choices.length - 1].id) });
  });
}

// A delete; Undo (the item coming back) puts it back on the server.
const deletedHere = new Map(); // eventId → the copy deleted

function sendDelete(moduleId, was) {
  deletedHere.set(was.id, was);
  inTurn(was.id, async () => {
    try {
      await api(`/v1/events/${was.id}`, { method: 'DELETE' });
    } catch (error) {
      deletedHere.delete(was.id);
      putEvent(moduleId, was);
      showToast(error instanceof ApiError ? `Not deleted: ${error.message}` : 'It wasn’t deleted.');
    }
  });
}

function sendRestore(moduleId, raw) {
  const was = deletedHere.get(raw.id);
  deletedHere.delete(raw.id);
  inTurn(raw.id, async () => {
    try {
      const restored = await api(`/v1/events/${raw.id}/restore`, { method: 'POST' });
      const groups = changedGroups(was ?? raw, raw);
      await sendOnTop(moduleId, raw, groups, restored);
    } catch (error) {
      dropEvent(moduleId, raw.id);
      showToast(error instanceof ApiError ? error.message : 'It couldn’t be put back.');
    }
  });
}

// Your answer: going, maybe, can't go, the waitlist, or none.
const answerOf = (e, memberId) => ((e.waitlist ?? []).includes(memberId) ? 'waitlist' : rsvpOf(e, memberId));

async function sendAnswer(moduleId, eventId, answer, version) {
  try {
    const saved = await api(`/v1/events/${eventId}/rsvp`, { method: 'PUT', body: { answer, version } });
    putSaved(moduleId, saved);
  } catch (error) {
    showToast(error instanceof ApiError ? error.message : 'Your answer wasn’t saved.');
    // Changed or full: show the event as it is now.
    api(`/v1/events/${eventId}`).then((e) => putSaved(moduleId, e)).catch(() => {});
  }
}

function queueAnswer(moduleId, was, answer) {
  inTurn(was.id, async () => {
    const current = getModule(moduleId)?.data.events?.find((e) => e.id === was.id);
    await sendAnswer(moduleId, was.id, answer, current?.version ?? was.version);
  });
}

// ─── The watcher ─────────────────────────────────────────────────────────────

/**
 * Watch saves to server groups' calendars and send them. Called once, by
 * server-mode.js; `isConnected()` is false when the server couldn't be
 * reached at start-up (then changes are put back, not kept only here).
 * @param {() => boolean} isConnected
 */
export function watchEventChanges(isConnected) {
  onModuleDataChange((module, before, after) => {
    const space = getSpaceOfModule(module.id);
    const me = getCurrentUser();
    if (!me || !space?.server || !Array.isArray(after?.events)) return;
    const old = new Map((before?.events ?? []).map((e) => [e.id, e]));
    const now = new Map(after.events.map((e) => [e.id, e]));

    const changes = [];
    for (const raw of after.events) {
      const was = old.get(raw.id);
      if (!was) {
        if (deletedHere.has(raw.id)) changes.push(() => sendRestore(module.id, raw));
        // A new item: it gets an id the server accepts, here and now, so
        // every screen finds it by the same one.
        else if (!raw.server) changes.push(() => sendNew(module.id, space.id, named(after, raw)));
        continue;
      }
      if (!raw.server || raw === was) continue; // a local-only item stays local
      const groups = changedGroups(was, raw);
      if (groups.length) changes.push(() => sendEdit(module.id, normalizeEvent(was), normalizeEvent(raw), groups));
      const answer = answerOf(normalizeEvent(raw), me.id);
      if (answer !== answerOf(normalizeEvent(was), me.id)) changes.push(() => queueAnswer(module.id, was, answer));
    }
    for (const was of before?.events ?? []) {
      if (was.server && !now.has(was.id)) changes.push(() => sendDelete(module.id, was));
    }
    if (!changes.length) return;

    if (!isConnected() || !me.server) {
      changeState(() => { module.data = before; }, 'account', 'layout');
      showToast('Couldn’t reach the 3den server, so your change wasn’t saved.');
      return;
    }
    for (const send of changes) send();
  });
}

/**
 * A new UUIDv7, like the server's ids (time first, so they sort by when
 * they were made). crypto.randomUUID only exists on https and localhost
 * pages; getRandomValues works everywhere.
 */
export function newId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  let ms = Date.now();
  for (let i = 5; i >= 0; i -= 1) { bytes[i] = ms % 256; ms = Math.floor(ms / 256); }
  bytes[6] = (bytes[6] & 0x0f) | 0x70; // version 7
  bytes[8] = (bytes[8] & 0x3f) | 0x80; // the RFC 9562 variant
  const hex = [...bytes].map((b) => b.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

/** Give a new item a server id (in the saved data itself), remembering the one it had. */
function named(data, raw) {
  if (isServerId(raw.id)) return raw;
  const id = newId();
  rememberSavedId(raw.id, id);
  const item = { ...raw, id, server: true, version: 1 };
  data.events = data.events.map((e) => (e === raw ? item : e));
  return item;
}

// ─── Finding people to invite ────────────────────────────────────────────────

/**
 * Someone with an account on the server, by username (an at sign in front
 * is fine), added here so they have a name and face. Resolves their local person, or
 * null with the reason.
 * @param {string} text
 * @returns {Promise<{ person: any, error: string }>}
 */
export async function findPersonByUsername(text) {
  const login = text.trim().replace(/^@/, '').toLowerCase();
  if (!login) return { person: null, error: 'Type their username.' };
  try {
    const account = await api(`/v1/accounts/${encodeURIComponent(login)}`);
    changeState((state) => putPeople(state, [account]));
    return { person: getMember(memberIdOf(account.id)), error: '' };
  } catch (error) {
    return { person: null, error: error instanceof ApiError ? error.message : 'Couldn’t look them up.' };
  }
}
