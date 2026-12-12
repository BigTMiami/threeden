// Talking to the admin API (/api/admin/…, the server's app/admin/). Same
// address, the admin sign-in cookie, JSON both ways.

export class ApiError extends Error {
  /** @param {number} status @param {string} message */
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

/** Called on a 401: main.js shows the sign-in screen. */
let onSignedOut = () => {};
export function whenSignedOut(callback) {
  onSignedOut = callback;
}

/**
 * @param {string} path  after /api/admin, e.g. "/people"
 * @param {{ method?: string, body?: any, quiet401?: boolean }} [options]
 */
export async function api(path, { method = 'GET', body, quiet401 = false } = {}) {
  let response;
  try {
    response = await fetch(`/api/admin${path}`, {
      method,
      credentials: 'same-origin',
      headers: body === undefined ? { Accept: 'application/json' } : { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, 'The server didn’t answer. Check your connection and try again.');
  }
  if (response.status === 204) return null;
  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  if (!response.ok) {
    if (response.status === 401 && !quiet401) onSignedOut();
    throw new ApiError(response.status, messageOf(data) ?? `Something went wrong (${response.status}).`);
  }
  return data;
}

function messageOf(data) {
  const detail = data?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return detail.map((d) => d.msg).join(' ');
  return null;
}
