import { expect, type Response } from '@playwright/test';
import {
  confirmDecision, decisionButton, expectQueue, expectReviewStatus, openEmployeeRequest,
  openReview, returnToQueue, signInAdmin, test,
} from '../../support/administrator-review';
import { expectDetailStatus, main, openWithdrawal, withdrawalDialog } from '../../support/employee-leave';

test('Keep a withdrawal when an open review attempts a decision', { tag: ['@FEAT-002', '@FAC-005'] }, async ({ page, employeePage, reviewSeed }) => {
  const { scenario } = reviewSeed;
  const reviewed = reviewSeed.review();
  let attempt: Response;

  await test.step("Given Morgan Example opened the review of Riley Example's Pending Annual leave from July 12 through July 14, 2027", async () => {
    await signInAdmin(page, reviewSeed.admin);
    await openReview(page, reviewed);
    await expectReviewStatus(page, 'Pending');
  });
  await test.step("And Riley confirms withdrawal of that request in a separate session while Morgan's review remains open", async () => {
    await openEmployeeRequest(employeePage, reviewSeed.employee(reviewed), reviewed);
    await openWithdrawal(employeePage);
    await withdrawalDialog(employeePage).getByRole('button', { name: 'Confirm', exact: true }).click();
    await expectDetailStatus(employeePage, scenario.status_after_employee_withdraws!);
    await expectReviewStatus(page, 'Pending');
  });
  await test.step('When Morgan attempts to confirm approval from the open review', async () => {
    [attempt] = await Promise.all([
      page.waitForResponse((response) => response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/v1/admin/requests/${reviewed.id}/decision`),
      confirmDecision(page, scenario.decision!.status),
    ]);
  });
  await test.step('Then Morgan is told that the decision was not recorded and the latest status is Withdrawn', async () => {
    await expect(main(page).getByRole('status')).toHaveText(
      `Your decision was not recorded. The latest request status is ${scenario.expected_status_after}.`,
    );
    expect(attempt.status()).toBe(scenario.expected_decision_response_status);
  });
  await test.step('And the refreshed review shows Withdrawn with neither an approve nor a decline option', async () => {
    await expectReviewStatus(page, scenario.expected_status_after!);
    await expect(decisionButton(page, 'Approved')).toHaveCount(0);
    await expect(decisionButton(page, 'Declined')).toHaveCount(0);
  });
  await test.step('And the request is absent from the Pending queue after Morgan returns to it', async () => {
    await returnToQueue(page);
    await expectQueue(page, scenario.expected_pending_request_ids_after!.map(reviewSeed.request));
  });
});
