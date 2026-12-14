import { expect, type Response } from '@playwright/test';
import {
  expectDetailStatus, main, openExistingRequest, openWithdrawal, saveDecision, test,
  withdrawalDialog, withdrawButton,
} from '../../support/employee-leave';

test('A saved decision takes precedence over an open withdrawal confirmation', { tag: ['@FEAT-001', '@FAC-005'] }, async ({ page, leave }) => {
  const withdrawal = leave.withdrawal_cases.find(({ id }) => id === 'withdraw-after-decision')!;
  const { detail: original } = leave.requests.find(({ id }) => id === withdrawal.request_id)!;
  let attempt: Response;

  await test.step('Given Casey Example opens the withdrawal confirmation for a Pending Personal request for July 12, 2027', async () => {
    await openExistingRequest(page, leave.accounts[0], original, withdrawal.status_at_confirmation_open);
    await openWithdrawal(page);
  });
  await test.step('And an Approved decision is saved while Casey still sees the withdrawal confirmation', async () => {
    saveDecision(original.id, withdrawal.decision_recorded_before_withdrawal);
    await expect(withdrawalDialog(page)).toBeVisible();
  });
  await test.step('When Casey confirms the withdrawal from that view', async () => {
    [attempt] = await Promise.all([
      page.waitForResponse((response) => response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/v1/requests/${original.id}/withdraw`),
      withdrawalDialog(page).getByRole('button', { name: 'Confirm', exact: true }).click(),
    ]);
  });
  await test.step('Then the portal reports that the withdrawal did not go through', async () => {
    await expect(main(page).getByRole('status').filter({ hasText: 'The withdrawal did not go through.' })).toBeVisible();
    expect(attempt.status()).toBe(withdrawal.expected_response_status);
  });
  await test.step('And the refreshed request details show Approved instead of Withdrawn', async () => {
    await expectDetailStatus(page, withdrawal.refreshed_status);
    await expect(main(page).getByText('Withdrawn', { exact: true })).toHaveCount(0);
  });
  await test.step('And the refreshed details no longer offer withdrawal', async () => {
    await expect(withdrawButton(page)).toHaveCount(0);
  });
});
