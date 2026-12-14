/** @jest-environment jsdom */

import { act, StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import App from '../../App.jsx';

const queueRoute = '/admin/requests';
const queueApi = `/api/v1${queueRoute}`;
const session = { account: { role: 'admin', display_name: 'Morgan Example' }, csrf_token: 'csrf' };
const pending = {
  id: 'LR-pending',
  employee: { id: 'employee', display_name: 'Taylor Example' },
  leave_type: { id: 'annual', label: 'Annual leave' },
  start_date: '2028-02-29',
  end_date: '2028-03-01',
  status: 'Pending',
  source: 'legacy',
  note: '<em>Keep this as text</em>',
  has_overlap: true,
  overlaps: [{
    id: 'LR-overlap', leave_type: { id: 'personal', label: 'Personal leave' },
    start_date: '2028-03-01', end_date: '2028-03-01', status: 'Approved',
  }],
};
const detailRoute = `${queueRoute}/${pending.id}`;
const detailApi = `${queueApi}/${pending.id}`;
const decisionApi = `${detailApi}/decision`;

const originalFetch = globalThis.fetch;
const originalActEnvironment = globalThis.IS_REACT_ACT_ENVIRONMENT;
const dialog = window.HTMLDialogElement.prototype;
const { showModal, close } = dialog;
let host;
let root;

function respond(status, body) {
  return { status, ok: status < 400, json: async () => body };
}

function mockRequests({ queue, detail, decide = jest.fn() }) {
  globalThis.fetch = jest.fn(async (path, options) => {
    if (path === '/api/v1/auth/session') return respond(200, session);
    if (path === queueApi) return queue();
    if (path === detailApi) return detail();
    if (path === decisionApi) return decide(options);
    return respond(404, {});
  });
  return decide;
}

async function render(path) {
  window.history.replaceState(null, '', path);
  await act(async () => root.render(<StrictMode><App path={path} /></StrictMode>));
}

function button(label) {
  return Array.from(host.querySelectorAll('button')).find((item) => item.textContent === label);
}

async function click(element) {
  await act(async () => element.click());
}

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  dialog.showModal = function openDialog() { this.setAttribute('open', ''); };
  dialog.close = function closeDialog() { this.removeAttribute('open'); };
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  dialog.showModal = showModal;
  dialog.close = close;
  globalThis.fetch = originalFetch;
  globalThis.IS_REACT_ACT_ENVIRONMENT = originalActEnvironment;
});

/** Run f9b26515facd4af7b145ae0ab64c6935, TASK-002, AC-003: review an overlap and cancel both ways. */
test('opens review from the queue and treats overlapping leave and confirmation as advisory', async () => {
  const decide = mockRequests({
    queue: () => respond(200, [pending]), detail: () => respond(200, pending),
  });
  await render(queueRoute);
  expect(host.querySelector('thead').textContent).toBe('EmployeeLeave datesStatusAction');
  expect(host.querySelector('tbody').textContent).toContain('Taylor Example');
  expect(host.querySelector('.admin-queue-count').textContent).toBe('1 request');
  await click(host.querySelector('tbody a'));
  expect(window.location.pathname).toBe(detailRoute);
  expect(host.querySelector('h1').textContent).toBe('Review request');
  expect(host.textContent).toContain('Carried forward from the previous tracker');
  expect(host.querySelector('.request-note dd').textContent).toBe(pending.note);
  expect(host.querySelector('.request-note em')).toBeNull();
  const overlap = host.querySelector('.admin-overlap');
  expect(overlap.textContent).toContain('Overlapping leave advisory');
  expect(overlap.querySelector('li').textContent).toContain('Personal leaveMar 1, 2028Approved');
  expect(overlap.textContent).toContain('You can still record a decision');

  await click(button('Approve request'));
  const confirmation = host.querySelector('dialog[open]');
  expect(confirmation.textContent).toContain('Taylor Example · Annual leave · Feb 29, 2028');
  expect(confirmation.textContent).toContain('The employee will see the status as Approved');
  await click(button('Cancel'));
  await click(button('Decline request'));
  expect(host.querySelector('dialog[open]').textContent).toContain('status as Declined');
  await act(async () => {
    host.querySelector('dialog').dispatchEvent(new window.Event('cancel', { cancelable: true }));
  });
  expect(host.querySelector('dialog')).toBeNull();
  expect(host.querySelector('.request-reference .request-status').textContent).toBe('Pending');
  expect(decide).not.toHaveBeenCalled();
});

/** Run f9b26515facd4af7b145ae0ab64c6935, TASK-002, AC-003: load, retry, and show an empty queue. */
test('distinguishes a loading queue, a read failure, and an empty queue', async () => {
  let finishRead;
  const queue = jest.fn(() => new Promise((resolve) => { finishRead = resolve; }));
  mockRequests({ queue });
  await render(queueRoute);
  expect(host.textContent).toContain('Loading pending requests');
  expect(host.textContent).not.toContain('No pending requests');

  await act(async () => finishRead(respond(503, {})));
  expect(host.querySelector('[role="alert"]').textContent).toContain('Could not load');
  expect(host.textContent).not.toContain('No pending requests');

  queue.mockImplementation(() => respond(200, []));
  await click(button('Retry'));
  expect(host.textContent).toContain('No pending requests');
  expect(host.querySelector('.admin-queue-count').textContent).toBe('0 requests');
});

/** Run f9b26515facd4af7b145ae0ab64c6935, TASK-002, AC-003: distinguish Retry from unavailable. */
test('retries a failed detail read and distinguishes an unavailable ID', async () => {
  let detailStatus = 503;
  mockRequests({ detail: () => respond(detailStatus, {}) });
  await render(detailRoute);
  expect(host.querySelector('[role="alert"]').textContent).toContain('Could not load the request');
  detailStatus = 404;
  await click(button('Retry'));
  expect(host.querySelector('[role="alert"]').textContent).toBe('Request unavailable.');
  expect(button('Retry')).toBeUndefined();
  expect(button('Approve request')).toBeUndefined();
});

/** Run f9b26515facd4af7b145ae0ab64c6935, TASK-002, AC-004: confirm once and refresh the queue. */
/** FEAT-002, TASK-003, AC-005: post each decision status despite an overlap advisory. */
test.each([
  ['Approve request', 'Approved'],
  ['Decline request', 'Declined'],
])('shows %s as %s and reloads the queue on return', async (label, status) => {
  let current = pending;
  let finishDecision;
  const decide = jest.fn(() => new Promise((resolve) => {
    finishDecision = () => {
      current = { ...pending, status };
      resolve(respond(200, current));
    };
  }));
  mockRequests({
    decide, detail: () => respond(200, current),
    queue: () => respond(200, current.status === 'Pending' ? [current] : []),
  });
  await render(queueRoute);
  await click(host.querySelector('tbody a'));
  expect(host.querySelector('.admin-overlap')).not.toBeNull();
  await click(button(label));
  await click(button('Confirm'));
  expect(button('Working…').disabled).toBe(true);
  expect(button('Cancel').disabled).toBe(true);
  const confirmation = host.querySelector('dialog[open]');
  await act(async () => {
    confirmation.dispatchEvent(new window.Event('cancel', { cancelable: true }));
  });
  expect(host.querySelector('dialog[open]')).toBe(confirmation);
  expect(decide).toHaveBeenCalledTimes(1);
  expect(decide).toHaveBeenCalledWith(expect.objectContaining({
    method: 'POST', body: JSON.stringify({ status }),
    headers: expect.objectContaining({ 'X-CSRF-Token': 'csrf' }),
  }));
  await act(async () => finishDecision());
  expect(window.location.pathname).toBe(detailRoute);
  expect(host.querySelector('[role="status"]').textContent)
    .toContain(`Request ${status.toLowerCase()}.`);
  expect(host.querySelector('[role="status"]').textContent).toContain('visible to the employee');
  expect(host.querySelector('.request-reference .request-status').textContent).toBe(status);
  expect(button('Approve request')).toBeUndefined();
  expect(button('Decline request')).toBeUndefined();
  expect(host.querySelector('.admin-overlap')).toBeNull();
  await click(host.querySelector('.request-back'));
  expect(window.location.pathname).toBe(queueRoute);
  expect(host.textContent).toContain('No pending requests');
  expect(host.querySelector('tbody')).toBeNull();
});

/** Run f9b26515facd4af7b145ae0ab64c6935, TASK-002, AC-004: reconcile without replay or success. */
test.each([409, 503])('reloads authoritative detail and queue after a %s write response', async (status) => {
  let current = { ...pending, has_overlap: false, overlaps: [], note: null };
  const queue = jest.fn(() => respond(200, []));
  const decide = jest.fn(() => {
    current = { ...current, status: 'Withdrawn' };
    return respond(status, {});
  });
  mockRequests({ queue, detail: () => respond(200, current), decide });
  await render(detailRoute);
  expect(host.querySelector('.admin-overlap')).toBeNull();
  expect(host.textContent).toContain('No note provided.');
  await click(button('Decline request'));
  await click(button('Confirm'));
  expect(host.querySelector('[role="status"]').textContent).toContain('latest request status is Withdrawn');
  expect(host.querySelector('.request-reference .request-status').textContent).toBe('Withdrawn');
  expect(host.textContent).not.toContain('Request declined.');
  expect(button('Approve request')).toBeUndefined();
  expect(queue).toHaveBeenCalledTimes(1);
  await click(host.querySelector('.request-back'));
  expect(host.textContent).toContain('No pending requests');
  expect(queue).toHaveBeenCalledTimes(1);
  expect(decide).toHaveBeenCalledTimes(1);
});

/** Run f9b26515facd4af7b145ae0ab64c6935, TASK-002, AC-004: retain a retryable queue read error. */
test('shows a failed reconciliation read on return and retries it without replaying the decision', async () => {
  let current = pending;
  const queue = jest.fn(() => respond(503, {}));
  const decide = jest.fn(() => {
    current = { ...pending, status: 'Withdrawn' };
    return respond(409, {});
  });
  mockRequests({ queue, detail: () => respond(200, current), decide });
  await render(detailRoute);
  await click(button('Approve request'));
  await click(button('Confirm'));
  await click(host.querySelector('.request-back'));
  expect(host.querySelector('[role="alert"]').textContent).toContain('Could not load the pending queue');
  expect(queue).toHaveBeenCalledTimes(1);

  queue.mockImplementation(() => respond(200, []));
  await click(button('Retry'));
  expect(host.textContent).toContain('No pending requests');
  expect(queue).toHaveBeenCalledTimes(2);
  expect(decide).toHaveBeenCalledTimes(1);
});
