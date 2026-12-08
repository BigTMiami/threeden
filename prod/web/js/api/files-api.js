// @ts-check
/**
 * files-api.js — a server group's Files (Cycle 15).
 *
 * The Files module (type 'vault', js/modules/vault/) works on local data, as
 * always. On a group the 3den server keeps, this file:
 *
 *   loadFiles(spaceId)          puts the server's folders and files into the
 *                               page's Files modules (after the page loads)
 *   refreshFiles(spaceId, moduleId)   the same for one module, after a live
 *                               message (live.js)
 *   watchFilesChanges()         from then on, sends each change made here: a
 *                               new folder, a rename, a move, a delete
 *   uploadFiles(spaceId, moduleId, files, folderId)
 *                               sends files straight to storage, with a link
 *                               from the server, then tells the server
 *
 * A server file's `dataUrl` is its address on our server
 * (/api/v1/files/<id>/open), which sends the browser on to a fresh link in
 * storage, so pictures show and files open as before.
 * docs/dev_plan_files.md has the design.
 */

import { api, ApiError } from './client.js';
import { putPeople, memberIdOf } from './sync.js';
import { newId } from './events-api.js';
import { isServerPage, whenPageSaved } from './page-api.js';
import { changeState, getCurrentUser, getModule, getSpace, getSpaceOfModule, onModuleDataChange } from '../state/store.js';
import { showToast } from '../ui/toast.js';

const FILES = 'vault';
const LONGEST_SIDE = 2560; // photos are shrunk to this before upload

const ms = (iso) => (iso ? Date.parse(iso) : null);
const failed = (error, what) => showToast(error instanceof ApiError && error.status ? `${what}: ${error.message}` : `${what}: the 3den server didn’t answer.`);
const pathOf = (spaceId, moduleId) => `/v1/spaces/${spaceId}/files/${encodeURIComponent(moduleId)}`;

/** The address that opens a file (and shows a picture). */
export const openUrl = (fileId) => `/api/v1/files/${fileId}/open`;

// ─── The server's copy into local data ──────────────────────────────────────

function toLocalItems(found) {
  const folders = found.folders.map((f) => ({
    id: f.id, kind: 'folder', name: f.name, parentId: f.parent_id, server: true,
    createdBy: f.created_by ? memberIdOf(f.created_by.id) : null,
    updatedBy: f.created_by ? memberIdOf(f.created_by.id) : null, updatedAt: ms(f.created_at),
    serverAllowed: f.allowed,
  }));
  const files = found.files.map((f) => ({
    id: f.id, kind: 'file', name: f.name, parentId: f.folder_id, server: true,
    createdBy: f.uploaded_by ? memberIdOf(f.uploaded_by.id) : null,
    updatedBy: f.uploaded_by ? memberIdOf(f.uploaded_by.id) : null, updatedAt: ms(f.updated_at),
    file: { mimeType: f.type, size: f.size, dataUrl: openUrl(f.id) },
    serverAllowed: f.allowed,
  }));
  return [...folders, ...files];
}

function putModule(state, module, found) {
  const people = [...found.folders.map((f) => f.created_by), ...found.files.map((f) => f.uploaded_by)].filter(Boolean);
  putPeople(state, people);
  module.data = { ...module.data, items: toLocalItems(found) };
  module.serverFiles = { allowed: found.allowed, used: found.used, limit: found.limit, maxFile: found.max_file, ready: found.ready };
}

/**
 * What shows: not the times that differ by a moment between here and the
 * server, or what only the server adds. When this doesn't change, the
 * server's copy goes in without a redraw (which would close an open menu).
 */
const HIDDEN = new Set(['updatedAt', 'updatedBy', 'server', 'serverAllowed']);
const visible = (data) => JSON.stringify(data ?? null, (key, value) => (HIDDEN.has(key) ? undefined : value));

/** Put the server's copy in quietly (no change is sent back), and redraw only if what shows changed. */
function putQuietly(moduleId, put) {
  const before = visible(getModule(moduleId)?.data);
  changeState(put);
  if (visible(getModule(moduleId)?.data) !== before) changeState(() => {}, 'account', 'layout');
}

async function loadModule(spaceId, moduleId) {
  let found;
  try {
    found = await api(pathOf(spaceId, moduleId));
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
 * Every Files module on a group's page, from the server.
 * @param {string} spaceId
 * @param {string[]} [onlyIds]  just these modules (new ones on the page)
 */
export async function loadFiles(spaceId, onlyIds = null) {
  const space = getSpace(spaceId);
  if (!isServerPage(space)) return;
  const modules = space.modules.filter((m) => m.type === FILES && (!onlyIds || onlyIds.includes(m.id)));
  await Promise.all(modules.map((m) => loadModule(spaceId, m.id).catch(() => {})));
}

/** A Files module changed on the server (a live message): load it again, once our own changes are sent. */
export async function refreshFiles(spaceId, moduleId) {
  if (!getCurrentUser()?.server || !getModule(moduleId)) return;
  await (queues.get(moduleId) ?? Promise.resolve());
  await loadModule(spaceId, moduleId);
}

// ─── Sending changes ────────────────────────────────────────────────────────

/** Changes being sent, one at a time per module. */
const queues = new Map();

function inTurn(moduleId, job) {
  const next = (queues.get(moduleId) ?? Promise.resolve()).then(job).catch(() => {});
  queues.set(moduleId, next);
  return next;
}

/** Send one change. On a refusal, the server's copy shows again. */
function send(moduleId, spaceId, what, path, method, body) {
  return inTurn(moduleId, async () => {
    await whenPageSaved(spaceId); // a new Files module must be on the server's page first
    try {
      await api(path, { method, ...(body === undefined ? {} : { body }) });
    } catch (error) {
      failed(error, what);
      await loadModule(spaceId, moduleId).catch(() => {});
    }
  });
}

function filesChanges(module, spaceId, before, after) {
  const sends = [];
  const was = new Map((before?.items ?? []).map((i) => [i.id, i]));
  const now = new Map((after?.items ?? []).map((i) => [i.id, i]));
  const urlOf = (item) => (item.kind === 'folder' ? `/v1/folders/${item.id}` : `/v1/files/${item.id}`);
  for (const item of after?.items ?? []) {
    const old = was.get(item.id);
    if (!old) {
      // A new folder (files arrive through uploadFiles, already on the server).
      if (item.kind === 'folder' && !item.server) {
        sends.push(() => send(module.id, spaceId, 'The folder wasn’t made', `${pathOf(spaceId, module.id)}/folders`, 'POST', { id: item.id, name: item.name, parent_id: item.parentId ?? null }));
      }
      continue;
    }
    if (!old.server && !item.server) continue;
    const changes = {};
    if (item.name !== old.name) changes.name = item.name;
    if ((item.parentId ?? null) !== (old.parentId ?? null)) changes[item.kind === 'folder' ? 'parent_id' : 'folder_id'] = item.parentId ?? null;
    if (Object.keys(changes).length) sends.push(() => send(module.id, spaceId, 'Not saved', urlOf(item), 'PATCH', changes));
  }
  // Deleted: only the top one of each deleted tree (the server takes what's inside).
  for (const item of was.values()) {
    if (now.has(item.id) || !item.server) continue;
    if (item.parentId && was.has(item.parentId) && !now.has(item.parentId)) continue;
    sends.push(() => send(module.id, spaceId, 'Not deleted', urlOf(item), 'DELETE'));
  }
  return sends;
}

/** From now on, send each change made to a Files module on a server group's page. */
export function watchFilesChanges() {
  onModuleDataChange((module, before, after) => {
    if (module.type !== FILES) return;
    const space = getSpaceOfModule(module.id);
    if (!isServerPage(space) || !getCurrentUser()?.id || !after) return;
    for (const go of filesChanges(module, space.id, before, after)) go();
  });
}

// ─── Uploading ──────────────────────────────────────────────────────────────

/**
 * A photo, shrunk to LONGEST_SIDE and saved as JPEG, which also drops what's
 * hidden inside it (such as where it was taken). Anything else, or a photo
 * this browser can't read (HEIC, outside Safari), is sent as it is.
 * @param {File} file
 * @returns {Promise<File>}
 */
async function shrunk(file) {
  if (!/^image\/(jpeg|heic|heif)$/.test(file.type) || typeof createImageBitmap !== 'function') return file;
  try {
    const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' });
    const scale = Math.min(1, LONGEST_SIDE / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext('2d')?.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    const blob = await new Promise((done) => { canvas.toBlob(done, 'image/jpeg', 0.85); });
    if (!blob) return file;
    const name = file.name.replace(/\.(heic|heif|jpe?g)$/i, '') + '.jpg';
    return new File([blob], name, { type: 'image/jpeg', lastModified: file.lastModified });
  } catch {
    return file;
  }
}

/**
 * Send one file: ask the server for a link, send the file straight to
 * storage, then tell the server it's there. Returns the server's file.
 * @param {string} path  the uploads address (a Files module's, or the cover's)
 * @param {File} file
 * @param {object} [extra]  more for the server (folder_id)
 */
export async function sendFile(path, file, extra = {}) {
  const ready = await shrunk(file);
  const started = await api(path, {
    method: 'POST',
    body: { id: newId(), name: ready.name, size: ready.size, type: ready.type || 'application/octet-stream', ...extra },
  });
  const form = new FormData();
  for (const [key, value] of Object.entries(started.fields)) form.append(key, value);
  form.append('file', ready); // last: storage reads the fields first
  let sent;
  try {
    sent = await fetch(started.url, { method: 'POST', body: form });
  } catch {
    throw new ApiError(0, `“${ready.name}” couldn’t be sent.`);
  }
  if (!sent.ok) throw new ApiError(sent.status, `“${ready.name}” wasn’t taken (${sent.status}).`);
  return api(`/v1/files/${started.file.id}/done`, { method: 'POST' });
}

/**
 * Upload files into a Files module (folderId: null for the top level).
 * @param {string} spaceId
 * @param {string} moduleId
 * @param {File[]} files
 * @param {string | null} folderId
 */
export async function uploadFiles(spaceId, moduleId, files, folderId) {
  if (!files.length) return;
  const limits = getModule(moduleId)?.serverFiles;
  if (limits && !limits.ready) {
    showToast('Files isn’t set up on this server yet.');
    return;
  }
  showToast(files.length === 1 ? `Uploading “${files[0].name}”…` : `Uploading ${files.length} files…`);
  await inTurn(moduleId, async () => {
    await whenPageSaved(spaceId);
    let done = 0;
    for (const file of files) {
      try {
        await sendFile(`${pathOf(spaceId, moduleId)}/uploads`, file, { folder_id: folderId ?? null });
        done += 1;
      } catch (error) {
        failed(error, `“${file.name}” wasn’t uploaded`);
      }
    }
    if (done) showToast(done === 1 ? 'Uploaded 1 file.' : `Uploaded ${done} files.`);
  });
  await loadModule(spaceId, moduleId).catch(() => {});
}
