import { expect } from '@playwright/test';
import {
  expectDetailStatus, expectHistoryEntry, expectOriginalDetails, fillAndSubmit, openApplication,
  openExistingRequest, openHistory, openWithdrawal, pendingReview, requestLink, submissionSummary,
  test, withdrawalDialog, withdrawButton,
} from '../../support/employee-leave';

test('Cancel a withdrawal and keep the request Pending', { tag: ['@FEAT-001', '@FAC-004'] }, async ({ page, leave }) => {
  const withdrawal = leave.withdrawal_cases.find(({ id }) => id === 'withdraw-for-correction')!;
  const { detail: original } = leave.requests.find(({ id }) => id === withdrawal.request_id)!;
  const status = withdrawal.after_cancel.status;

  await test.step('Given Casey Example is viewing a Pending Annual request for June 7 through June 9, 2027', async () => {
    await openExistingRequest(page, leave.accounts[0], original, original.status);
  });
  await test.step('When Casey chooses to withdraw the request and then cancels the confirmation', async () => {
    await openWithdrawal(page);
    await withdrawalDialog(page).getByRole('button', { name: 'Cancel', exact: true }).click();
    await expect(withdrawalDialog(page)).toBeHidden();
  });
  await test.step('Then the request details still show Pending and withdrawal is still available', async () => {
    await expectDetailStatus(page, status);
    await expect(withdrawButton(page)).toBeVisible();
    await expect(withdrawButton(page)).toBeEnabled();
  });
  await test.step('And the request is still Pending in My requests', async () => {
    await openHistory(page);
    await expectHistoryEntry(page, { ...original, status });
  });
});

test('Withdraw a request and submit a separate corrected application', { tag: ['@FEAT-001', '@FAC-004'] }, async ({ page, leave }) => {
  const withdrawal = leave.withdrawal_cases.find(({ id }) => id === 'withdraw-for-correction')!;
  const { detail: original } = leave.requests.find(({ id }) => id === withdrawal.request_id)!;
  const submission = leave.submissions.find(({ id }) => id === 'submit-corrected-dates')!;
  const corrected = submissionSummary(leave, submission);
  const status = withdrawal.after_confirm.status;

  await test.step('Given Casey Example is viewing a Pending Annual request for June 7 through June 9, 2027 with the note "Summer break"', async () => {
    await openExistingRequest(page, leave.accounts[0], original, original.status);
    expect(pendingReview(original.id)).toBe(true);
  });
  await test.step('When Casey confirms the withdrawal', async () => {
    await openWithdrawal(page);
    await withdrawalDialog(page).getByRole('button', { name: 'Confirm', exact: true }).click();
  });
  await test.step('Then the original request shows Withdrawn with the same leave type, dates and note', async () => {
    await expectOriginalDetails(page, original, status);
  });
  await test.step('And it remains in My requests but is removed from the set of requests awaiting review', async () => {
    await openHistory(page);
    await expectHistoryEntry(page, { ...original, status });
    expect(pendingReview(original.id)).toBe(withdrawal.after_confirm.in_pending_work_set);
  });
  await test.step('When Casey applies for Annual leave from June 8 through June 9, 2027 with the note "Summer break"', async () => {
    await openApplication(page);
    await fillAndSubmit(page, submission.input);
  });
  await test.step('Then My requests shows a separate Pending request for the corrected dates', async () => {
    await expectHistoryEntry(page, corrected);
    const link = requestLink(page, corrected);
    await expect(link).toHaveAttribute('href', /^\/requests\/.+/);
    await expect(link).not.toHaveAttribute('href', `/requests/${original.id}`);
  });
  await test.step('And the original request still shows Withdrawn with its original details', async () => {
    await expectHistoryEntry(page, { ...original, status });
    await requestLink(page, original).click();
    await expectOriginalDetails(page, original, status);
  });
});
