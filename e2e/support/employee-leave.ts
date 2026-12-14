import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test as base, type Page } from '@playwright/test';
import { expectMyRequests, signIn } from './foundation';
import { initialPassword } from './settings';

type Fac = 'FAC-001' | 'FAC-002' | 'FAC-003' | 'FAC-004' | 'FAC-005';
type Account = Parameters<typeof signIn>[1];
type LeaveType = { id: string; label: string };
type Status = 'Pending' | 'Approved' | 'Declined' | 'Withdrawn';
type LeaveDates = { start_date: string; end_date: string };
type RequestSummary = LeaveDates & { leave_type: LeaveType; status: Status; id?: string };
type RequestDetails = RequestSummary & { id: string; note: string | null; source: string };
type StoredRequest = { id: string; detail: RequestDetails; summary: RequestSummary };
type Application = Partial<LeaveDates & { leave_type_id: string; note: string }>;
type Submission = { id: string; input: Required<LeaveDates & { leave_type_id: string }> & Application;
  expected_status: Status; expected_note: string | null };
type ValidationCase = { id: string; input: Application; fields: Record<string, string>;
  expected_request_count: number };
type WithdrawalCase = { id: string; request_id: string } & (
  { id: 'withdraw-for-correction'; after_cancel: { status: Status; in_pending_work_set: boolean };
    after_confirm: { status: Status; in_pending_work_set: boolean } } |
  { id: 'withdraw-after-decision'; status_at_confirmation_open: Status;
    decision_recorded_before_withdrawal: Status; expected_response_status: number;
    refreshed_status: Status; withdrawal_available: boolean }
);
type Seed = {
  accounts: Account[];
  leave_types: LeaveType[];
  requests: StoredRequest[];
  submissions: Submission[];
  validation_cases: ValidationCase[];
  withdrawal_cases: WithdrawalCase[];
  scenarios: Record<Fac, string[]>;
};

const e2e = resolve(__dirname, '..');
const seed: Seed = JSON.parse(readFileSync(resolve(e2e, 'fixtures/feat-001-employee-leave-requests.seed.json'), 'utf8'));

export function scenarioSeed(fac: Fac) {
  const ids = seed.scenarios[fac];
  const selected = <RecordType extends { id: string }>(records: RecordType[]) =>
    records.filter(({ id }) => ids.includes(id));
  return {
    accounts: selected(seed.accounts),
    leave_types: selected(seed.leave_types),
    requests: selected(seed.requests),
    submissions: selected(seed.submissions),
    validation_cases: selected(seed.validation_cases),
    withdrawal_cases: selected(seed.withdrawal_cases),
  };
}

export function database(action: 'seed' | 'clean' | 'decide' | 'pending', data: object) {
  const databasePath = readFileSync(resolve(e2e, '.tmp/database-path'), 'utf8').trim();
  const env = { ...process.env, DATABASE_SQLITE_PATH: databasePath, DATABASE_URL: '',
    DATABASE_MIGRATION_URL: '', E2E_INITIAL_PASSWORD: initialPassword, PYTHONDONTWRITEBYTECODE: '1' };
  return execFileSync(resolve(e2e, '.tmp/backend-venv/bin/python'),
    ['-m', 'e2e.support.leave_database', action], {
      cwd: resolve(e2e, '..'), env, encoding: 'utf8', input: JSON.stringify(data), timeout: 10_000,
    });
}

export const test = base.extend<{ leave: ReturnType<typeof scenarioSeed> }>({
  leave: async ({}, use, testInfo) => {
    const fac = testInfo.tags.find((tag) => /^@FAC-00[1-5]$/.test(tag)) as `@${Fac}`;
    const data = scenarioSeed(fac.slice(1) as Fac);
    const initial = { accounts: data.accounts, leave_types: data.leave_types, requests: data.requests };
    database('seed', initial);
    try {
      await use(data);
    } finally {
      database('clean', initial);
    }
  },
});

const calendar = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeZone: 'UTC' });
export function formattedDates({ start_date, end_date }: LeaveDates) {
  const start = calendar.format(new Date(`${start_date}T00:00:00Z`));
  return start_date === end_date ? start : `${start} – ${calendar.format(new Date(`${end_date}T00:00:00Z`))}`;
}

export const labels = {
  leave_type_id: 'Leave type', start_date: 'Start date', end_date: 'End date', note: 'Note (optional)',
};

export const main = (page: Page) => page.getByRole('main');
export const navigation = (page: Page) => page.getByRole('navigation', { name: 'Employee navigation' });
export const history = (page: Page) => page.getByRole('region', { name: 'Request history', exact: true });
export const details = (page: Page) => page.getByRole('region', { name: 'Leave details', exact: true });
export const withdrawButton = (page: Page) => main(page).getByRole('button', { name: 'Withdraw request', exact: true });
export const withdrawalDialog = (page: Page) => page.getByRole('dialog', { name: 'Withdraw request?', exact: true });

export async function signInEmployee(page: Page, employee: Account) {
  await page.goto('/sign-in');
  await signIn(page, employee, initialPassword);
  await expectMyRequests(page, employee);
}

export async function expectRequestCount(page: Page, count: number) {
  await expect(history(page).getByText(`${count} ${count === 1 ? 'request' : 'requests'}`, { exact: true })).toBeVisible();
  if (count === 0) {
    await expect(history(page).getByRole('heading', { name: 'No requests yet', exact: true })).toBeVisible();
  }
}

export async function openApplication(page: Page) {
  await navigation(page).getByRole('link', { name: 'Apply for leave', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Submit request', exact: true })).toBeEnabled();
}

export async function fillAndSubmit(page: Page, values: Application) {
  if (values.leave_type_id !== undefined) {
    await page.getByLabel(labels.leave_type_id, { exact: true }).selectOption(values.leave_type_id);
  }
  for (const field of ['start_date', 'end_date', 'note'] as const) {
    if (values[field] !== undefined) {
      await page.getByLabel(labels[field], { exact: true }).fill(values[field]);
    }
  }
  await page.getByRole('button', { name: 'Submit request', exact: true }).click();
}

export function submissionSummary(data: ReturnType<typeof scenarioSeed>, submission: Submission): RequestSummary {
  return {
    ...submission.input,
    leave_type: data.leave_types.find(({ id }) => id === submission.input.leave_type_id)!,
    status: submission.expected_status,
  };
}

function linkName(request: RequestSummary) {
  return request.id ? `View ${request.leave_type.label} request ${request.id}` : /^View /;
}

function requestRow(page: Page, request: RequestSummary) {
  return history(page).getByRole('row')
    .filter({ has: page.getByRole('rowheader', { name: request.leave_type.label, exact: true }) })
    .filter({ has: page.getByRole('cell', { name: formattedDates(request), exact: true }) })
    .filter({ has: page.getByRole('link', { name: linkName(request), exact: true }) });
}

export function requestLink(page: Page, request: RequestSummary) {
  return requestRow(page, request).getByRole('link', { name: linkName(request), exact: true });
}

export async function expectHistoryEntry(page: Page, request: RequestSummary) {
  await expect(requestRow(page, request).getByRole('cell', { name: request.status, exact: true })).toBeVisible();
}

export async function expectDetailStatus(page: Page, status: Status) {
  await expect(main(page).getByRole('heading', { name: 'Request details', exact: true })).toBeVisible();
  await expect(main(page).getByText(status, { exact: true })).toBeVisible();
}

export async function expectDetailDates(page: Page, request: LeaveDates) {
  await expect(details(page).getByText(formattedDates(request), { exact: true })).toBeVisible();
}

export async function expectOriginalDetails(page: Page, request: RequestDetails, status: Status) {
  await expectDetailStatus(page, status);
  await expect(main(page).getByText(request.id, { exact: true })).toBeVisible();
  await expect(details(page).getByText(request.leave_type.label, { exact: true })).toBeVisible();
  await expectDetailDates(page, request);
  await expect(details(page).getByText(request.note ?? 'No note provided.', { exact: true })).toBeVisible();
}

export async function openHistory(page: Page) {
  await navigation(page).getByRole('link', { name: 'My requests', exact: true }).click();
  await expect(main(page).getByRole('heading', { name: 'My requests', exact: true })).toBeVisible();
}

export async function openExistingRequest(page: Page, employee: Account, request: RequestDetails, status: Status) {
  await signInEmployee(page, employee);
  await requestLink(page, request).click();
  await expectOriginalDetails(page, request, status);
}

export async function openWithdrawal(page: Page) {
  await withdrawButton(page).click();
  await expect(withdrawalDialog(page)).toBeVisible();
}

export function saveDecision(id: string, status: Status) {
  database('decide', { id, status });
}

export function pendingReview(id: string): boolean {
  return JSON.parse(database('pending', { id }));
}
