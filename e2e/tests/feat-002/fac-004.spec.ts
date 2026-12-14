import { expect } from '@playwright/test';
import {
  confirmDecision, expectDecisionOptions, expectQueue, expectReviewStatus, openDecision,
  openEmployeeRequest, openReview, returnToQueue, signInAdmin, test,
} from '../../support/administrator-review';
import { expectDetailStatus, main } from '../../support/employee-leave';

const tags = { tag: ['@FEAT-002', '@FAC-004'] };

test('Cancel a decision and leave the request pending', tags, async ({ page, reviewSeed }) => {
  const reviewed = reviewSeed.review();
  const { scenario } = reviewSeed;

  await test.step("Given Morgan Example is reviewing Riley Example's Pending Annual leave from July 12 through July 14, 2027", async () => {
    await signInAdmin(page, reviewSeed.admin);
    await openReview(page, reviewed);
    await expectReviewStatus(page, 'Pending');
  });
  await test.step('When Morgan chooses to approve the request and then cancels the confirmation', async () => {
    const dialog = await openDecision(page, scenario.decision!.status);
    await dialog.getByRole('button', { name: 'Cancel', exact: true }).click();
    await expect(dialog).toBeHidden();
  });
  await test.step('Then the review still shows Pending and Morgan can choose a decision again', async () => {
    await expectReviewStatus(page, scenario.expected_status_after!);
    await expectDecisionOptions(page);
  });
  await test.step("And Riley's Annual request remains in the Pending queue", async () => {
    await returnToQueue(page);
    await expectQueue(page, scenario.expected_pending_request_ids_after!.map(reviewSeed.request));
  });
});

const decisions = [
  {
    title: 'Save an approval and show it to the employee',
    given: "Given Morgan Example is reviewing Riley Example's Pending Annual leave from July 12 through July 14, 2027",
    other: 'And Casey Example also has Pending Personal leave for July 12, 2027',
    otherEmployee: 'Casey Example',
    decision: "When Morgan confirms approval of Riley's request",
    review: 'Then the review confirms the saved approval and shows Approved',
    queue: "And the Pending queue lists Casey's Personal request but no longer lists Riley's Annual request",
    employee: 'When Riley signs in and reopens the Annual request from My requests',
    outcome: 'Then its details show Approved',
  },
  {
    title: 'Save a decline and show it to the employee',
    given: "Given Morgan Example is reviewing Casey Example's Pending Personal leave for July 12, 2027",
    other: 'And Riley Example also has Pending Annual leave from July 12 through July 14, 2027',
    otherEmployee: 'Riley Example',
    decision: "When Morgan confirms decline of Casey's request",
    review: 'Then the review confirms the saved decline and shows Declined',
    queue: "And the Pending queue lists Riley's Annual request but no longer lists Casey's Personal request",
    employee: 'When Casey signs in and reopens the Personal request from My requests',
    outcome: 'Then its details show Declined',
  },
];

for (const decisionCase of decisions) {
  test(decisionCase.title, tags, async ({ page, reviewSeed }) => {
    const { scenario, request } = reviewSeed;
    const reviewed = reviewSeed.review();
    const remaining = scenario.expected_pending_request_ids_after!.map(request);

    await test.step(decisionCase.given, async () => {
      await signInAdmin(page, reviewSeed.admin);
      await openReview(page, reviewed);
      await expectReviewStatus(page, 'Pending');
    });
    await test.step(decisionCase.other, async () => {
      expect(remaining).toHaveLength(1);
      expect(remaining[0]).toMatchObject({ employee: { display_name: decisionCase.otherEmployee }, status: 'Pending' });
    });
    await test.step(decisionCase.decision, async () => {
      await confirmDecision(page, scenario.decision!.status);
    });
    await test.step(decisionCase.review, async () => {
      const status = scenario.expected_status_after!;
      await expect(main(page).getByRole('status')).toContainText(`Request ${status.toLowerCase()}.`);
      await expectReviewStatus(page, status);
    });
    await test.step(decisionCase.queue, async () => {
      await returnToQueue(page);
      await expectQueue(page, remaining);
    });
    await test.step(decisionCase.employee, async () => {
      await page.getByRole('button', { name: 'Sign out', exact: true }).click();
      await expect(page.getByRole('heading', { name: 'Sign in', exact: true })).toBeVisible();
      await openEmployeeRequest(page, reviewSeed.employee(reviewed), reviewed);
    });
    await test.step(decisionCase.outcome, async () => {
      await expectDetailStatus(page, scenario.expected_employee_status_after!);
    });
  });
}
