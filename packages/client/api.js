// Same-origin by default; clients never receive provider credentials.
export async function request(path, options = {}) {
  const { body, method = body === undefined ? 'GET' : 'POST' } = options;
  const response = await fetch(`${options.baseUrl || ''}${path}`, {
    method,
    headers: { ...(body === undefined ? {} : { 'content-type': 'application/json' }), ...options.headers },
    ...(body !== undefined && { body: JSON.stringify(body) }),
    signal: options.signal,
  });
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || `HTTP ${response.status}`);
    error.status = response.status; error.code = data.code;
    throw error;
  }
  return data;
}
export const health = () => request('/api/health');
export const spaces = () => request('/api/spaces');
export const bookings = () => request('/api/bookings');
export const metrics = () => request('/api/metrics');
export const observe = () => request('/api/observe', { method: 'POST', body: {} });
export const loadtest = (options = {}) => request('/api/loadtest', { method: 'POST', body: options });
export const replay = (options = {}) => request('/api/replay', { method: 'POST', body: options });
export const chat = (message, options = {}) => request('/api/chat', { method: 'POST', body: typeof message === 'object' ? message : { message, client: 'web', ...options } });
export const confirm = (actionId, sessionId) => request('/api/confirm', { method: 'POST', body: typeof actionId === 'object' ? actionId : { actionId, sessionId } });
export const api = { request, health, spaces, bookings, metrics, observe, loadtest, replay, chat, confirm };
