export class ApiError extends Error {
  constructor(status, payload = {}) {
    super(payload.message || 'The portal could not complete the request.');
    this.status = status;
    this.fields = payload.fields || {};
  }

  get uncertain() {
    return this.status === 0 || this.status >= 500;
  }
}

export default async function apiClient(path, {
  method = 'GET', body, csrfToken, signal, onSessionLoss,
} = {}) {
  const headers = { Accept: 'application/json' };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (csrfToken) {
    headers['X-CSRF-Token'] = csrfToken;
  }

  let response;
  try {
    response = await globalThis.fetch(`/api/v1${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
      credentials: 'same-origin',
      cache: 'no-store',
      redirect: 'error',
    });
  } catch (error) {
    if (signal?.aborted) {
      throw error;
    }
    throw new ApiError(0, { message: 'Could not reach the portal. Check your connection.' });
  }

  if (response.status === 401 && !signal?.aborted) {
    onSessionLoss?.();
  }
  if (response.status === 204) {
    return null;
  }
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(response.status, payload || {});
  }
  if (payload === null) {
    throw new ApiError(0, { message: 'The portal returned an unreadable response.' });
  }
  return payload;
}
