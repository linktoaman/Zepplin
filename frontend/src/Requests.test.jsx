/** @jest-environment jsdom */

import { act, StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import App from './App.jsx';

const leaveType = { id: 'annual', label: 'Annual leave' };
const pending = {
  id: 'LR-first', leave_type: leaveType, start_date: '2026-12-14', end_date: '2026-12-14',
  status: 'Pending', note: '<strong>Personal</strong>', source: 'native',
};
const session = {
  account: { id: 'employee', display_name: 'Employee Example', role: 'employee' },
  csrf_token: 'session-csrf',
};
const originalFetch = globalThis.fetch;
const dialog = window.HTMLDialogElement.prototype;
const { showModal, close } = dialog;
let root;
let host;

function respond(status, body) {
  return { status, ok: status < 400, json: async () => body };
}

function mockLeaveApi(handler) {
  globalThis.fetch = jest.fn(async (url, options) => {
    if (url === '/api/v1/auth/session') {
      return respond(200, session);
    }
    if (url === '/api/v1/leave-types') {
      return respond(200, [leaveType]);
    }
    return handler(url, options);
  });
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
  globalThis.fetch = originalFetch;
  dialog.showModal = showModal;
  dialog.close = close;
  delete globalThis.IS_REACT_ACT_ENVIRONMENT;
});

async function mount(path) {
  window.history.replaceState(null, '', path);
  await act(async () => root.render(<StrictMode><App path={path} /></StrictMode>));
}

function button(label) {
  return Array.from(host.querySelectorAll('button')).find((item) => item.textContent === label);
}

async function click(element) {
  await act(async () => element.click());
}

async function fill(values) {
  await act(async () => {
    for (const [field, value] of Object.entries(values)) {
      const input = host.querySelector(`#leave-${field}`);
      const { set } = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input), 'value');
      set.call(input, value);
      const type = input.tagName === 'SELECT' ? 'change' : 'input';
      input.dispatchEvent(new window.Event(type, { bubbles: true }));
    }
  });
}

/** Run f59e971cbde147ffb3998230d92b757a, TASK-003, AC-005: submit, open, cancel, withdraw, and reapply as a distinct record. */
test('refreshes history after successful writes and reapplies without editing the old record', async () => {
  const records = [];
  const create = jest.fn((options) => {
    const { note } = JSON.parse(options.body);
    const id = records.length ? 'LR-second' : pending.id;
    const request = { ...pending, id, note };
    records.unshift(request);
    return respond(201, request);
  });
  const withdraw = jest.fn(() => {
    records[0] = { ...records[0], status: 'Withdrawn' };
    return respond(200, records[0]);
  });
  mockLeaveApi((url, options) => {
    if (url.endsWith('/withdraw')) {
      return withdraw(options);
    }
    if (options.method === 'POST') {
      return create(options);
    }
    return respond(200, url.endsWith('/requests') ? records : records[0]);
  });

  await mount('/requests');
  expect(host.textContent).toContain('No requests yet');
  await click(host.querySelector('header a[href="/requests/new"]'));
  const dates = { leave_type_id: leaveType.id, start_date: pending.start_date, end_date: pending.end_date };
  await fill({ ...dates, note: pending.note });
  await click(button('Submit request'));
  expect(create).toHaveBeenCalledWith(expect.objectContaining({
    headers: expect.objectContaining({ 'X-CSRF-Token': session.csrf_token }),
    body: JSON.stringify({ ...dates, note: pending.note }),
  }));
  expect(window.location.pathname).toBe('/requests');
  expect(host.textContent).toContain('Request submitted. It is now pending review.');
  expect(host.querySelector('tbody').textContent).toContain('Dec 14, 2026');
  await click(host.querySelector('tbody a'));
  expect(window.location.pathname).toBe(`/requests/${pending.id}`);
  expect(host.querySelector('.request-note dd').textContent).toBe(pending.note);
  expect(host.querySelector('.request-note strong')).toBeNull();

  await click(button('Withdraw request'));
  expect(host.querySelector('dialog').textContent).toContain('stay in your history');
  await click(button('Cancel'));
  await click(button('Withdraw request'));
  await act(async () => {
    host.querySelector('dialog').dispatchEvent(new window.Event('cancel', { cancelable: true }));
  });
  expect(withdraw).not.toHaveBeenCalled();
  expect(host.querySelector('dialog')).toBeNull();
  await click(button('Withdraw request'));
  await click(button('Confirm'));
  expect(withdraw).toHaveBeenCalledTimes(1);
  expect(window.location.pathname).toBe(`/requests/${pending.id}`);
  expect(host.textContent).toContain('Request withdrawn.');
  expect(button('Withdraw request')).toBeUndefined();

  await click(host.querySelector('main a[href="/requests/new"]'));
  expect(host.querySelector('#leave-start_date').value).toBe('');
  await fill(dates);
  await click(button('Submit request'));
  expect(create).toHaveBeenCalledTimes(2);
  expect(host.querySelector('tbody').textContent).toContain('Pending');
  expect(host.querySelector('tbody').textContent).toContain('Withdrawn');
  expect(Array.from(host.querySelectorAll('tbody a'), (link) => link.getAttribute('href')))
    .toEqual(['/requests/LR-second', `/requests/${pending.id}`]);
});

/** Run f59e971cbde147ffb3998230d92b757a, TASK-003, AC-006: field errors preserve input and unconfirmed submissions cannot be replayed. */
test('focuses linked errors and blocks another submission after an ambiguous write', async () => {
  const post = jest.fn()
    .mockResolvedValueOnce(respond(422, { fields: { leave_type_id: 'Select an active leave type.' } }))
    .mockRejectedValueOnce(new Error('Connection interrupted'));
  mockLeaveApi((url, options) => (options.method === 'POST' ? post() : respond(200, [])));

  await mount('/requests/new');
  await fill({ note: 'Keep this note' });
  await click(button('Submit request'));
  const select = host.querySelector('#leave-leave_type_id');
  expect(document.activeElement).toBe(select);
  expect(select.getAttribute('aria-describedby')).toBe('leave-leave_type_id-error');
  expect(host.querySelector('[role="alert"]').textContent).toContain('Enter a start date.');
  expect(host.querySelector('#leave-note').value).toBe('Keep this note');
  expect(post).not.toHaveBeenCalled();

  await fill({ leave_type_id: leaveType.id, start_date: pending.start_date, end_date: pending.end_date });
  await click(button('Submit request'));
  expect(document.activeElement).toBe(select);
  expect(host.querySelector('[role="alert"]').textContent).toContain('Select an active leave type.');
  expect(host.querySelector('#leave-note').value).toBe('Keep this note');

  await click(button('Submit request'));
  expect(host.querySelector('[role="alert"]').textContent).toContain('Refresh My requests');
  expect(button('Submit request').disabled).toBe(true);
  expect(window.location.pathname).toBe('/requests/new');
  expect(host.textContent).not.toContain('Request submitted.');
  await click(host.querySelector('[role="alert"] a'));
  expect(host.textContent).toContain('No requests yet');
  expect(post).toHaveBeenCalledTimes(2);
});

/** Run f59e971cbde147ffb3998230d92b757a, TASK-003, AC-006: a stale withdrawal refreshes authoritative state and hides the obsolete action. */
test('reconciles a stale withdrawal without reporting success', async () => {
  const withdraw = jest.fn(() => respond(409, { message: 'The request is no longer pending.' }));
  mockLeaveApi((url, options) => {
    if (options.method === 'POST') {
      return withdraw();
    }
    return respond(200, { ...pending, status: withdraw.mock.calls.length ? 'Approved' : 'Pending' });
  });

  await mount(`/requests/${pending.id}`);
  await click(button('Withdraw request'));
  await click(button('Confirm'));
  expect(host.textContent).toContain('Current status: Approved.');
  expect(host.textContent).not.toContain('Request withdrawn.');
  expect(button('Withdraw request')).toBeUndefined();
  expect(withdraw).toHaveBeenCalledTimes(1);
});

/** Run f59e971cbde147ffb3998230d92b757a, TASK-003, AC-006: an ambiguous withdrawal locks writes and reports only the refreshed status. */
test('recovers an ambiguous withdrawal by reading the request without repeating the write', async () => {
  let finishWrite;
  const withdraw = jest.fn(() => new Promise((resolve) => { finishWrite = resolve; }));
  mockLeaveApi((url, options) => {
    if (options.method === 'POST') {
      return withdraw();
    }
    return respond(200, { ...pending, status: withdraw.mock.calls.length ? 'Withdrawn' : 'Pending' });
  });

  await mount(`/requests/${pending.id}`);
  await click(button('Withdraw request'));
  await click(button('Confirm'));
  expect(button('Working…').disabled).toBe(true);
  expect(button('Cancel').disabled).toBe(true);
  await act(async () => finishWrite(respond(503, {})));
  expect(host.textContent).toContain('Current status: Withdrawn.');
  expect(host.textContent).not.toContain('Request withdrawn.');
  expect(button('Withdraw request')).toBeUndefined();
  expect(withdraw).toHaveBeenCalledTimes(1);
});

/** Run f59e971cbde147ffb3998230d92b757a, TASK-003, AC-006: read failures permit retry, while a missing request leads back to history. */
test('distinguishes a retryable detail error from an unavailable request', async () => {
  let readStatus = 503;
  mockLeaveApi((url) => {
    if (url.endsWith('/requests')) {
      return respond(200, []);
    }
    return respond(readStatus, {});
  });
  await mount('/requests/LR-missing');
  expect(host.querySelector('[role="alert"]').textContent).toContain('Could not load the request.');
  readStatus = 404;
  await click(button('Try again'));
  expect(host.querySelector('[role="alert"]').textContent).toContain('Request unavailable.');
  expect(button('Try again')).toBeUndefined();
  await click(host.querySelector('[role="alert"] a'));
  expect(host.textContent).toContain('No requests yet');
});
