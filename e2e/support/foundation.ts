import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test as base, type Page } from '@playwright/test';
import { initialPassword } from './settings';

type Employee = {
  id: string;
  employee_identifier: string;
  display_name: string;
};

type FoundationSeed = {
  accounts: Employee[];
  provisioning_inputs: Employee[];
  scenarios: Record<string, string[]>;
};

export const test = base.extend<{ employeePage: Page }>({
  employeePage: async ({ browser, baseURL }, use, testInfo) => {
    const context = await browser.newContext({
      baseURL,
      recordVideo: { dir: testInfo.outputPath('employee-video') },
    });
    let page: Page | undefined;
    try {
      page = await context.newPage();
      await use(page);
    } finally {
      await context.close();
      const video = page?.video();
      if (video) {
        testInfo.attachments.push({
          name: 'employee-video', path: await video.path(), contentType: 'video/webm',
        });
      }
    }
  },
});

export function scenarioRecords(facId: string) {
  const seed: FoundationSeed = JSON.parse(readFileSync(
    join(__dirname, '../fixtures/feat-000-foundation.seed.json'), 'utf8',
  ));
  const records = [...seed.accounts, ...seed.provisioning_inputs];
  return seed.scenarios[facId].map((id) => {
    const record = records.find((candidate) => candidate.id === id);
    if (!record) throw new Error(`Missing seed record ${id} for ${facId}`);
    return record;
  });
}

export async function signIn(page: Page, employee: Employee, password: string) {
  await page.getByLabel('Identifier', { exact: true }).fill(employee.employee_identifier);
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
}

export function adminNavigation(page: Page) {
  return page.getByRole('navigation', { name: 'Administrator navigation' });
}

export async function openEmployeeAccounts(page: Page, admin: Employee) {
  await page.goto('/sign-in');
  await signIn(page, admin, initialPassword);
  await adminNavigation(page).getByRole('link', { name: 'Employee accounts', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Employee accounts', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Create account', exact: true })).toBeEnabled();
}

export function accountEntry(page: Page, employee: Employee) {
  return page.getByRole('region', { name: 'Existing accounts' }).getByRole('listitem')
    .filter({ has: page.getByText(employee.employee_identifier, { exact: true }) });
}

export async function privateSetupLink(page: Page, employee: Employee) {
  const link = page.getByLabel(`One-time setup link for ${employee.display_name}`, { exact: true });
  await expect(link).toBeVisible();
  await expect(link).toHaveValue(/\S/);
  return new URL(await link.inputValue(), page.url()).href;
}

export async function setPassword(page: Page, link: string, password: string) {
  await page.goto(link);
  await page.getByLabel('New password', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Set password', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Sign in', exact: true })).toBeVisible();
}

export async function expectMyRequests(page: Page, employee: Employee) {
  await expect(page).toHaveURL(/\/requests$/);
  const navigation = page.getByRole('navigation', { name: 'Employee navigation' });
  const currentPage = navigation.getByRole('link', { name: 'My requests', exact: true });
  await expect(currentPage).toBeVisible();
  await expect(currentPage).toHaveAttribute('aria-current', 'page');
  await expect(page.getByRole('banner').getByText(employee.display_name, { exact: true })).toBeVisible();
}
