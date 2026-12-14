import { expect } from '@playwright/test';
import {
  accountEntry, expectMyRequests, openEmployeeAccounts, privateSetupLink,
  scenarioRecords, setPassword, signIn, test,
} from '../../support/foundation';

test('Provision a new employee and complete first sign-in', { tag: ['@FEAT-000', '@FAC-002'] }, async ({ page, employeePage }) => {
  const [admin, riley] = scenarioRecords('FAC-002');
  const password = 'Only-for-e2e-Riley-first-password!';
  let setupLink: string;

  await test.step('Given Morgan Example is signed in as an administrator on Employee accounts', async () => {
    await openEmployeeAccounts(page, admin);
  });
  await test.step('And Riley Example does not yet have a portal account', async () => {
    await expect(accountEntry(page, riley)).toHaveCount(0);
  });
  await test.step("When Morgan creates an employee account using Riley's display name and assigned employee identifier", async () => {
    await page.getByLabel('Display name', { exact: true }).fill(riley.display_name);
    await page.getByLabel('Employee identifier', { exact: true }).fill(riley.employee_identifier);
    await page.getByRole('button', { name: 'Create account', exact: true }).click();
  });
  await test.step("Then Morgan sees confirmation that Riley's account was created", async () => {
    await expect(page.getByRole('status')).toContainText(`${riley.display_name}: account created.`);
  });
  await test.step('And Morgan receives a newly generated setup link for private delivery to Riley', async () => {
    setupLink = await privateSetupLink(page, riley);
  });
  await test.step('When Riley opens the privately delivered link and sets a first password', async () => {
    await setPassword(employeePage, setupLink, password);
  });
  await test.step('And Riley signs in with the assigned employee identifier and the new password', async () => {
    await signIn(employeePage, riley, password);
  });
  await test.step('Then Riley lands on My requests', async () => {
    await expectMyRequests(employeePage, riley);
  });
});
