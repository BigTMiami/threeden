// @ts-check
/**
 * groups-api.js — what the group screens do in a server group (Cycle 6).
 *
 * The prototype's group actions (js/state/groups.js) change local data
 * right away. For a group that lives on the server (`space.server`), the
 * screens call these instead: each sends the change to the API, then
 * syncs (js/api/sync.js), so the screen redraws from what the server says.
 * A refusal shows the server's sentence in a toast and resolves null (or
 * false); nothing changes here.
 *
 *   createServerGroup(fields)          POST /v1/spaces
 *   saveServerDraft(space, draft)      the settings page's Save: details and
 *                                      permissions (PATCH), then roles and
 *                                      removals, one request each
 *   setServerInviteExpiry(space, v)    PATCH invite_expiry
 *   newServerInviteLink(space)         POST /invite (the old link stops)
 *   turnOffServerInviteLink(space)     DELETE /invite
 *   answerServerJoinRequest(space, memberId, yes)
 *   joinServerGroup(space)             a public group: 'joined' or 'requested'
 *   withdrawServerRequest(space)
 *   leaveServerGroup(space), handOverServerGroup(space, memberId), deleteServerGroup(space)
 *   previewServerInvite(code), acceptServerInvite(code)    the invite page
 *   serverGroupHistory(space)          the audit log, for admins
 *
 * Covers and invitations (Cycle 17):
 *   setServerCoverPhoto(spaceId, image)  upload a photo (and its small square), then PUT /cover
 *   inviteToServerGroup(space, who)      { username } or { accountId }
 *   cancelServerInvitation(space, memberId)
 *   peopleToInvite(space)                people in your other groups
 *   answerServerInvitation(spaceId, yes) accept (true) or decline
 */

import { api, ApiError } from './client.js';
import { syncFromServer } from './sync.js';
import { changeState, getSpace } from '../state/store.js';
import { updateAppearance } from '../state/groups.js';
import { showToast } from '../ui/toast.js';
import { sendCoverPhoto } from './covers-api.js';

/** "m-<account id>" → the account id. */
const accountIdOf = (memberId) => memberId.replace(/^m-/, '');

/**
 * Run a request; on a refusal, toast the server's sentence and resolve null.
 * An empty answer ("204 No Content") resolves true.
 * @param {() => Promise<any>} request
 * @param {string} fallback  said when there's no sentence (the server didn't answer)
 * @returns {Promise<any>}
 */
async function attempt(request, fallback) {
  try {
    return (await request()) ?? true;
  } catch (error) {
    showToast(error instanceof ApiError && error.status ? error.message : fallback);
    return null;
  }
}

/** Sync, quietly: a failure leaves the last copy. */
const resync = () => syncFromServer().catch((error) => console.warn('[3den] Couldn’t refresh your groups:', error));

/**
 * @param {{ name: string, description?: string, visibility?: string, joining?: string, groupType?: string }} fields
 * @returns {Promise<string | null>} the new group's id
 */
export async function createServerGroup({ groupType = '', ...fields }) {
  const space = await attempt(() => api('/v1/spaces', { method: 'POST', body: fields }), 'The group wasn’t made: the 3den server didn’t answer.');
  if (!space) return null;
  await resync();
  // The group type is the prototype's and stays in this browser, like the look.
  if (groupType && getSpace(space.id)) changeState(() => { getSpace(space.id).groupType = groupType; }, 'space');
  return space.id;
}

/**
 * The settings page's Save, for a server group. Resolves true if everything
 * was saved; on a refusal, what was saved before it stays saved, and the
 * draft is kept so the rest can be tried again.
 * @param {any} space
 * @param {{ details?: any, permissions?: Record<string, string>, roles?: Record<string, string>, removed?: string[], appearance?: any }} draft
 */
export async function saveServerDraft(space, draft) {
  const body = {};
  if (draft.details) {
    for (const key of ['name', 'description', 'visibility', 'joining']) {
      if (draft.details[key] !== undefined && draft.details[key] !== space[key]) body[key] = draft.details[key];
    }
  }
  if (draft.permissions) body.permissions = { ...space.permissions, ...draft.permissions };
  const steps = [];
  if (Object.keys(body).length) {
    steps.push(() => api(`/v1/spaces/${space.id}`, { method: 'PATCH', body: { ...body, version: space.serverVersion } }));
  }
  for (const [memberId, role] of Object.entries(draft.roles ?? {})) {
    steps.push(() => api(`/v1/spaces/${space.id}/members/${accountIdOf(memberId)}`, { method: 'PATCH', body: { role } }));
  }
  for (const memberId of draft.removed ?? []) {
    steps.push(() => api(`/v1/spaces/${space.id}/members/${accountIdOf(memberId)}`, { method: 'DELETE' }));
  }
  let saved = true;
  for (const step of steps) {
    if ((await attempt(step, 'Not saved: the 3den server didn’t answer.')) === null) { saved = false; break; }
  }
  if (saved) {
    // The look and the group type are kept in this browser for now.
    if (draft.appearance) updateAppearance(space.id, draft.appearance);
    if (draft.details?.groupType !== undefined) changeState(() => { space.groupType = draft.details.groupType; }, 'space');
  }
  await resync();
  return saved;
}

/** @param {any} space @param {string} inviteExpiry 'never' | '1d' | '7d' | '30d' */
export async function setServerInviteExpiry(space, inviteExpiry) {
  const done = await attempt(() => api(`/v1/spaces/${space.id}`, { method: 'PATCH', body: { invite_expiry: inviteExpiry } }), 'Not saved: the 3den server didn’t answer.');
  await resync();
  return done !== null;
}

/** @param {any} space */
export async function newServerInviteLink(space) {
  const invite = await attempt(() => api(`/v1/spaces/${space.id}/invite`, { method: 'POST' }), 'No new link: the 3den server didn’t answer.');
  await resync();
  return invite?.code ?? null;
}

/** @param {any} space */
export async function turnOffServerInviteLink(space) {
  const done = await attempt(() => api(`/v1/spaces/${space.id}/invite`, { method: 'DELETE' }), 'The link is still on: the 3den server didn’t answer.');
  await resync();
  return done !== null;
}

/** @param {any} space @param {string} memberId @param {boolean} yes */
export async function answerServerJoinRequest(space, memberId, yes) {
  const url = `/v1/spaces/${space.id}/join-requests/${accountIdOf(memberId)}`;
  const done = await attempt(() => (yes ? api(`${url}/accept`, { method: 'POST' }) : api(url, { method: 'DELETE' })), 'Not answered: the 3den server didn’t answer.');
  await resync();
  return done !== null;
}

/**
 * Join a public group that's open, or ask to join one that asks.
 * @param {any} space
 * @returns {Promise<'joined' | 'requested' | null>}
 */
export async function joinServerGroup(space) {
  const after = await attempt(() => api(`/v1/spaces/${space.id}/join`, { method: 'POST' }), 'The 3den server didn’t answer. Try again.');
  if (!after) return null;
  if (after.role) { await resync(); return 'joined'; }
  changeState(() => { const copy = getSpace(space.id); if (copy) copy.serverRequested = true; }, 'space');
  return 'requested';
}

/** @param {any} space */
export async function withdrawServerRequest(space) {
  const done = await attempt(() => api(`/v1/spaces/${space.id}/join`, { method: 'DELETE' }), 'The 3den server didn’t answer. Try again.');
  if (done !== null) changeState(() => { const copy = getSpace(space.id); if (copy) copy.serverRequested = false; }, 'space');
  return done !== null;
}

/** @param {any} space @param {string} myMemberId */
export async function leaveServerGroup(space, myMemberId) {
  const done = await attempt(() => api(`/v1/spaces/${space.id}/members/${accountIdOf(myMemberId)}`, { method: 'DELETE' }), 'You’re still in the group: the 3den server didn’t answer.');
  await resync();
  return done !== null;
}

/** @param {any} space @param {string} memberId */
export async function handOverServerGroup(space, memberId) {
  const done = await attempt(() => api(`/v1/spaces/${space.id}/owner`, { method: 'POST', body: { account_id: accountIdOf(memberId) } }), 'Not handed over: the 3den server didn’t answer.');
  await resync();
  return done !== null;
}

/** @param {any} space */
export async function deleteServerGroup(space) {
  const done = await attempt(() => api(`/v1/spaces/${space.id}`, { method: 'DELETE' }), 'Not deleted: the 3den server didn’t answer.');
  await resync();
  return done !== null;
}

/**
 * What an invite link is for. Resolves null if the server says it doesn't work.
 * @param {string} code
 * @returns {Promise<any | null>}
 */
export async function previewServerInvite(code) {
  try {
    return await api(`/v1/invites/${encodeURIComponent(code)}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

/** @param {string} code  @returns {Promise<string | null>} the group's id */
export async function acceptServerInvite(code) {
  const space = await attempt(() => api(`/v1/invites/${encodeURIComponent(code)}/accept`, { method: 'POST' }), 'You didn’t join: the 3den server didn’t answer.');
  if (!space) return null;
  await resync();
  return space.id;
}

/** The group's history, newest first (admins and the owner). @param {any} space */
export async function serverGroupHistory(space) {
  try {
    return await api(`/v1/spaces/${space.id}/audit`);
  } catch {
    return null;
  }
}

// ─── Covers and invitations (Cycle 17) ──────────────────────────────────────

/**
 * Make a photo the group's cover: upload it, then save just the cover
 * (PUT /cover). Resolves true once it's saved.
 * @param {string} spaceId
 * @param {string} image  a data URL, already shrunk (js/groups/appearance.js, readCoverImage)
 */
export async function setServerCoverPhoto(spaceId, image) {
  const saved = await attempt(async () => {
    // With a small square for lists (Cycle 18).
    const { photo, small } = await sendCoverPhoto(`/v1/spaces/${spaceId}/cover/uploads`, image);
    return api(`/v1/spaces/${spaceId}/cover`, { method: 'PUT', body: { kind: 'photo', file_id: photo.id, small_file_id: small?.id ?? null } });
  }, 'The cover photo wasn’t saved: the 3den server didn’t answer.');
  if (saved) await resync();
  return Boolean(saved);
}

/**
 * Invite someone who's already on 3den. Resolves their name, or null (the
 * server's reason is in a toast).
 * @param {any} space
 * @param {{ username?: string, accountId?: string }} who
 */
export async function inviteToServerGroup(space, { username, accountId }) {
  const body = accountId ? { account_id: accountId } : { username };
  const sent = await attempt(() => api(`/v1/spaces/${space.id}/invitations`, { method: 'POST', body }), 'The invitation wasn’t sent: the 3den server didn’t answer.');
  if (!sent) return null;
  await resync();
  return sent.account.name;
}

/** Cancel an invitation that hasn't been answered. */
export async function cancelServerInvitation(space, memberId) {
  const done = await attempt(() => api(`/v1/spaces/${space.id}/invitations/${accountIdOf(memberId)}`, { method: 'DELETE' }), 'The invitation wasn’t cancelled: the 3den server didn’t answer.');
  if (done) await resync();
  return Boolean(done);
}

/**
 * People in your other groups who aren't in this one or invited to it, for
 * the suggestions under Invite people. Empty if the server didn't answer.
 * @returns {Promise<{ id: string, name: string, username: string }[]>}
 */
export async function peopleToInvite(space) {
  try {
    return await api(`/v1/spaces/${space.id}/people-to-invite`);
  } catch {
    return [];
  }
}

/** Say yes (you're in the group) or no to an invitation. */
export async function answerServerInvitation(spaceId, yes) {
  const path = `/v1/me/invitations/${spaceId}`;
  const done = await attempt(
    () => api(yes ? `${path}/accept` : path, { method: yes ? 'POST' : 'DELETE' }),
    'That didn’t go through: the 3den server didn’t answer.');
  if (done) await resync();
  return Boolean(done);
}
