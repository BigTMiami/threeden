// @ts-check
/**
 * invite-code.js — the invite code in pasted text: a web link
 * (…#join-<code>), an app link (threeden://join/<code>), a message with
 * either in it, or the code alone. The iPhone app's Join box reads the same
 * things (InviteLink.code in ios/ThreeDen/API/GroupsAPI.swift).
 *
 *   inviteCodeFrom('Join PBallers! on 3den: https://…#join-2qymqezu5s5y')  → '2qymqezu5s5y'
 *   inviteCodeFrom('Come to the party!')                                  → null
 */

const MARKERS = ['#join-', 'threeden://join/'];

/** The invite code in pasted text, or null if there isn't one. */
export function inviteCodeFrom(text) {
  const lower = String(text ?? '').trim().toLowerCase();
  let candidate = lower;
  for (const marker of MARKERS) {
    const at = lower.indexOf(marker);
    if (at >= 0) {
      // The letters and digits after it; whatever follows isn't the code.
      candidate = lower.slice(at + marker.length).match(/^[a-z0-9]*/)?.[0] ?? '';
      break;
    }
  }
  return /^[a-z0-9]{8,20}$/.test(candidate) ? candidate : null;
}
