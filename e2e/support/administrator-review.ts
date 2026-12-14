import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, type Page } from '@playwright/test';
import { database, details, formattedDates, main, requestLink, signInEmployee } from './employee-leave';
import { adminNavigation, signIn, test as base } from './foundation';
import { initialPassword } from './settings';

type Account = Parameters<typeof signIn>[1] & { role: 'admin' | 'employee'; active: boolean };
type LeaveType = { id: string; label: string; active: boolean };
type Status = 'Pending' | 'Approved' | 'Declined' | 'Withdrawn';
type Decision = 'Approved' | 'Declined';
type RequestSummary = {
  id: string;
  employee: { id: string; display_name: string };
  leave_type: Pick<LeaveType, 'id' | 'label'>;
  start_date: string;
  end_date: string;
  status: Status;
};
type RequestDetail = RequestSummary & { note: string | null; source: 'native' | 'legacy' };
type StoredRequest = { id: string; employee_id: string; summary: RequestSummary; detail: RequestDetail };
type Scenario = {
  request_ids: string[];
  review_request_id?: string;
  expected_pending_request_ids?: string[];
  expected_overlap_request_ids?: string[];
  decision?: { status: Decision; confirm: boolean };
  expected_status_after?: Status;
  expected_pending_request_ids_after?: string[];
  expected_employee_status_after?: Status;
  status_after_employee_withdraws?: Status;
  expected_decision_response_status?: number;
};
type Seed = {
  accounts: Account[];
  leave_types: LeaveType[];
  requests: StoredRequest[];
  scenarios: Record<string, Record<string, Scenario>>;
};

const seed: Seed = JSON.parse(readFileSync(
  resolve(__dirname, '../fixtures/feat-002-administrator-review.seed.json'), 'utf8',
));

function scenarioSeed(fac: string, title: string) {
  const scenario = seed.scenarios[fac]?.[title];
  if (!scenario) throw new Error(`Missing seed for ${fac}: ${title}`);
  const requests = scenario.request_ids.map((id) => {
    const record = seed.requests.find((request) => request.id === id);
    if (!record) throw new Error(`Missing seed request ${id}`);
    return record;
  });
  const request = (id: string) => {
    const record = requests.find((candidate) => candidate.id === id);
    if (!record) throw new Error(`Request ${id} is not seeded for ${title}`);
    return record.detail;
  };
  const admin = seed.accounts.find(({ role }) => role === 'admin')!;
  const employees = seed.accounts.filter(({ role }) => role === 'employee');
  return {
    scenario, requests, admin, request,
    review: () => request(scenario.review_request_id!),
    employee: (record: RequestDetail) => employees.find(({ id }) => id === record.employee.id)!,
    initial: { accounts: employees, leave_types: seed.leave_types, requests },
  };
}

export const test = base.extend<{ reviewSeed: ReturnType<typeof scenarioSeed> }>({
  reviewSeed: async ({}, use, testInfo) => {
    const fac = testInfo.tags.find((tag) => /^@FAC-00[1-5]$/.test(tag))!;
    const data = scenarioSeed(fac.slice(1), testInfo.title);
    database('seed', data.initial);
    try {
      await use(data);
    } finally {
      database('clean', data.initial);
    }
  },
});

export async function signInAdmin(page: Page, admin: Account) {
  await page.goto('/sign-in');
  await signIn(page, admin, initialPassword);
  await expect(adminNavigation(page)).toBeVisible();
  await expect(page.getByRole('banner').getByText(admin.display_name, { exact: true })).toBeVisible();
}

const queue = (page: Page) => page.getByRole('region', { name: 'Requests awaiting review', exact: true });
const reviewLink = (scope: Page | ReturnType<typeof queue>, request: RequestSummary) => scope.getByRole('link', {
  name: `Review ${request.employee.display_name} request ${request.id}`, exact: true,
});

export async function openQueue(page: Page) {
  await adminNavigation(page).getByRole('link', { name: 'Pending queue', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Pending queue', exact: true })).toBeVisible();
}

export async function returnToQueue(page: Page) {
  await main(page).getByRole('link', { name: 'Back to pending queue', exact: true }).click();
}

export async function expectQueue(page: Page, requests: RequestSummary[]) {
  const region = queue(page);
  const count = requests.length;
  await expect(region.getByRole('status')).toHaveText(`${count} ${count === 1 ? 'request' : 'requests'}`);
  const rows = region.getByRole('row').filter({ has: page.getByRole('cell') });
  await expect(rows).toHaveCount(count);
  for (const request of requests) {
    const row = rows.filter({ has: reviewLink(page, request) });
    await expect(reviewLink(row, request)).toBeVisible();
    await expect(row.getByRole('rowheader', { name: request.employee.display_name, exact: true })).toBeVisible();
    await expect(row.getByRole('cell', { name: formattedDates(request), exact: true })).toBeVisible();
    await expect(row.getByRole('cell', { name: 'Pending', exact: true })).toBeVisible();
  }
}

export async function openReview(page: Page, request: RequestSummary) {
  await reviewLink(queue(page), request).click();
  await expect(main(page).getByRole('heading', { name: 'Review request', exact: true })).toBeVisible();
  await expect(main(page).getByText(request.id, { exact: true })).toBeVisible();
  await expect(details(page)).toBeVisible();
}

export async function expectReviewDetails(page: Page, request: RequestDetail) {
  const section = details(page);
  for (const text of [request.employee.display_name, request.leave_type.label, formattedDates(request),
    request.note ?? 'No note provided.']) {
    await expect(section.getByText(text, { exact: true })).toBeVisible();
  }
}

export const advisory = (page: Page) => page.getByRole('region', { name: 'Overlapping leave advisory', exact: true });

export async function expectOverlap(page: Page, matches: RequestSummary[]) {
  const warning = advisory(page);
  await expect(warning).toBeVisible();
  const items = warning.getByRole('listitem');
  await expect(items).toHaveCount(matches.length);
  for (const match of matches) {
    const item = items.filter({ has: page.getByText(match.leave_type.label, { exact: true }) })
      .filter({ has: page.getByText(formattedDates(match), { exact: true }) })
      .filter({ has: page.getByText(match.status, { exact: true }) });
    await expect(item).toBeVisible();
  }
}

const decisionName = (status: Decision) => status === 'Approved' ? 'Approve request' : 'Decline request';
export const decisionButton = (page: Page, status: Decision) => main(page).getByRole('button', {
  name: decisionName(status), exact: true,
});

export async function expectDecisionOptions(page: Page) {
  await expect(decisionButton(page, 'Approved')).toBeEnabled();
  await expect(decisionButton(page, 'Declined')).toBeEnabled();
}

export async function openDecision(page: Page, status: Decision) {
  await decisionButton(page, status).click();
  return page.getByRole('dialog', { name: decisionName(status), exact: true });
}

export async function confirmDecision(page: Page, status: Decision) {
  const dialog = await openDecision(page, status);
  await dialog.getByRole('button', { name: 'Confirm', exact: true }).click();
}

export async function expectReviewStatus(page: Page, status: Status) {
  await expect(main(page).getByRole('heading', { name: 'Review request', exact: true })).toBeVisible();
  await expect(main(page).getByText(status, { exact: true })).toBeVisible();
}

export async function openEmployeeRequest(page: Page, employee: Account, request: RequestDetail) {
  await signInEmployee(page, employee);
  await requestLink(page, request).click();
  await expect(main(page).getByText(request.id, { exact: true })).toBeVisible();
}
