// @ts-check
/**
 * tasks-api.js — tasks on the server (Cycle 11; docs/dev_plan_3.md).
 *
 * Each of a server group's task lists is a Tasks module on the group's page,
 * with the id "tasks-<list id>" and `serverList` set. Your own list ("My
 * tasks") is the first Tasks module on your own page. The prototype's task
 * screens work unchanged: they save into the module, and the watcher here
 * compares the tasks before and after, and sends each difference:
 *
 *   a new task               POST /v1/task-lists/{id}/tasks (with an id made here)
 *   an edited one            PATCH /v1/tasks/{id}, with the version it started from
 *   ticked off, or back      PUT /v1/tasks/{id}/done (repeating ones come back)
 *   you take it, or leave    PUT /v1/tasks/{id}/me (yes or no)
 *   a deleted one            DELETE /v1/tasks/{id}; Undo: POST …/restore
 *   the Board view           PATCH /v1/task-lists/{id} (kept for Kanban later)
 *
 * Two people editing the same task: as for events (events-api.js), a 409
 * brings the task as it is now; different fields both stick, and the same
 * field asks "Use mine / Use Maya's".
 *
 * Adding a Tasks module to a server group's page makes a new list on the
 * server (its tasks go too). Removing one only hides it in this browser
 * until homepages are saved on the server (Cycle 12); deleting a list for
 * everyone is a button on its full page.
 *
 *   copyTaskLists(state, copy, lists)   from sync.js: a group's lists into its copy
 *   copyMyList(state, list)             from sync.js: your own list into your page
 *   watchTaskChanges(isConnected)       once, from server-mode.js
 *   refreshTaskList(listId, spaceId)    a live message said this list changed
 *   answerServerTask(taskId, listId, answer)   ✓ or ✕ in the bell
 *   setServerTaskReminder(task, lead)   Remind me
 *   deleteServerList(moduleId)          Delete this list (for everyone)
 */

import { api, ApiError } from './client.js';
import { putPeople, memberIdOf, accountIdOf, isServerId } from './sync.js';
import { ask, newId, browserTimeZone } from './events-api.js';
import { changeState, getState, getCurrentUser, getModule, getSpaceOfModule, onModuleDataChange, subscribe } from '../state/store.js';
import { normalizeTask } from '../modules/todo/todo-data.js';
import { useServerTaskReminders } from '../state/reminders.js';
import { todayKey, formatShortDate } from '../utils/dates.js';
import { showToast } from '../ui/toast.js';

export const listModuleId = (listId) => `tasks-${listId}`;

/** Remind me: the prototype says 'day' (the evening before); the server says 'evening'. */
const LEAD_HERE = { morning: 'morning', evening: 'day' };
const LEAD_THERE = { morning: 'morning', day: 'evening' };

// ─── Server shapes → local shapes ───────────────────────────────────────────

/** A server task in the prototype's task shape (todo-data.js). */
export function toLocalTask(t) {
  return normalizeTask({
    id: t.id,
    server: true,
    version: t.version,
    serverAllowed: t.allowed,
    text: t.text,
    done: t.done,
    assigneeIds: t.assignees.map((a) => memberIdOf(a.account.id)),
    acceptedIds: t.assignees.filter((a) => a.accepted).map((a) => memberIdOf(a.account.id)),
    due: t.due ?? '',
    priority: t.priority ?? '',
    notes: t.notes ?? '',
    subtasks: (t.subtasks ?? []).map((s) => ({ id: s.id, text: s.text, done: s.done })),
    repeat: t.repeat ?? '',
    doneCount: t.done_count ?? 0,
    ...(t.last_done_due ? { lastDone: { at: Date.parse(t.done_at ?? t.updated_at), due: t.last_done_due } } : {}),
    ...(t.done && t.done_at ? { completedAt: Date.parse(t.done_at) } : {}),
    ...(t.column_id ? { columnId: t.column_id } : {}),
    ...(t.color ? { color: t.color } : {}),
    createdAt: Date.parse(t.created_at),
    createdBy: t.created_by ? memberIdOf(t.created_by.id) : '',
    updatedBy: t.updated_by ? memberIdOf(t.updated_by.id) : '',
    myReminder: t.my_reminder ? LEAD_HERE[t.my_reminder] : null,
  });
}

/** Everyone a task mentions, for their names and faces. */
function peopleInTasks(tasks) {
  const people = new Map();
  for (const t of tasks) {
    for (const a of t.assignees) people.set(a.account.id, a.account);
    for (const p of [t.created_by, t.updated_by]) if (p) people.set(p.id, p);
  }
  return [...people.values()];
}

/** The module's data with the server's tasks (and Board view) in it. */
function dataFor(module, list) {
  const board = list.board ?? {};
  return {
    ...module.data,
    ...(board.view ? { view: board.view } : {}),
    ...(board.columns ? { columns: board.columns } : {}),
    tasks: list.tasks.map(toLocalTask),
  };
}

function newListModule(list) {
  return {
    id: listModuleId(list.id), type: 'todo', title: list.name, span: 6, rows: 10,
    serverList: list.id, serverAllowed: list.allowed, data: { tasks: [] },
  };
}

/**
 * A group's lists into its local copy (in a changeState): each list's module
 * is added or brought up to date; lists gone from the server go here too.
 * Lists hidden in this browser stay hidden.
 * @param {any} state
 * @param {any} copy  the group's local copy
 * @param {any[]} lists  GET /v1/spaces/{id}/task-lists
 */
export function copyTaskLists(state, copy, lists) {
  const ids = new Set(lists.map((l) => l.id));
  copy.hiddenTaskLists = (copy.hiddenTaskLists ?? []).filter((id) => ids.has(id));
  const hidden = new Set(copy.hiddenTaskLists);
  copy.modules = copy.modules.filter((m) => !m.serverList || ids.has(m.serverList));
  putPeople(state, peopleInTasks(lists.flatMap((l) => l.tasks)));
  for (const list of lists) {
    if (hidden.has(list.id)) continue;
    let module = copy.modules.find((m) => m.serverList === list.id);
    if (!module) {
      module = newListModule(list);
      copy.modules.push(module);
    }
    Object.assign(module, { title: list.name, serverAllowed: list.allowed });
    module.data = dataFor(module, list);
  }
  rememberLists(copy);
}

/** Tasks already on your page before it was on the server: sent once it's bound. */
let toUpload = [];

/**
 * Your own list into your own page (in a changeState): the page's first
 * Tasks module becomes it (anything already in it is sent to the server),
 * or a new "My tasks" module if there's none.
 * @param {any} state
 * @param {any} list  GET /v1/me/task-list
 */
export function copyMyList(state, list) {
  const me = getCurrentUser();
  const home = state.spaces.find((s) => s.kind === 'personal' && s.memberIds[0] === me?.id);
  if (!home) return;
  putPeople(state, peopleInTasks(list.tasks));
  let module = home.modules.find((m) => m.serverList === list.id)
    ?? home.modules.find((m) => m.type === 'todo' && !m.serverList && m.data?.view !== 'lists');
  if (!module) {
    module = newListModule(list);
    home.modules.push(module);
  } else if (!module.serverList) {
    // Your page's own list from before: it becomes the server's, and its tasks go there.
    const known = new Set(list.tasks.map((t) => t.id));
    toUpload = (module.data?.tasks ?? []).filter((t) => !known.has(t.id)).map((t) => ({ listId: list.id, task: t }));
    Object.assign(module, { id: listModuleId(list.id), serverList: list.id });
  }
  module.serverAllowed = list.allowed;
  module.data = dataFor(module, { ...list, tasks: [...list.tasks] });
}

/** After a sync: send what was on your page before it was on the server. */
export function uploadWaitingTasks() {
  const waiting = toUpload;
  toUpload = [];
  for (const { listId, task } of waiting) {
    const raw = isServerId(task.id) ? task : { ...task, id: newId() };
    const module = getModule(listModuleId(listId));
    if (module) {
      changeState(() => { module.data = { ...module.data, tasks: [...module.data.tasks, { ...raw, server: true, version: 1 }] }; }, 'layout');
    }
    sendNew(listModuleId(listId), listId, raw);
  }
}

// ─── Putting the server's copy back ─────────────────────────────────────────

/** The module showing this list here, if any. */
function moduleOfList(listId) {
  const byId = getModule(listModuleId(listId));
  if (byId) return byId;
  for (const space of getState().spaces) {
    const found = space.modules.find((m) => m.serverList === listId);
    if (found) return found;
  }
  return null;
}

/** What the screens show of a task, to tell whether a redraw is needed. */
const shown = (t) => JSON.stringify([
  t.text, t.done, t.due, t.priority, t.notes, t.subtasks, t.repeat, t.doneCount, t.assigneeIds, t.acceptedIds,
  t.columnId, t.color, t.myReminder, t.serverAllowed,
]);

/**
 * Put the server's copy of a task into its list here, and redraw if that
 * changes what's on screen. It doesn't count as a change of yours (the
 * watchers don't see it).
 * @param {string} listId
 * @param {any} saved  the server's task
 */
function putTask(listId, saved) {
  const module = moduleOfList(listId);
  if (!module) return;
  const task = toLocalTask(saved);
  const tasks = module.data.tasks ?? [];
  const current = tasks.find((t) => t.id === task.id);
  const redraw = !current || shown(normalizeTask(current)) !== shown(task);
  changeState((state) => {
    putPeople(state, peopleInTasks([saved]));
    module.data = { ...module.data, tasks: current ? tasks.map((t) => (t.id === task.id ? task : t)) : [...tasks, task] };
  }, ...(redraw ? ['account', 'layout'] : []));
}

function dropTask(listId, taskId) {
  const module = moduleOfList(listId);
  if (!module?.data.tasks?.some((t) => t.id === taskId)) return;
  changeState(() => {
    module.data = { ...module.data, tasks: module.data.tasks.filter((t) => t.id !== taskId) };
  }, 'account', 'layout');
}

// ─── Local task → the server's fields ───────────────────────────────────────

const accountIds = (memberIds) => [...new Set((memberIds ?? []).map(accountIdOf).filter(Boolean))];

function serverFields(raw) {
  const t = normalizeTask(raw);
  return {
    text: t.text,
    due: t.due || null,
    priority: t.priority || '',
    notes: t.notes ?? '',
    subtasks: (t.subtasks ?? []).map((s) => ({ id: String(s.id), text: s.text ?? '', done: Boolean(s.done) })),
    repeat: t.repeat || '',
    column_id: t.columnId ?? '',
    color: t.color ?? '',
    assignees: accountIds(t.assigneeIds),
  };
}

/** The fields, in the groups the conflict dialog shows. */
const FIELDS = [
  { id: 'text', label: 'Task' },
  { id: 'due', label: 'Due' },
  { id: 'priority', label: 'Priority' },
  { id: 'notes', label: 'Notes' },
  { id: 'subtasks', label: 'Subtasks' },
  { id: 'repeat', label: 'Repeats' },
  { id: 'column_id', label: 'Column' },
  { id: 'color', label: 'Color' },
  { id: 'assignees', label: 'People' },
];

const sameValue = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** Which fields differ between two local tasks. */
function changedFields(a, b) {
  const fa = serverFields(a);
  const fb = serverFields(b);
  return FIELDS.map((f) => f.id).filter((id) => !sameValue(fa[id], fb[id]));
}

function bodyFor(fieldIds, raw) {
  const fields = serverFields(raw);
  return Object.fromEntries(fieldIds.map((id) => [id, fields[id]]));
}

function describe(fieldId, raw) {
  const t = normalizeTask(raw);
  switch (fieldId) {
    case 'due': return t.due ? formatShortDate(t.due) : 'No due date';
    case 'priority': return t.priority || 'None';
    case 'notes': return t.notes ? (t.notes.length > 80 ? `${t.notes.slice(0, 80)}…` : t.notes) : 'No notes';
    case 'subtasks': return `${t.subtasks.length} subtasks`;
    case 'repeat': return t.repeat || 'Doesn’t repeat';
    case 'assignees': return `${t.assigneeIds.length} people`;
    default: return String(t[fieldId === 'column_id' ? 'columnId' : fieldId] ?? '');
  }
}

// ─── Sending, one task at a time ─────────────────────────────────────────────

const queues = new Map(); // taskId (or list id) → the last send
const ownVersions = new Map(); // taskId → Map(version sent → version it became)
const listReady = new Map(); // list id → its creation, for tasks added meanwhile

function inTurn(key, job) {
  const next = (queues.get(key) ?? Promise.resolve()).then(job).catch((error) => { console.error(error); });
  queues.set(key, next);
  next.finally(() => { if (queues.get(key) === next) queues.delete(key); });
  return next;
}

function versionFor(taskId, version) {
  const chain = ownVersions.get(taskId);
  let v = version;
  while (chain?.has(v)) v = chain.get(v);
  return v;
}

function remember(taskId, from, to) {
  if (from === to) return;
  if (!ownVersions.has(taskId)) ownVersions.set(taskId, new Map());
  ownVersions.get(taskId).set(from, to);
}

const firstName = (person) => person?.name?.split(' ')[0] ?? 'Someone';
const failed = (error, what) => showToast(error instanceof ApiError ? `${what}: ${error.message}` : `${what}.`);

function sendNew(moduleId, listId, raw) {
  inTurn(raw.id, async () => {
    await listReady.get(listId);
    try {
      const t = normalizeTask(raw);
      const saved = await api(`/v1/task-lists/${listId}/tasks`, {
        method: 'POST', body: { id: raw.id, done: Boolean(t.done), ...serverFields(raw) },
      });
      putTask(listId, saved);
    } catch (error) {
      dropTask(listId, raw.id);
      failed(error, `“${raw.text}” wasn’t added`);
    }
  });
}

function sendEdit(listId, base, mine, fieldIds) {
  inTurn(mine.id, async () => {
    const version = versionFor(mine.id, base.version);
    try {
      const saved = await api(`/v1/tasks/${mine.id}`, { method: 'PATCH', body: { version, ...bodyFor(fieldIds, mine) } });
      remember(mine.id, version, saved.version);
      putTask(listId, saved);
    } catch (error) {
      if (error instanceof ApiError && error.status === 409 && error.data?.task) {
        await resolveConflict(listId, base, mine, error.data.task);
        return;
      }
      refreshTaskList(listId).catch(() => {});
      failed(error, 'Not saved');
    }
  });
}

async function sendOnTop(listId, mine, fieldIds, theirs) {
  if (!fieldIds.length) { putTask(listId, theirs); return; }
  try {
    const saved = await api(`/v1/tasks/${mine.id}`, { method: 'PATCH', body: { version: theirs.version, ...bodyFor(fieldIds, mine) } });
    remember(mine.id, theirs.version, saved.version);
    putTask(listId, saved);
  } catch (error) {
    if (error instanceof ApiError && error.status === 409 && error.data?.task) {
      await resolveConflict(listId, toLocalTask(theirs), mine, error.data.task);
      return;
    }
    putTask(listId, theirs);
    failed(error, 'Not saved');
  }
}

/** Someone else changed (or deleted) the task since you started. */
async function resolveConflict(listId, base, mine, theirs) {
  const who = firstName(theirs.updated_by);
  const mineFields = changedFields(base, mine);
  if (theirs.deleted_at) {
    const choice = await ask({
      title: `${who} deleted this task`,
      text: `“${mine.text}” was deleted while you were changing it.`,
      choices: [{ id: 'restore', label: 'Put it back with my changes', primary: true }, { id: 'leave', label: 'Leave it deleted' }],
    });
    if (choice !== 'restore') { dropTask(listId, mine.id); return; }
    try {
      const restored = await api(`/v1/tasks/${mine.id}/restore`, { method: 'POST' });
      await sendOnTop(listId, mine, changedFields(toLocalTask(restored), mine), restored);
    } catch (error) {
      dropTask(listId, mine.id);
      failed(error, 'It couldn’t be put back');
    }
    return;
  }
  const theirsLocal = toLocalTask(theirs);
  const theirFields = changedFields(base, theirsLocal);
  const a = serverFields(mine);
  const b = serverFields(theirsLocal);
  const clashes = FIELDS.filter((f) => mineFields.includes(f.id) && theirFields.includes(f.id) && !sameValue(a[f.id], b[f.id]));
  if (!clashes.length) { await sendOnTop(listId, mine, mineFields, theirs); return; }
  const choice = await ask({
    title: `${who} changed this task while you were changing it`,
    text: `You both changed ${clashes.length === 1 ? 'this' : 'these'}. Which should it be?`,
    rows: clashes.map((f) => ({ label: f.label, theirs: describe(f.id, theirsLocal), mine: describe(f.id, mine) })),
    theirsLabel: `${who}’s`,
    choices: [{ id: 'mine', label: 'Use mine', primary: true }, { id: 'theirs', label: `Use ${who}’s` }],
  });
  const keep = choice === 'mine' ? mineFields : mineFields.filter((id) => !clashes.some((f) => f.id === id));
  await sendOnTop(listId, mine, keep, theirs);
}

function sendDone(listId, taskId, done) {
  inTurn(taskId, async () => {
    try {
      putTask(listId, await api(`/v1/tasks/${taskId}/done`, { method: 'PUT', body: { done, today: todayKey() } }));
    } catch (error) {
      refreshTaskList(listId).catch(() => {});
      failed(error, 'Not saved');
    }
  });
}

function sendMe(listId, taskId, answer) {
  return inTurn(taskId, async () => {
    try {
      putTask(listId, await api(`/v1/tasks/${taskId}/me`, { method: 'PUT', body: { answer } }));
    } catch (error) {
      refreshTaskList(listId).catch(() => {});
      failed(error, 'Not saved');
    }
  });
}

const deletedHere = new Map(); // taskId → the copy deleted

function sendDelete(listId, was) {
  deletedHere.set(was.id, was);
  inTurn(was.id, async () => {
    try {
      await api(`/v1/tasks/${was.id}`, { method: 'DELETE' });
    } catch (error) {
      deletedHere.delete(was.id);
      refreshTaskList(listId).catch(() => {});
      failed(error, 'Not deleted');
    }
  });
}

function sendRestore(listId, raw) {
  const was = deletedHere.get(raw.id);
  deletedHere.delete(raw.id);
  inTurn(raw.id, async () => {
    try {
      const restored = await api(`/v1/tasks/${raw.id}/restore`, { method: 'POST' });
      await sendOnTop(listId, raw, changedFields(was ?? raw, raw), restored);
    } catch (error) {
      dropTask(listId, raw.id);
      failed(error, 'It couldn’t be put back');
    }
  });
}

function sendBoard(listId, data) {
  inTurn(listId, async () => {
    const board = { ...(data.view ? { view: data.view } : {}), ...(data.columns ? { columns: data.columns } : {}) };
    await api(`/v1/task-lists/${listId}`, { method: 'PATCH', body: { board } }).catch(() => {});
  });
}

/** Give a new task a server id (in the saved data itself). */
function named(data, raw) {
  if (isServerId(raw.id)) return raw;
  const item = { ...raw, id: newId(), server: true, version: 1 };
  data.tasks = data.tasks.map((t) => (t === raw ? item : t));
  return item;
}

// ─── The watcher ─────────────────────────────────────────────────────────────

/** Where you are on a task: 'off', 'asked' (not said yes yet), or 'on'. */
function myPlace(task, meId) {
  if (!(task.assigneeIds ?? []).includes(meId)) return 'off';
  return (task.acceptedIds ?? task.assigneeIds ?? []).includes(meId) ? 'on' : 'asked';
}

const othersOn = (task, meId) => (task.assigneeIds ?? []).filter((id) => id !== meId).sort().join();

/**
 * Watch saves to server task lists and send them. Called once, by
 * server-mode.js; `isConnected()` is false when the server couldn't be
 * reached at start-up (then changes are put back, not kept only here).
 * @param {() => boolean} isConnected
 */
export function watchTaskChanges(isConnected) {
  useServerTaskReminders(setServerTaskReminder);
  onModuleDataChange((module, before, after) => {
    const listId = module.serverList;
    const me = getCurrentUser();
    if (!listId || !me?.server || !Array.isArray(after?.tasks)) return;
    const old = new Map((before?.tasks ?? []).map((t) => [t.id, t]));
    const now = new Map(after.tasks.map((t) => [t.id, t]));
    const changes = [];

    for (const raw of after.tasks) {
      const was = old.get(raw.id);
      if (!was) {
        if (deletedHere.has(raw.id)) changes.push(() => sendRestore(listId, raw));
        else if (!raw.server) {
          const item = named(after, raw);
          changes.push(() => sendNew(module.id, listId, item));
        }
        continue;
      }
      if (raw === was) continue;
      const a = normalizeTask(was);
      const b = normalizeTask(raw);
      // Ticking off (a repeating task comes back with its next date instead).
      let skip = [];
      if ((b.doneCount ?? 0) !== (a.doneCount ?? 0)) {
        changes.push(() => sendDone(listId, b.id, (b.doneCount ?? 0) > (a.doneCount ?? 0)));
        skip = ['due', 'subtasks'];
      } else if (Boolean(b.done) !== Boolean(a.done)) {
        changes.push(() => sendDone(listId, b.id, Boolean(b.done)));
      }
      // You taking it, saying yes, or leaving: its own request.
      let fields = changedFields(a, b).filter((id) => !skip.includes(id));
      if (othersOn(a, me.id) === othersOn(b, me.id)) {
        fields = fields.filter((id) => id !== 'assignees');
        const placeBefore = myPlace(a, me.id);
        const placeNow = myPlace(b, me.id);
        if (placeBefore !== placeNow) changes.push(() => sendMe(listId, b.id, placeNow === 'off' ? 'no' : 'yes'));
      }
      if (fields.length) changes.push(() => sendEdit(listId, a, b, fields));
    }
    for (const was of before?.tasks ?? []) {
      if (was.server && !now.has(was.id)) changes.push(() => sendDelete(listId, was));
    }
    if (!sameValue([before?.view, before?.columns], [after.view, after.columns])) changes.push(() => sendBoard(listId, after));
    if (!changes.length) return;

    if (!isConnected() || !me.server) {
      changeState(() => { module.data = before; }, 'account', 'layout');
      showToast('Couldn’t reach the 3den server, so your change wasn’t saved.');
      return;
    }
    for (const send of changes) send();
  });
  subscribe('layout', noticeListsAddedAndRemoved);
}

// ─── Lists added and removed on a page ──────────────────────────────────────

/** The lists each server group's page showed last time: space id → list ids. */
const shownLists = new Map();

function rememberLists(copy) {
  shownLists.set(copy.id, new Set(copy.modules.filter((m) => m.serverList).map((m) => m.serverList)));
}

/**
 * After any change to a page: a new Tasks module on a server group's page
 * becomes a list on the server; a list's module taken off the page is
 * hidden here (until Cycle 12 saves pages on the server).
 */
function noticeListsAddedAndRemoved() {
  if (!getCurrentUser()?.server) return;
  for (const space of getState().spaces) {
    if (!space.server || space.serverVisit) continue;
    for (const module of space.modules) {
      if (module.type === 'todo' && !module.serverList && !module.localOnly) createList(space, module);
    }
    const present = new Set(space.modules.filter((m) => m.serverList).map((m) => m.serverList));
    const before = shownLists.get(space.id) ?? new Set();
    const hidden = new Set(space.hiddenTaskLists ?? []);
    let changed = false;
    for (const id of before) if (!present.has(id) && !hidden.has(id)) { hidden.add(id); changed = true; }
    for (const id of present) if (hidden.delete(id)) changed = true;
    if (changed) changeState(() => { space.hiddenTaskLists = [...hidden]; });
    shownLists.set(space.id, present);
  }
}

function createList(space, module) {
  const listId = newId();
  const localTasks = (module.data?.tasks ?? []).map((t) => ({ ...t, id: isServerId(t.id) ? t.id : newId(), server: true, version: 1 }));
  changeState(() => {
    Object.assign(module, { id: listModuleId(listId), serverList: listId });
    module.data = { ...module.data, tasks: localTasks };
  }, 'layout');
  const made = api(`/v1/spaces/${space.id}/task-lists`, {
    method: 'POST',
    body: { id: listId, name: module.title || 'Tasks', board: { ...(module.data.view ? { view: module.data.view } : {}), ...(module.data.columns ? { columns: module.data.columns } : {}) } },
  }).then((list) => {
    changeState(() => { module.serverAllowed = list.allowed; });
  }).catch((error) => {
    changeState(() => { delete module.serverList; module.localOnly = true; }, 'layout');
    failed(error, 'This list stays in this browser');
    throw error;
  });
  listReady.set(listId, made.catch(() => {}));
  for (const task of localTasks) sendNew(module.id, listId, task);
}

// ─── Live updates, the bell, Remind me, deleting a list ─────────────────────

/** Is a task being typed into right now (its details, or the add box)? */
function isTaskBeingEdited() {
  if (typeof document === 'undefined') return false;
  const el = document.activeElement;
  if (!el || !['INPUT', 'TEXTAREA'].includes(el.tagName) || /** @type {HTMLInputElement} */ (el).type === 'checkbox') return false;
  return Boolean(el.closest('.todo-details, .todo-page, [class*="todo"]'));
}

const waiting = new Map(); // list id → group id, waiting for typing to stop
/** @type {ReturnType<typeof setInterval> | null} */
let editWatch = null;

/**
 * A live message said this list changed: ask for its group's lists (or your
 * own list) again. While you're typing in a task, it waits.
 * @param {string} listId
 * @param {string | null} [spaceId]  null for your own list
 */
export async function refreshTaskList(listId, spaceId = undefined) {
  if (!getCurrentUser()?.server) return;
  const space = spaceId === undefined ? getSpaceOfModule(moduleOfList(listId)?.id ?? '') : null;
  const groupId = spaceId === undefined ? (space?.server ? space.id : null) : spaceId;
  if (isTaskBeingEdited()) {
    waiting.set(listId, groupId);
    editWatch ??= setInterval(() => {
      if (isTaskBeingEdited()) return;
      const all = [...waiting];
      waiting.clear();
      if (editWatch) { clearInterval(editWatch); editWatch = null; }
      for (const [id, group] of all) refreshTaskList(id, group).catch(() => {});
    }, 1000);
    return;
  }
  if (groupId) {
    const lists = await api(`/v1/spaces/${groupId}/task-lists`);
    changeState((state) => {
      const copy = state.spaces.find((s) => s.id === groupId);
      if (copy) copyTaskLists(state, copy, lists);
    }, 'account', 'layout');
  } else {
    const list = await api('/v1/me/task-list');
    changeState((state) => copyMyList(state, list), 'account', 'layout');
  }
}

/**
 * ✓ or ✕ on "Maya asked you to do …" in the bell.
 * @param {string} taskId
 * @param {string} listId
 * @param {'yes' | 'no'} answer
 */
export function answerServerTask(taskId, listId, answer) {
  return sendMe(listId, taskId, answer);
}

/**
 * Remind me, for a server task (reminders.js calls this instead of keeping
 * the reminder in this browser). Returns { lead } or null, as setTaskReminder does.
 * @param {any} task
 * @param {string | null} lead  'morning' | 'day' | null
 */
export function setServerTaskReminder(task, lead) {
  const listId = moduleOfListForTask(task.id);
  inTurn(task.id, async () => {
    try {
      const saved = await api(`/v1/tasks/${task.id}/reminder`, {
        method: 'PUT', body: { lead: lead ? LEAD_THERE[lead] : null, time_zone: browserTimeZone() },
      });
      if (listId) putTask(listId, saved);
    } catch (error) {
      failed(error, 'The reminder wasn’t saved');
    }
  });
  return lead ? { lead } : null;
}

function moduleOfListForTask(taskId) {
  for (const space of getState().spaces) {
    for (const module of space.modules) {
      if (module.serverList && module.data?.tasks?.some((t) => t.id === taskId)) return module.serverList;
    }
  }
  return null;
}

/**
 * Delete a server list, for everyone (after asking). Resolves true if it's gone.
 * @param {string} moduleId
 */
export async function deleteServerList(moduleId) {
  const module = getModule(moduleId);
  const space = getSpaceOfModule(moduleId);
  if (!module?.serverList || !space?.server) return false;
  const choice = await ask({
    title: `Delete “${module.title}” for everyone?`,
    text: 'The list and all its tasks go, for everyone in the group. This can’t be undone.',
    choices: [{ id: 'delete', label: 'Delete the list', primary: true }, { id: 'keep', label: 'Keep it' }],
  });
  if (choice !== 'delete') return false;
  try {
    await api(`/v1/task-lists/${module.serverList}`, { method: 'DELETE' });
  } catch (error) {
    failed(error, 'Not deleted');
    return false;
  }
  changeState(() => { space.modules = space.modules.filter((m) => m.id !== moduleId); }, 'account', 'layout');
  showToast(`Deleted “${module.title}”.`);
  return true;
}

/** Can this list be deleted for everyone, by you? */
export const canDeleteServerList = (moduleId) => {
  const module = getModule(moduleId);
  return Boolean(module?.serverList && module.serverAllowed?.manage && getSpaceOfModule(moduleId)?.server);
};
