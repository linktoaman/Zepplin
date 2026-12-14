/** @jest-environment jsdom */

import { act, StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import App from './App.jsx';

const employee = {
  id: 'employee-id', employee_identifier: 'staff-01',
  display_name: 'Employee Example', role: 'employee', active: true,
};
const admin = { ...employee, id: 'admin-id', display_name: 'Admin Example', role: 'admin' };
const csrfToken = 'test-session-value';
const setupUrl = 'http://localhost/password-setup#token=test-link';

let root;
let host;
const originalFetch = globalThis.fetch;
const dialogPrototype = window.HTMLDialogElement.prototype;
const originalShow = dialogPrototype.showModal;
const originalClose = dialogPrototype.close;

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  globalThis.fetch = jest.fn();
  dialogPrototype.showModal = function showModal() { this.setAttribute('open', ''); };
  dialogPrototype.close = function close() { this.removeAttribute('open'); };
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  window.localStorage.clear();
  globalThis.fetch = originalFetch;
  dialogPrototype.showModal = originalShow;
  dialogPrototype.close = originalClose;
  delete globalThis.IS_REACT_ACT_ENVIRONMENT;
});

function respond(status, body) {
  return { status, ok: status < 400, json: async () => body };
}

async function mount(path, setupToken) {
  window.history.replaceState(null, '', path);
  await act(async () => root.render(<StrictMode><App path={path} setupToken={setupToken} /></StrictMode>));
}

function button(label) {
  return Array.from(host.querySelectorAll('button')).find((item) => item.textContent === label);
}

async function click(element) {
  await act(async () => element.click());
}

function fill(selector, value) {
  const input = host.querySelector(selector);
  const { set } = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value');
  set.call(input, value);
  input.dispatchEvent(new window.Event('input', { bubbles: true }));
}

/** Run 57b5462fc2b749359cd3a0d23eab3fbf, TASK-003, AC-005: unsigned access and credential sign-in use the server role. */
test('requires credentials and keeps employees out of the admin view', async () => {
  globalThis.fetch.mockImplementation(async (path) => {
    if (path.endsWith('/session')) {
      return respond(401, { message: 'Sign in required.' });
    }
    if (path === '/api/v1/requests') {
      return respond(200, []);
    }
    return respond(200, { account: employee, csrf_token: csrfToken });
  });

  await mount('/admin/accounts');
  expect(window.location.pathname).toBe('/sign-in');
  expect(host.querySelector('select')).toBeNull();
  await act(async () => {
    fill('#signin-identifier', employee.employee_identifier);
    fill('#signin-password', 'example employee password');
  });
  await click(button('Sign in'));

  expect(window.location.pathname).toBe('/requests');
  expect(host.querySelector('nav [aria-current="page"]').textContent).toBe('My requests');
  expect(host.querySelector('nav').textContent).toContain('Apply for leave');
  expect(host.querySelector('nav').textContent).not.toContain('Employee accounts');
  expect(globalThis.fetch).toHaveBeenCalledWith('/api/v1/auth/sign-in', expect.objectContaining({
    credentials: 'same-origin',
    body: JSON.stringify({ identifier: employee.employee_identifier, password: 'example employee password' }),
  }));
});

/** Run 57b5462fc2b749359cd3a0d23eab3fbf, TASK-003, AC-005: admin list, create/reset/disable, focus, and ambiguous outcome recovery. */
test('admin manages accounts with confirmation and only displays a returned link once', async () => {
  const writes = jest.fn()
    .mockResolvedValueOnce(respond(201, { account: employee, setup_url: setupUrl }))
    .mockRejectedValueOnce(new Error('Connection interrupted'))
    .mockResolvedValueOnce(respond(200, { account: employee, setup_url: setupUrl }))
    .mockResolvedValueOnce(respond(200, { account: { ...employee, active: false } }));
  globalThis.fetch.mockImplementation(async (path, options) => {
    if (path.endsWith('/session')) {
      return respond(200, { account: admin, csrf_token: csrfToken });
    }
    if (options.method === 'GET') {
      return respond(200, writes.mock.calls.length === 0 ? [] : [employee]);
    }
    return writes(path, options);
  });

  await mount('/');
  expect(window.location.pathname).toBe('/admin/requests');
  await click(host.querySelector('nav a[href="/admin/accounts"]'));
  await act(async () => {
    fill('#employee_identifier', employee.employee_identifier);
    fill('#display_name', employee.display_name);
  });
  await click(button('Create account'));
  expect(host.querySelector('#private-setup-link').value).toBe(setupUrl);
  expect(document.activeElement.getAttribute('role')).toBe('status');
  await click(button('Hide setup link'));
  expect(host.querySelector('#private-setup-link')).toBeNull();

  const reset = button('Reset password');
  await click(reset);
  expect(document.activeElement).toBe(button('Cancel'));
  await act(async () => host.querySelector('dialog').dispatchEvent(new window.Event('cancel', {
    bubbles: true, cancelable: true,
  })));
  expect(document.activeElement).toBe(reset);
  await click(reset);
  await click(button('Confirm'));
  expect(writes).toHaveBeenCalledTimes(2);
  expect(button('Reset password').disabled).toBe(true);
  expect(host.querySelector('[role="alert"]').textContent).toContain('Refresh accounts');
  await click(button('Refresh accounts'));
  expect(writes).toHaveBeenCalledTimes(2);
  await click(button('Reset password'));
  await click(button('Confirm'));
  expect(host.querySelector('#private-setup-link').value).toBe(setupUrl);
  await click(button('Hide setup link'));

  await click(button('Disable'));
  await click(button('Confirm'));
  expect(host.querySelector('.portal-badge').textContent).toBe('Disabled');
  expect(host.querySelector('dialog')).toBeNull();
  expect(writes).toHaveBeenLastCalledWith('/api/v1/admin/accounts/employee-id/disable',
    expect.objectContaining({ headers: expect.objectContaining({ 'X-CSRF-Token': csrfToken }) }));
});

/** Run 57b5462fc2b749359cd3a0d23eab3fbf, TASK-003, AC-006: theme changes and sign-out clears protected content. */
test('switches the theme and returns to credential sign-in after sign-out', async () => {
  globalThis.fetch.mockImplementation(async (path) => (path.endsWith('/session')
    ? respond(200, { account: employee, csrf_token: csrfToken })
    : path === '/api/v1/requests' ? respond(200, []) : respond(204)));
  await mount('/requests');

  await click(button('Dark theme'));
  expect(host.querySelector('.portal').dataset.theme).toBe('dark');
  await click(button('Sign out'));
  expect(window.location.pathname).toBe('/sign-in');
  expect(host.querySelector('nav')).toBeNull();
  expect(host.querySelector('input[autocomplete="current-password"]')).not.toBeNull();
  expect(window.localStorage.length).toBe(1);
  expect(window.localStorage.getItem('zepplin-theme')).toBe('dark');
});

/** Run 57b5462fc2b749359cd3a0d23eab3fbf, TASK-003, AC-006: successful setup requires credential sign-in. */
test('redeems a setup link and shows credential sign-in without creating a session', async () => {
  globalThis.fetch.mockResolvedValue(respond(204));
  await mount('/password-setup', 'test-link');

  await act(async () => fill('#setup-password', 'example chosen password'));
  await click(button('Set password'));
  expect(globalThis.fetch).toHaveBeenCalledTimes(1);
  expect(globalThis.fetch).toHaveBeenCalledWith('/api/v1/auth/password-setup', expect.objectContaining({
    body: JSON.stringify({ token: 'test-link', password: 'example chosen password' }),
  }));
  expect(window.location.pathname).toBe('/sign-in');
  expect(host.querySelector('[role="status"]').textContent).toContain('Password set');
  expect(host.querySelector('input[autocomplete="current-password"]')).not.toBeNull();
});
