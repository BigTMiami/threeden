// @ts-check
/**
 * join-link.js — "Join with a link" on the Groups page: paste an invite
 * link, a whole invite message, or just the code, and go to its join page.
 *
 *   Join with a link                                   ×
 *   Paste the invite link or code someone sent you.
 *   [ https://…/index.html#join-2qymqezu5s5y          ]
 *                                          [ Continue ]
 *
 * What it accepts: utils/invite-code.js.
 */

import { h } from '../ui/dom.js';
import { icon } from '../ui/icons.js';
import { openModal } from '../ui/modal.js';
import { goTo } from '../router.js';
import { inviteCodeFrom } from '../utils/invite-code.js';

/** The pop-up: paste, then Continue opens that link's join page. */
export function openJoinWithLink() {
  const input = h('input', {
    type: 'text', class: 'input', autocomplete: 'off', spellcheck: 'false',
    placeholder: 'Invite link or code', 'aria-label': 'Invite link or code',
  });
  const problem = h('p', { class: 'join-link__problem', role: 'alert' });
  const go = () => {
    const code = inviteCodeFrom(input.value);
    if (!code) {
      problem.textContent = 'That isn’t an invite link or code. A link ends in #join- and then letters and numbers.';
      input.focus();
      return;
    }
    modal.close();
    goTo(`#join-${code}`);
  };
  input.addEventListener('input', () => { problem.textContent = ''; });
  input.addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); go(); } });

  const title = 'Join with a link';
  const content = h('div', { class: 'join-link' },
    h('div', { class: 'publish-dialog__header' },
      h('h2', { class: 'publish-dialog__title' }, title),
      h('button', { type: 'button', class: 'icon-button', 'aria-label': 'Close', onClick: () => modal.close() }, icon('close', 18))),
    h('p', { class: 'settings-field__hint' }, 'Paste the invite link or code someone sent you.'),
    input,
    problem,
    h('div', { class: 'join-link__actions' },
      h('button', { type: 'button', class: 'button button--primary', onClick: go }, 'Continue')));
  const modal = openModal(content, { label: title, className: 'join-link-modal' });
  input.focus();
  return modal;
}
