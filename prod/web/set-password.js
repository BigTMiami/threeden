// The page behind the "pick a password" link that 3den emails, when an admin
// makes your account or resets your password (docs/dev_plan_admin.md). The
// link is set-password.html#<token>: the part after # never reaches a
// server's log. See server/app/auth/password_links.py.

const token = location.hash.slice(1);
const api = `/api/v1/auth/password-link/${encodeURIComponent(token)}`;

const status = /** @type {HTMLElement} */ (document.getElementById('status'));
const form = /** @type {HTMLFormElement} */ (document.getElementById('form'));
const password = /** @type {HTMLInputElement} */ (document.getElementById('password'));
const again = /** @type {HTMLInputElement} */ (document.getElementById('again'));
const error = /** @type {HTMLElement} */ (document.getElementById('error'));
const done = /** @type {HTMLElement} */ (document.getElementById('done'));
const button = /** @type {HTMLButtonElement} */ (form.querySelector('button'));

/** @param {Response} response */
async function detail(response) {
  try {
    const body = await response.json();
    return typeof body.detail === 'string' ? body.detail : 'Something went wrong. Try again.';
  } catch {
    return 'Something went wrong. Try again.';
  }
}

async function start() {
  if (!token) {
    status.textContent = 'This link is missing its code. Open the link from the email again.';
    return;
  }
  try {
    const response = await fetch(api);
    if (!response.ok) {
      status.textContent = await detail(response);
      return;
    }
    const link = await response.json();
    status.textContent = link.purpose === 'welcome'
      ? `Welcome, ${link.name}! Your username is @${link.username}. Pick a password to start.`
      : `Hi ${link.name}. Pick a new password for @${link.username}.`;
    status.classList.remove('muted');
    form.hidden = false;
    password.focus();
  } catch {
    status.textContent = 'The 3den server didn’t answer. Check your connection and reload.';
  }
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  error.hidden = true;
  if (password.value !== again.value) {
    error.textContent = 'The two passwords don’t match.';
    error.hidden = false;
    return;
  }
  button.disabled = true;
  try {
    const response = await fetch(api, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password: password.value }),
    });
    if (response.ok) {
      form.hidden = true;
      status.hidden = true;
      done.hidden = false;
    } else {
      error.textContent = await detail(response);
      error.hidden = false;
    }
  } catch {
    error.textContent = 'The 3den server didn’t answer. Try again.';
    error.hidden = false;
  } finally {
    button.disabled = false;
  }
});

start();
