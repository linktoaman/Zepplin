import { expect } from '@playwright/test';
import {
  accountEntry, expectMyRequests, openEmployeeAccounts, privateSetupLink,
  scenarioRecords, setPassword, signIn, test,
} from '../../support/foundation';

test('Recover access with a replacement setup link', { tag: ['@FEAT-000', '@FAC-003'] }, async ({ page, employeePage }) => {
  const [admin, casey] = scenarioRecords('FAC-003');
  const password = 'Only-for-e2e-Casey-replacement-password!';
  let setupLink: string;

  await test.step('Given Morgan Example is signed in as an administrator on Employee accounts', async () => {
    await openEmployeeAccounts(page, admin);
  });
  await test.step('And Casey Example has an enabled employee account with an existing password', async () => {
    await expect(accountEntry(page, casey).getByText('Enabled', { exact: true })).toBeVisible();
  });
  await test.step('When Morgan confirms the password reset for Casey', async () => {
    await accountEntry(page, casey).getByRole('button', { name: `Reset password for ${casey.display_name}`, exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Reset employee password?' });
    await dialog.getByRole('button', { name: 'Confirm', exact: true }).click();
  });
  await test.step('Then Morgan receives a newly generated replacement setup link for private delivery to Casey', async () => {
    setupLink = await privateSetupLink(page, casey);
  });
  await test.step('When Casey opens the privately delivered replacement link and sets a replacement password', async () => {
    await setPassword(employeePage, setupLink, password);
  });
  await test.step('And Casey signs in with the assigned employee identifier and the replacement password', async () => {
    await signIn(employeePage, casey, password);
  });
  await test.step('Then Casey lands on My requests', async () => {
    await expectMyRequests(employeePage, casey);
  });
});
