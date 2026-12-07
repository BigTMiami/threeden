// What the website's "Join with a link" box accepts (js/utils/invite-code.js),
// the same as the iPhone app's Join box. Run with `make check-web`.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { inviteCodeFrom } from '../js/utils/invite-code.js';

test('a web link, an app link, or the code alone', () => {
  assert.equal(inviteCodeFrom('https://testing.threeden.com/index.html#join-2qymqezu5s5y'), '2qymqezu5s5y');
  assert.equal(inviteCodeFrom('  threeden://join/2QYMQEZU5S5Y \n'), '2qymqezu5s5y');
  assert.equal(inviteCodeFrom('2qymqezu5s5y'), '2qymqezu5s5y');
});

test('a whole invite message, as the app shares it', () => {
  assert.equal(inviteCodeFrom('Join PBallers! on 3den. With the 3den app: threeden://join/2qymqezu5s5y'), '2qymqezu5s5y');
  const message = 'Join PBallers! on 3den: https://testing.threeden.com/index.html#join-2qymqezu5s5y\n\nWith the 3den app: threeden://join/2qymqezu5s5y';
  assert.equal(inviteCodeFrom(message), '2qymqezu5s5y');
});

test('anything else is not a code', () => {
  assert.equal(inviteCodeFrom(''), null);
  assert.equal(inviteCodeFrom('Come to the party!'), null);
  assert.equal(inviteCodeFrom('https://example.com/#join-no'), null);
});
