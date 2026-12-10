// @ts-check
/**
 * profile-api.js — your profile on the server (Cycle 19).
 *
 *   photoUrl(photoId)          → the address that shows someone's photo
 *   sendProfilePhoto(dataUrl)  → uploads a photo (256 × 256), returns its id
 *   saveProfile(changes)       → PATCH /v1/me; returns your account as the server has it
 *
 * Only what's in `changes` changes: name, username, bio, color (null: none),
 * photo_id (null: no photo). The server answers "@name is taken." for a
 * username someone else has.
 */

import { api, ApiError } from './client.js';

/** Where the browser opens someone's profile photo. */
export const photoUrl = (photoId) => `/api/v1/photos/${photoId}/open`;

/**
 * Upload a profile photo: ask for a link, send it straight to storage, then
 * say it's there. It isn't yours until saveProfile({ photo_id }).
 * @param {string} dataUrl  a JPEG data URL (js/ui/avatar.js, readAvatarPhoto)
 * @returns {Promise<string>} the photo's id
 */
export async function sendProfilePhoto(dataUrl) {
  const blob = await (await fetch(dataUrl)).blob();
  const file = new File([blob], 'photo.jpg', { type: blob.type || 'image/jpeg' });
  const started = await api('/v1/me/photo/uploads', { method: 'POST', body: { size: file.size, type: file.type || 'image/jpeg' } });
  const form = new FormData();
  for (const [key, value] of Object.entries(started.fields)) form.append(key, value);
  form.append('file', file); // last: storage reads the fields first
  let sent;
  try {
    sent = await fetch(started.url, { method: 'POST', body: form });
  } catch {
    throw new ApiError(0, 'Your photo couldn’t be sent. Check your connection and try again.');
  }
  if (!sent.ok) throw new ApiError(sent.status, `Your photo wasn’t taken (${sent.status}). Try again.`);
  await api(`/v1/me/photo/${started.photo_id}/done`, { method: 'POST' });
  return started.photo_id;
}

/**
 * @param {{ name?: string, username?: string, bio?: string, color?: string | null, photo_id?: string | null }} changes
 */
export function saveProfile(changes) {
  return api('/v1/me', { method: 'PATCH', body: changes });
}
