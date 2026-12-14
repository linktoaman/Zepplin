/** @jest-environment jsdom */

import { act, StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import ApplyForLeave from './ApplyForLeave.jsx';
import MyRequests from './MyRequests.jsx';
import RequestDetail from './RequestDetail.jsx';

const type = { id: 'annual', label: 'Annual leave' };
const pending = {
  id: 'LR-original',
  leave_type: type,
  start_date: '2028-02-29',
  end_date: '2028-03-01',
  note: 'Original note',
  status: 'Pending',
  source: 'native',
};
const requestsPath = '/api/v1/requests';
const detailPath = `${requestsPath}/${pending.id}`;
const csrfToken = 'employee-csrf';
const originalFetch = globalThis.fetch;
const originalActEnvironment = globalThis.IS_REACT_ACT_ENVIRONMENT;
const dialog = window.HTMLDialogElement.prototype;
const { showModal, close } = dialog;

let host;
let root;

function response(status, body) {
  return { status, ok: status < 400, json: async () => body };
}

function deferred() {
  let resolve;
  const promise = new Promise((finish) => { resolve = finish; });
  return { promise, resolve };
}

async function render(page) {
  await act(async () => root.render(<StrictMode>{page}</StrictMode>));
}

function button(label) {
  return Array.from(host.querySelectorAll('button')).find((item) => item.textContent === label);
}

async function click(label) {
  await act(async () => button(label).click());
}

async function fill(values) {
  await act(async () => {
    for (const [name, value] of Object.entries(values)) {
      const field = host.querySelector(`#leave-${name}`);
      const { set } = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field), 'value');
      set.call(field, value);
      const event = field.tagName === 'SELECT' ? 'change' : 'input';
      field.dispatchEvent(new window.Event(event, { bubbles: true }));
    }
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
  dialog.showModal = showModal;
  dialog.close = close;
  globalThis.fetch = originalFetch;
  globalThis.IS_REACT_ACT_ENVIRONMENT = originalActEnvironment;
});

/** f59e971cbde147ffb3998230d92b757a, TASK-004, AC-007: distinguish history states. */
test('distinguishes loading, error, and a successfully loaded empty history', async () => {
  const first = deferred();
  const retry = deferred();
  const fetch = jest.fn(() => first.promise);
  globalThis.fetch = fetch;
  await render(<MyRequests />);
  expect(fetch).toHaveBeenCalledWith(requestsPath, expect.objectContaining({ method: 'GET' }));
  expect(host.textContent).toContain('Loading requests…');
  expect(host.textContent).not.toContain('No requests yet');

  await act(async () => first.resolve(response(503, { code: 'unavailable' })));
  expect(host.querySelector('[role="alert"]').textContent).toContain('Could not load');
  expect(host.textContent).not.toMatch(/Loading requests|No requests yet/);

  fetch.mockImplementation(() => retry.promise);
  await click('Try again');
  expect(host.textContent).toContain('Loading requests…');
  await act(async () => retry.resolve(response(200, [])));
  expect(host.textContent).toContain('No requests yet');
  expect(host.textContent).not.toMatch(/Loading requests|Could not load/);
});

/** f59e971cbde147ffb3998230d92b757a, TASK-004, AC-007: map statuses and calendar dates. */
test('renders committed statuses and preserves date-only calendar values', async () => {
  const statuses = ['Pending', 'Approved', 'Declined', 'Withdrawn'];
  const records = statuses.map((status) => ({
    id: `LR-${status}`, leave_type: type, status,
    start_date: pending.start_date,
    end_date: status === 'Pending' ? pending.end_date : pending.start_date,
  }));
  globalThis.fetch = jest.fn(async () => response(200, records));
  await render(<MyRequests />);
  const rows = Array.from(host.querySelectorAll('tbody tr'), (row) => ({
    cells: Array.from(row.cells, (cell) => cell.textContent),
    href: row.querySelector('a').getAttribute('href'),
  }));
  expect(rows).toEqual(statuses.map((status) => ({
    cells: [
      'Annual leave',
      status === 'Pending' ? 'Feb 29, 2028 – Mar 1, 2028' : 'Feb 29, 2028',
      status,
      'View',
    ],
    href: `/requests/LR-${status}`,
  })));
});

/** f59e971cbde147ffb3998230d92b757a, TASK-004, AC-007: focus, correct, and submit. */
test('maps snake_case form errors and resubmits only the corrected values', async () => {
  const post = jest.fn()
    .mockResolvedValueOnce(response(422, {
      code: 'validation_error', message: 'Invalid input.',
      fields: { end_date: 'Enter a valid end date (YYYY-MM-DD).' },
    }))
    .mockResolvedValueOnce(response(201, { ...pending, id: 'LR-corrected', end_date: '2028-03-02' }));
  globalThis.fetch = jest.fn((url, options) => {
    if (url === '/api/v1/leave-types' && options.method === 'GET') {
      return Promise.resolve(response(200, [type]));
    }
    expect(url).toBe(requestsPath);
    expect(options.method).toBe('POST');
    return post(options);
  });
  const onSubmitted = jest.fn();
  await render(<ApplyForLeave csrfToken={csrfToken} onSubmitted={onSubmitted} />);
  await fill({ leave_type_id: type.id, start_date: pending.start_date, end_date: pending.end_date });
  await click('Submit request');

  const endDate = host.querySelector('#leave-end_date');
  const error = host.querySelector('#leave-end_date-error');
  expect(document.activeElement).toBe(endDate);
  expect(endDate.getAttribute('aria-describedby').split(' ')).toContain(error.id);
  expect(error.textContent).toBe('Enter a valid end date (YYYY-MM-DD).');
  expect(onSubmitted).not.toHaveBeenCalled();

  await fill({ end_date: '2028-03-02' });
  await click('Submit request');
  expect(post).toHaveBeenCalledTimes(2);
  const payloads = post.mock.calls.map(([options]) => JSON.parse(options.body));
  const original = {
    leave_type_id: type.id, start_date: '2028-02-29', end_date: '2028-03-01', note: null,
  };
  expect(payloads).toEqual([original, { ...original, end_date: '2028-03-02' }]);
  expect(post.mock.calls[1][0].headers['X-CSRF-Token']).toBe(csrfToken);
  expect(onSubmitted).toHaveBeenCalledTimes(1);
});

/** f59e971cbde147ffb3998230d92b757a, TASK-004, AC-007: cancel or confirm one write. */
test('cancels without a write and waits for a committed withdrawal before showing success', async () => {
  const write = deferred();
  const post = jest.fn(() => write.promise);
  globalThis.fetch = jest.fn(async (url, options) => (
    options.method === 'POST' ? post(url, options) : response(200, pending)
  ));
  await render(<RequestDetail id={pending.id} csrfToken={csrfToken} />);

  await click('Withdraw request');
  expect(host.querySelector('dialog').open).toBe(true);
  await click('Cancel');
  expect(host.querySelector('dialog')).toBeNull();
  expect(post).not.toHaveBeenCalled();

  await click('Withdraw request');
  await click('Confirm');
  expect(post).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledWith(`${detailPath}/withdraw`, expect.objectContaining({
    headers: expect.objectContaining({ 'X-CSRF-Token': csrfToken }),
  }));
  expect(host.querySelector('header').textContent).toContain('Pending');
  expect(host.textContent).not.toContain('Request withdrawn.');

  await act(async () => write.resolve(response(200, { ...pending, status: 'Withdrawn' })));
  expect(host.querySelector('header').textContent).toContain('Withdrawn');
  expect(host.textContent).toContain('Request withdrawn.');
  expect(button('Withdraw request')).toBeUndefined();
  expect(host.querySelector('a[href="/requests/new"]').textContent).toContain('Apply for leave');
  expect(host.textContent).toContain(pending.note);
});

/** f59e971cbde147ffb3998230d92b757a, TASK-004, AC-007: reconcile committed decisions. */
test.each(['Approved', 'Declined'])('refreshes a withdrawal conflict to %s', async (status) => {
  const read = jest.fn(async () => response(200, pending));
  const post = jest.fn(async () => {
    read.mockResolvedValue(response(200, { ...pending, status }));
    return response(409, { code: 'conflict', message: 'Request is no longer Pending.' });
  });
  globalThis.fetch = jest.fn((url, options) => (
    options.method === 'POST' ? post(url) : read(url)
  ));
  await render(<RequestDetail id={pending.id} csrfToken={csrfToken} />);
  const initialReads = read.mock.calls.length;
  await click('Withdraw request');
  await click('Confirm');

  expect(post).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledWith(`${detailPath}/withdraw`);
  expect(read).toHaveBeenCalledTimes(initialReads + 1);
  expect(read).toHaveBeenLastCalledWith(detailPath);
  expect(host.querySelector('header').textContent).toContain(status);
  expect(host.textContent).toContain(`Current status: ${status}.`);
  expect(host.textContent).not.toContain('Request withdrawn.');
  expect(button('Withdraw request')).toBeUndefined();
});
