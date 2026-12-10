// @ts-check
/**
 * mini-picture.js — the small picture next to things from many groups at
 * once (Cycle 18): Home, the Messages list, the bell.
 *
 *   A group:              ┌────┐   its cover's small square, its cover design,
 *                        │ 🏀 │   or its initials on a colored square
 *                        └────┘
 *   An event with a      ┌────┐
 *   cover photo:         │ 📷 │   the event's small square, with the group's
 *                        └──◉─┘   small picture on its corner as a circle
 *
 * Your own things ("My calendar", "My list") show your photo, or your
 * initials if you have none. The
 * pictures are decorative: the group's name is always in the row's text.
 *
 *   groupMini(space, { size })        → an element
 *   eventMini(event, space, { size }) → an element (the group's, if the event has no cover)
 *   cornerMini(space, child)          → `child` (a face) with the group's circle on its corner
 *   smallSquare(src, { x, y, zoom })  → a 128 × 128 JPEG File cut from a photo, for uploading
 */

import { h } from './dom.js';
import { groupInitials } from '../utils/initials.js';
import { COVER_PRESETS, ACCENTS } from '../groups/appearance.js';
import { openUrl } from '../api/files-api.js';
import { getCurrentUser } from '../state/store.js';

/** The side of the uploaded small square, in pixels. */
export const SMALL_SIZE = 128;

/** A color for a group's initials: the same every time for the same group. */
function colorFor(id = '') {
  const sum = [...String(id)].reduce((total, c) => total + c.charCodeAt(0), 0);
  return ACCENTS[sum % (ACCENTS.length - 1)]; // not the last one (near black)
}

/** Where a group's small picture comes from: a photo, a design, or initials. */
export function groupPicture(space) {
  const cover = space?.appearance?.cover ?? {};
  if (cover.kind === 'image' && cover.image) {
    return { kind: 'photo', src: cover.smallFileId ? openUrl(cover.smallFileId) : cover.image, focus: cover.focus ?? cover.y ?? 50 };
  }
  if (cover.kind === 'preset') {
    const preset = COVER_PRESETS.find((p) => p.id === cover.preset) ?? COVER_PRESETS[0];
    return { kind: 'design', css: preset.css };
  }
  return { kind: 'initials', text: groupInitials(space?.name || '?'), color: colorFor(space?.id) };
}

/** Where an event's small picture comes from, or null (no cover photo). */
export function eventPicture(event) {
  const cover = event?.cover;
  if (cover?.kind !== 'image' || !cover.image) return null;
  return { kind: 'photo', src: cover.smallFileId ? openUrl(cover.smallFileId) : cover.image, x: cover.x ?? 50, y: cover.y ?? 50 };
}

function draw(picture, size, extraClass = '') {
  const style = { width: `${size}px`, height: `${size}px` };
  const base = `mini-picture ${extraClass}`;
  if (picture.kind === 'photo') {
    const position = `${picture.x ?? 50}% ${picture.focus ?? picture.y ?? 50}%`;
    return h('span', { class: `${base} mini-picture--photo`, style: { ...style, backgroundImage: `url("${picture.src}")`, backgroundPosition: position }, 'aria-hidden': 'true' });
  }
  if (picture.kind === 'design') {
    return h('span', { class: `${base} mini-picture--design`, style: { ...style, background: picture.css, backgroundSize: 'cover' }, 'aria-hidden': 'true' });
  }
  return h('span', {
    class: `${base} mini-picture--initials`,
    style: { ...style, background: picture.color, fontSize: `${Math.max(9, Math.round(size * 0.38))}px` },
    'aria-hidden': 'true',
  }, picture.text);
}

/** Your own space's picture: your photo (Cycle 19), else your initials. */
function personalPicture() {
  const me = getCurrentUser();
  if (me?.photo) return { kind: 'photo', src: me.photo };
  return { kind: 'initials', text: me?.initials ?? 'Me', color: me?.color ?? ACCENTS[0] };
}

/** A group's small picture (or yours, for your own space). */
export function groupMini(space, { size = 32 } = {}) {
  return draw(space?.kind === 'personal' ? personalPicture() : groupPicture(space), size);
}

/** The group's picture as a circle on the corner of `child`, which is `size` tall. */
function withCorner(child, space, size) {
  const corner = Math.max(12, Math.round(size * 0.45));
  const picture = space?.kind === 'personal' ? personalPicture() : groupPicture(space);
  return h('span', { class: 'mini-picture-pair', 'aria-hidden': 'true' }, child, draw(picture, corner, 'mini-picture--corner'));
}

/** An event's small picture: its own photo with the group's on the corner, or the group's. */
export function eventMini(event, space, { size = 32 } = {}) {
  const own = eventPicture(event);
  if (!own) return groupMini(space, { size });
  return withCorner(draw(own, size), space, size);
}

/** Someone's face (an avatar element `size` across) with their group's circle on its corner. */
export function cornerMini(space, face, size) {
  return withCorner(face, space, size);
}

// ─── Making the small square ─────────────────────────────────────────────────

/**
 * Cut a 128 × 128 square from a photo, from the part that shows in the
 * banner (`x`, `y`: 0–100, `zoom`: 1 or more). `src` must be on this site
 * or a data URL, so the browser lets us read it. Resolves to a JPEG File.
 * @param {string} src
 * @param {{ x?: number, y?: number, zoom?: number }} [framing]
 * @returns {Promise<File>}
 */
export function smallSquare(src, { x = 50, y = 50, zoom = 1 } = {}) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => {
      const width = image.naturalWidth;
      const height = image.naturalHeight;
      const side = Math.min(width, height) / Math.max(1, zoom);
      const left = (width - side) * (x / 100);
      const top = (height - side) * (y / 100);
      const canvas = document.createElement('canvas');
      canvas.width = SMALL_SIZE;
      canvas.height = SMALL_SIZE;
      const context = canvas.getContext('2d');
      if (!context) { reject(new Error('The small picture couldn’t be made.')); return; }
      context.drawImage(image, left, top, side, side, 0, 0, SMALL_SIZE, SMALL_SIZE);
      canvas.toBlob((blob) => {
        if (blob) resolve(new File([blob], 'small.jpg', { type: 'image/jpeg' }));
        else reject(new Error('The small picture couldn’t be made.'));
      }, 'image/jpeg', 0.85);
    };
    image.onerror = () => reject(new Error('The small picture couldn’t be made.'));
    image.src = src;
  });
}

/**
 * A data URL as a File, for uploading.
 * @param {string} dataUrl
 * @param {string} name
 */
export async function dataUrlFile(dataUrl, name = 'cover.jpg') {
  const blob = await (await fetch(dataUrl)).blob();
  return new File([blob], name, { type: blob.type || 'image/jpeg' });
}
