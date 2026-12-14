import { expect, test } from '@playwright/test';
import { accountEntry, openEmployeeAccounts, scenarioRecords } from '../../support/foundation';

test('Confirm that an employee account was disabled', { tag: ['@FEAT-000', '@FAC-004'] }, async ({ page }) => {
  const [admin, jordan] = scenarioRecords('FAC-004');

  await test.step('Given Morgan Example is signed in as an administrator on Employee accounts', async () => {
    await openEmployeeAccounts(page, admin);
  });
  await test.step('And Jordan Example has an enabled employee account', async () => {
    await expect(accountEntry(page, jordan).getByText('Enabled', { exact: true })).toBeVisible();
  });
  await test.step("When Morgan confirms that Jordan's account should be disabled", async () => {
    await accountEntry(page, jordan).getByRole('button', { name: `Disable ${jordan.display_name}`, exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Disable employee?' });
    await dialog.getByRole('button', { name: 'Confirm', exact: true }).click();
  });
  await test.step("Then Morgan sees confirmation that Jordan's account was disabled", async () => {
    await expect(page.getByRole('status')).toHaveText(`${jordan.display_name}: account disabled.`);
  });
  await test.step("And Jordan's account is shown as Disabled", async () => {
    await expect(accountEntry(page, jordan).getByText('Disabled', { exact: true })).toBeVisible();
  });
});
