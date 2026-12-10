// @ts-check
/**
 * covers-api.js — uploading a cover photo with its small square (Cycle 18).
 *
 * A group's or an event's cover photo goes up with a 128 × 128 square cut
 * from it (js/ui/mini-picture.js), for the small pictures on Home, Messages
 * and the bell. If only the square fails, the photo is still used: lists
 * then show the photo itself, shrunk.
 *
 *   sendCoverPhoto(path, src, framing) → { photo, small }  (the server's files; small may be null)
 *
 * `path` is the uploads address: a group's (/v1/spaces/{id}/cover/uploads)
 * or an event's (/v1/spaces/{id}/event-covers/uploads).
 */

import { sendFile } from './files-api.js';
import { dataUrlFile, smallSquare } from '../ui/mini-picture.js';

/**
 * @param {string} path
 * @param {string} src  the photo, as a data URL (already shrunk for a cover)
 * @param {{ x?: number, y?: number, zoom?: number }} [framing]  which part shows
 */
export async function sendCoverPhoto(path, src, framing = {}) {
  const photo = await sendFile(path, await dataUrlFile(src, 'cover.jpg'));
  let small = null;
  try {
    small = await sendFile(path, await smallSquare(src, framing));
  } catch (error) {
    console.warn('The small cover picture wasn’t uploaded.', error);
  }
  return { photo, small };
}
