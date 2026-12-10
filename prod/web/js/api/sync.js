// @ts-check
/**
 * sync.js — server mode's copy of your groups and their events (Cycle 4).
 *
 * The app's views all read local data (js/state/store.js). In server mode,
 * this file keeps a copy of what the server says in that local data, so the
 * calendar, Upcoming events, Up next, the event page, and the RSVP buttons
 * work unchanged:
 *
 *   syncFromServer()        your groups (GET /v1/me/spaces), their members,
 *                           their events and task lists (Cycle 11, with
 *                           your own list), copied in as groups marked
 *                           `server: true`, each with its page (tabs,
 *                           modules and cover: js/api/page-api.js, Cycle
 *                           12); with how people join,
 *                           the permission table, the invite link and join
 *                           requests (for those who may see them), and
 *                           invitations both ways (Cycle 17): who's invited
 *                           to each group (`serverInvited`), and the groups
 *                           you're invited to (`state.serverInvitations`). Called
 *                           after sign-in, on each load, and after every
 *                           change made through js/api/groups-api.js.
 *   fetchServerEvent(id)    one event you have a link to (a public event of a
 *                           group you're not in), for the event page.
 *   refreshServerEvent(id, spaceId)   one event again, after a live message
 *                           (js/api/live.js, Cycle 10)
 *   fetchServerGroup(id)    a public group you're not in, opened by link, so
 *                           its header can offer Join or Ask to join.
 *   forgetServerData()      remove the copies (signing out, switching modes).
 *
 * Changes to a server group's events (new ones, edits, deletes, Undo, and
 * RSVPs) are sent by js/api/events-api.js (Cycle 7), which uses
 * toLocalEvent and putEvent from here.
 *
 * Ids: a server group or event keeps its server id; a person is
 * "m-<account id>", as for your own account (js/state/accounts.js). People
 * copied in for their names are marked `serverPerson`.
 *
 * Settings, members, roles, invite links and joining go to the server
 * through js/api/groups-api.js (Cycle 6). Its page (tabs, modules, the
 * cover, Documents) goes through js/api/page-api.js (Cycle 12).
 */

import { api, ApiError } from './client.js';
import { changeState, getState, getCurrentUser, getModule } from '../state/store.js';
import { AVATAR_COLORS, initialsFor } from '../state/accounts.js';
import { upNextStarter } from '../data/starters.js';
import { applyPage, pageBusy } from './page-api.js';
import { loadBoards } from './boards-api.js';
import { loadFiles, openUrl } from './files-api.js';
import { photoUrl } from './profile-api.js';
import { loadChats, loadConversations, loadBlocks } from './messages-api.js';
import { normalizeEvent } from '../modules/calendar/calendar-data.js';
import { addDays } from '../utils/dates.js';
import { copyTaskLists, copyMyList, uploadWaitingTasks } from './tasks-api.js';

const DAY_MS = 24 * 60 * 60 * 1000;
const PAST_DAYS = 60; // the calendar can look back this far
const FUTURE_DAYS = 180;

export const memberIdOf = (accountId) => `m-${accountId}`;
/** A person's account id, from their local id ("m-<account id>"); null for a local-only person. */
export const accountIdOf = (memberId) => (memberId?.startsWith('m-') && isServerId(memberId.slice(2)) ? memberId.slice(2) : null);
export const calendarIdOf = (spaceId) => `${spaceId}--calendar`;

/** Is this one of the server's ids (a UUID), rather than a local one like 'ev-3'? */
export const isServerId = (id) => /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id ?? '');

// ─── Server shapes → local shapes ───────────────────────────────────────────

/** 'YYYY-MM-DD' and 'HH:MM' of a moment, on the clock where the event happens. */
function wallClock(iso, timeZone) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en-CA', {
    timeZone, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).formatToParts(new Date(iso)).map((p) => [p.type, p.value]));
  return { date: `${parts.year}-${parts.month}-${parts.day}`, time: `${parts.hour}:${parts.minute}` };
}

/** A server event in the prototype's item shape (calendar-data.js). */
export function toLocalEvent(e) {
  const start = wallClock(e.starts_at, e.time_zone);
  const end = e.ends_at ? wallClock(e.ends_at, e.time_zone) : start;
  // All day: the server's end is the midnight after the last day.
  const endDate = e.all_day && e.ends_at ? addDays(end.date, -1) : end.date;
  // The waitlist is its own list here (in order), not an answer.
  const rsvps = Object.fromEntries(e.rsvps.filter((r) => r.answer !== 'waitlist').map((r) => [memberIdOf(r.account.id), r.answer]));
  return normalizeEvent({
    id: e.id,
    server: true,
    version: e.version,
    timeZone: e.time_zone,
    serverAllowed: e.allowed ?? { edit: false, delete: false },
    updatedBy: e.updated_by ? memberIdOf(e.updated_by.id) : '',
    kind: e.kind,
    title: e.title,
    date: start.date,
    endDate: endDate < start.date ? start.date : endDate,
    allDay: e.all_day,
    time: e.all_day ? '' : start.time,
    // No end, or an end the same as the start: shown as just the start time.
    endTime: e.all_day || !e.ends_at || Date.parse(e.ends_at) === Date.parse(e.starts_at) ? '' : end.time,
    repeat: 'none',
    location: e.location,
    notes: e.notes,
    color: e.color,
    visibility: e.visibility,
    capacity: e.capacity,
    createdBy: e.host ? memberIdOf(e.host.id) : '',
    cohostIds: (e.cohosts ?? []).map((p) => memberIdOf(p.id)),
    inviteeIds: e.invitees.map((p) => memberIdOf(p.id)),
    rsvps,
    attendeeIds: Object.keys(rsvps).filter((id) => rsvps[id] === 'going'),
    waitlist: (e.waitlist ?? []).map((p) => memberIdOf(p.id)),
    cover: localEventCover(e.cover),
  });
}

/**
 * An event's cover from the server (Cycle 18), in the shape
 * js/events/event-cover.js draws: the photo from its address here.
 */
function localEventCover(cover) {
  if (cover?.kind !== 'photo' || !cover.file_id) return null;
  return {
    kind: 'image',
    image: openUrl(cover.file_id),
    fileId: cover.file_id,
    smallFileId: cover.small_file_id ?? null,
    width: cover.width ?? 0,
    height: cover.height ?? 0,
    x: cover.x ?? 50,
    y: cover.y ?? 50,
    zoom: cover.zoom ?? 1,
  };
}

/** Everyone a server reply mentions, for their names and faces. */
export function peopleIn({ members = [], events = [], requests = [] }) {
  const people = new Map();
  for (const m of members) people.set(m.account.id, m.account);
  for (const r of requests) people.set(r.account.id, r.account);
  for (const e of events) {
    for (const r of e.rsvps) people.set(r.account.id, r.account);
    for (const p of [...e.invitees, ...(e.cohosts ?? [])]) people.set(p.id, p);
    if (e.host) people.set(e.host.id, e.host);
    if (e.updated_by) people.set(e.updated_by.id, e.updated_by);
  }
  return [...people.values()];
}

/** Add or update people (in a changeState). Accounts signed in here keep their own record. */
export function putPeople(state, people) {
  for (const person of people) {
    const id = memberIdOf(person.id);
    const existing = state.members.find((m) => m.id === id);
    const looks = personLooks(person);
    if (existing) {
      const now = { name: person.name, username: person.username, initials: initialsFor(person.name), ...looks };
      if (Object.entries(now).some(([key, value]) => existing[key] !== value)) Object.assign(existing, now);
      continue;
    }
    state.members.push({
      id, name: person.name, username: person.username, email: '', initials: initialsFor(person.name),
      color: AVATAR_COLORS[state.members.length % AVATAR_COLORS.length], bio: '', password: null,
      server: true, serverPerson: true, createdAt: Date.now(), ...looks,
    });
  }
}

/** Someone's photo and color, as the server has them (Cycle 19). Left out if the server didn't say. */
function personLooks(person) {
  if (!('photo_id' in person)) return {};
  const looks = { photoId: person.photo_id ?? null, photo: person.photo_id ? photoUrl(person.photo_id) : null };
  if (person.color) looks.color = person.color;
  return looks;
}

/** A new local copy of a server group: Up next, Upcoming events, and the Calendar. */
function newGroupCopy(space) {
  return {
    id: space.id, server: true, slug: space.slug ?? null, kind: 'group', groupType: '',
    name: space.name, description: space.description ?? '', visibility: space.visibility, joining: 'admins',
    memberIds: [], roles: {}, permissions: {}, appearance: {}, joinRequests: [],
    modules: [
      upNextStarter(`${space.id}--upnext`),
      { id: `${space.id}--events`, type: 'events', title: 'Upcoming events', span: 8, rows: 12, data: { events: [], ownEvents: false } },
      { id: calendarIdOf(space.id), type: 'calendar', title: 'Calendar', span: 4, rows: 12, data: { events: [] } },
    ],
  };
}

/**
 * Bring a copy's settings up to date from the server's group: how people
 * join, the permission table, invite expiry, the invite link (`invite`: the
 * server's, or null for none; undefined leaves it), and join requests.
 * @param {any} copy
 * @param {any} space
 * @param {{ invite?: any, requests?: any[] }} [extras]
 */
function copySettings(copy, space, { invite, requests } = {}) {
  Object.assign(copy, {
    name: space.name, description: space.description, visibility: space.visibility,
    joining: space.joining, permissions: { ...space.permissions },
    serverVersion: space.version, serverRequested: space.requested, serverMemberCount: space.member_count,
    security: { ...copy.security, inviteExpiry: space.invite_expiry },
  });
  if (invite !== undefined) {
    if (invite) Object.assign(copy, { inviteCode: invite.code, inviteExpiresAt: invite.expires_at });
    else { delete copy.inviteCode; delete copy.inviteExpiresAt; }
  }
  if (requests !== undefined) {
    copy.joinRequests = requests.map((r) => ({ memberId: memberIdOf(r.account.id), at: Date.parse(r.created_at) }));
  }
}

/** An invitation to you (GET /v1/me/invitations), as the Groups page shows it. */
function toLocalInvitation(i) {
  return {
    spaceId: i.space.id, name: i.space.name, description: i.description, memberCount: i.member_count,
    invitedBy: i.invited_by ? memberIdOf(i.invited_by.id) : null, at: Date.parse(i.created_at),
  };
}

/** The calendar module of a group copy, added back if it was removed. */
function calendarOf(copy) {
  let calendar = copy.modules.find((m) => m.id === calendarIdOf(copy.id));
  if (!calendar) {
    calendar = { id: calendarIdOf(copy.id), type: 'calendar', title: 'Calendar', span: 4, rows: 12, data: { events: [] } };
    copy.modules.push(calendar);
  }
  return calendar;
}

// ─── Reading from the server ────────────────────────────────────────────────

let syncing = null;

/** A group's events, from 60 days ago to 180 days ahead. */
function eventsPath(spaceId) {
  const from = new Date(Date.now() - PAST_DAYS * DAY_MS).toISOString();
  const to = new Date(Date.now() + FUTURE_DAYS * DAY_MS).toISOString();
  return `/v1/spaces/${spaceId}/events?${new URLSearchParams({ from, to })}`;
}

/** A visitor sees a public group's homepage as one public tab, with its public events. */
const VISITOR_TABS = [{ id: 'home', name: 'Home', visibility: 'public' }];

/**
 * Copy your groups and their events from the server. Groups you've left
 * disappear; your own changes to a group's layout are kept.
 */
export function syncFromServer() {
  // Not signed in to the server (just signed out, say): nothing to copy.
  if (!getCurrentUser()?.server) return Promise.resolve();
  // One sync at a time; `.finally` runs after `syncing` is set, so the next
  // call starts a new one (never a finished one kept by mistake).
  syncing ??= copyFromServer().finally(() => { syncing = null; });
  return syncing;
}

async function copyFromServer() {
  const meId = getCurrentUser()?.id;
  const [spaces, myList, myInvitations] = await Promise.all([
    api('/v1/me/spaces'), api('/v1/me/task-list'),
    // Groups you're invited to (Cycle 17); an older server has none.
    api('/v1/me/invitations').catch(() => []),
  ]);
  const groups = await Promise.all(spaces.map(async (space) => {
    const [members, events, invite, requests, lists, page, invited] = await Promise.all([
      api(`/v1/spaces/${space.id}/members`),
      api(eventsPath(space.id)),
      space.allowed.share_invite ? api(`/v1/spaces/${space.id}/invite`).then((r) => r.invite) : null,
      space.allowed.manage_members ? api(`/v1/spaces/${space.id}/join-requests`) : [],
      api(`/v1/spaces/${space.id}/task-lists`),
      api(`/v1/spaces/${space.id}/page`),
      space.allowed.share_invite ? api(`/v1/spaces/${space.id}/invitations`).catch(() => []) : [],
    ]);
    return { space, members, events, invite, requests, lists, page, invited };
  }));
  // Signed out (or in as someone else) while this was loading: it's not yours to copy.
  if (getCurrentUser()?.id !== meId) return;
  changeState((state) => {
    putPeople(state, groups.flatMap(peopleIn));
    // Invitations, both ways (Cycle 17): the people in them are copied in for their names.
    putPeople(state, [
      ...groups.flatMap((g) => g.invited.flatMap((i) => [i.account, i.invited_by])),
      ...myInvitations.map((i) => i.invited_by),
    ].filter(Boolean));
    state.serverInvitations = myInvitations.map(toLocalInvitation);
    const mine = new Set(spaces.map((s) => s.id));
    // Gone: groups you're no longer in (a public event you opened by link stays until sign-out).
    state.spaces = state.spaces.filter((s) => !s.server || mine.has(s.id) || s.serverVisit);
    for (const { space, members, events, invite, requests, lists, page, invited } of groups) {
      let copy = state.spaces.find((s) => s.id === space.id);
      if (!copy) { copy = newGroupCopy(space); state.spaces.push(copy); }
      copySettings(copy, space, { invite, requests });
      copy.serverInvited = invited.map((i) => ({
        memberId: memberIdOf(i.account.id), invitedBy: i.invited_by ? memberIdOf(i.invited_by.id) : null, at: Date.parse(i.created_at),
      }));
      if (copy.serverVisit) delete copy.tabs; // joined: the members' homepage, not the visitor's
      Object.assign(copy, {
        serverVisit: false,
        memberIds: members.map((m) => memberIdOf(m.account.id)),
        roles: Object.fromEntries(members.map((m) => [memberIdOf(m.account.id), m.role])),
      });
      // The page everyone sees (Cycle 12), unless a change of yours to it is still being saved.
      if (!pageBusy(space.id)) applyPage(state, copy, page);
      const calendar = calendarOf(copy);
      // Your own local items in the calendar stay; the server's are replaced.
      calendar.data = { ...calendar.data, events: [...(calendar.data.events ?? []).filter((e) => !e.server), ...events.map(toLocalEvent)] };
      copyTaskLists(state, copy, lists);
    }
    copyMyList(state, myList);
    // Which groups you muted (the bell button in a group's header) is the server's.
    const me = state.members.find((m) => m.id === meId);
    if (me) me.mutedSpaceIds = [...(me.mutedSpaceIds ?? []).filter((id) => !mine.has(id)), ...spaces.filter((s) => s.muted).map((s) => s.id)];
  }, 'account', 'space', 'layout');
  uploadWaitingTasks();
  // Each group's Boards and Forums (Cycle 13).
  for (const { space } of groups) loadBoards(space.id).catch(() => {});
  for (const { space } of groups) loadFiles(space.id).catch(() => {});
  // Messages and each group's Chat (Cycle 14).
  for (const { space } of groups) loadChats(space.id).catch(() => {});
  loadConversations().catch(() => {});
  loadBlocks().catch(() => {});
}

const notThere = new Set(); // events the server said you can't see, so the page doesn't ask again

/**
 * Fetch one event that isn't in local data (a link to a public event, say).
 * Resolves true if it's now there, false if the server says no.
 * @param {string} eventId
 */
export async function fetchServerEvent(eventId) {
  if (!isServerId(eventId) || notThere.has(eventId)) return false;
  let e;
  try {
    e = await api(`/v1/events/${eventId}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notThere.add(eventId);
    return false;
  }
  changeState((state) => {
    putPeople(state, peopleIn({ events: [e] }));
    let copy = state.spaces.find((s) => s.id === e.space.id);
    // A group you're not in: a copy holding just the events you've opened.
    if (!copy) { copy = { ...newGroupCopy(e.space), serverVisit: true }; state.spaces.push(copy); }
    const calendar = calendarOf(copy);
    calendar.data = { ...calendar.data, events: [...(calendar.data.events ?? []).filter((x) => x.id !== e.id), toLocalEvent(e)] };
  }, 'space', 'layout');
  return true;
}

/**
 * Is this event (or, with no id, any event) being edited on screen right
 * now? Its editor is open, its name or time is being changed in place, or
 * the "changed while you were editing" question is showing.
 * @param {string} [eventId]
 */
export function isBeingEdited(eventId) {
  if (typeof document === 'undefined') return false;
  if (document.querySelector('.event-conflict')) return true;
  const id = eventId ? `="${CSS.escape(eventId)}"` : '';
  return Boolean(document.querySelector(`form.event-editor[data-event-id${id}], .event-page[data-event-id${id}] .is-editing`));
}

/** Events whose live update waits for their editing to end: id → group id. */
const waitingForEdit = new Map();
/** @type {ReturnType<typeof setInterval> | null} */
let editWatch = null;

/**
 * Hold a live update until the editing ends. Then saving works as it did
 * before live updates: from the copy you started editing, so a change
 * someone made meanwhile brings "Maya changed this while you were editing"
 * instead of being quietly undone. Your typing isn't redrawn away either.
 * @param {string} eventId
 * @param {string} spaceId
 */
function afterEditing(eventId, spaceId) {
  waitingForEdit.set(eventId, spaceId);
  editWatch ??= setInterval(() => {
    for (const [id, space] of waitingForEdit) {
      if (isBeingEdited(id)) continue;
      waitingForEdit.delete(id);
      refreshServerEvent(id, space).catch(() => {});
    }
    if (!waitingForEdit.size && editWatch) { clearInterval(editWatch); editWatch = null; }
  }, 1000);
}

/**
 * A live message said this event changed (js/api/live.js): ask for it again
 * and put it in its group's calendar, or take it out if it's gone (deleted,
 * or you can no longer see it). A group that isn't here yet brings a full
 * sync. While you're editing it, it waits (afterEditing).
 * @param {string} eventId
 * @param {string} spaceId
 */
export async function refreshServerEvent(eventId, spaceId) {
  if (!getCurrentUser()?.server || !isServerId(eventId)) return;
  if (isBeingEdited(eventId)) { afterEditing(eventId, spaceId); return; }
  const moduleId = calendarIdOf(spaceId);
  if (!getModule(moduleId)) { await syncFromServer(); return; }
  try {
    const e = await api(`/v1/events/${eventId}`);
    notThere.delete(eventId);
    putEvent(moduleId, toLocalEvent(e), e);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) dropEvent(moduleId, eventId);
  }
}

const groupNotThere = new Set();

/**
 * Fetch a group that isn't in local data: a public group opened by link.
 * One you're in brings a full sync. Resolves true if it's now there.
 * @param {string} spaceId
 */
export async function fetchServerGroup(spaceId) {
  if (!isServerId(spaceId) || groupNotThere.has(spaceId)) return false;
  let space;
  try {
    space = await api(`/v1/spaces/${spaceId}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) groupNotThere.add(spaceId);
    return false;
  }
  if (space.role) { await syncFromServer(); return true; }
  const events = space.visibility === 'public' ? await api(eventsPath(space.id)).catch(() => []) : [];
  changeState((state) => {
    putPeople(state, peopleIn({ events }));
    let copy = state.spaces.find((s) => s.id === space.id);
    if (!copy) { copy = { ...newGroupCopy(space), serverVisit: true }; state.spaces.push(copy); }
    copySettings(copy, space);
    copy.tabs = VISITOR_TABS.map((tab) => ({ ...tab }));
    const calendar = calendarOf(copy);
    calendar.data = { ...calendar.data, events: events.map(toLocalEvent) };
  }, 'space', 'layout');
  return true;
}

/** Remove everything copied from the server (on sign-out, or switching to demo mode). */
export function forgetServerData() {
  notThere.clear();
  groupNotThere.clear();
  const state = getState();
  if (!state.spaces.some((s) => s.server) && !state.members.some((m) => m.serverPerson)
    && !(state.conversations ?? []).some((c) => c.server) && !state.homeMessages && !state.serverInvitations) return;
  changeState((s) => {
    s.spaces = s.spaces.filter((space) => !space.server);
    s.members = s.members.filter((m) => !m.serverPerson);
    s.conversations = (s.conversations ?? []).filter((c) => !c.server);
    delete s.homeMessages;
    delete s.serverInvitations;
  }, 'account', 'space', 'layout', 'messages');
}

// ─── Putting the server's copy back ─────────────────────────────────────────

/** What the views show of an event, to tell whether the server's copy needs a redraw. */
const shown = (e) => JSON.stringify([
  Object.entries(e.rsvps ?? {}).sort(), e.waitlist, e.title, e.date, e.time, e.endDate, e.endTime, e.allDay, e.location, e.notes,
  e.capacity, e.visibility, e.kind, e.color, e.cohostIds, e.inviteeIds, e.serverAllowed,
]);

/**
 * Put the server's (or the earlier) copy of an event into its calendar, and
 * redraw if that changes what's on screen. It doesn't count as a change of
 * yours (it skips the onModuleDataChange watchers). Its people come too.
 * @param {string} moduleId
 * @param {any} event  a local event (toLocalEvent)
 * @param {any} [serverEvent]  the server's, for the names of people it mentions
 */
export function putEvent(moduleId, event, serverEvent = null) {
  const module = getModule(moduleId);
  const current = module?.data.events?.find((e) => e.id === event.id);
  if (!module) return;
  const redraw = !current || shown(normalizeEvent(current)) !== shown(event);
  changeState((state) => {
    if (serverEvent) putPeople(state, peopleIn({ events: [serverEvent] }));
    const events = module.data.events ?? [];
    module.data = { ...module.data, events: current ? events.map((e) => (e.id === event.id ? event : e)) : [...events, event] };
  }, ...(redraw ? ['account', 'layout'] : []));
}

/** Take an event out of its calendar here (it's gone on the server). */
export function dropEvent(moduleId, eventId) {
  const module = getModule(moduleId);
  if (!module?.data.events?.some((e) => e.id === eventId)) return;
  changeState(() => {
    module.data = { ...module.data, events: module.data.events.filter((e) => e.id !== eventId) };
  }, 'account', 'layout');
}
