import { expect } from '@playwright/test';
import { expectOverlap, expectReviewStatus, returnToQueue } from '../../support/administrator-review';
import { details, expectOriginalDetails, requestLink } from '../../support/employee-leave';
import { expectReport, test } from '../../support/tracker-cutover';

test('Review carried-forward leave and decide a Pending request without resubmission', { tag: ['@FEAT-003', '@FAC-004'] }, async ({ page, cutover }) => {
  const [before, after] = cutover.checkpoints;
  const [annualId] = before.queue;
  const [personalId] = before.employee_detail_row_ids!.riley!;

  await test.step("Given the operator has imported Riley's Pending Annual leave from July 8 through July 10, 2027 and Approved Personal leave from July 10 through July 12, 2027", async () => {
    expectReport(cutover.run(0));
  });
  await test.step('When Riley opens their request history', async () => {
    await cutover.historyFor('riley');
  });
  await test.step('Then the Approved Personal leave appears and its detail identifies it as carried forward', async () => {
    await cutover.assertHistory('riley', 0);
    const personal = cutover.request(personalId, 0);
    await requestLink(page, personal).click();
    await expectOriginalDetails(page, personal, 'Approved');
    await expect(details(page).getByText('Carried forward from the previous tracker.', { exact: true })).toBeVisible();
  });
  await test.step("When the administrator opens Riley's Pending Annual leave from the Pending queue", async () => {
    await cutover.openReviewForAction(0, 0);
    await expectReviewStatus(page, 'Pending');
  });
  await test.step('Then the review shows the carried-forward Approved Personal leave as an advisory because the requests share July 10', async () => {
    await expectOverlap(page, before.review_overlap_row_ids![annualId].map((rowId) => cutover.request(rowId, 0)));
  });
  await test.step('When the administrator confirms approval despite the advisory', async () => {
    await cutover.approve(0);
  });
  await test.step('Then the same Annual request becomes Approved and leaves the Pending queue without Riley resubmitting it', async () => {
    const annual = cutover.request(annualId, 1);
    await expectReviewStatus(page, 'Approved');
    await expect(page.getByRole('main').getByText(annual.id, { exact: true })).toBeVisible();
    await returnToQueue(page);
    await cutover.assertQueue(1);
  });
  await test.step('And Riley sees the approval on the original request in their history', async () => {
    await cutover.historyFor('riley');
    await cutover.assertHistory('riley', 1);
    const annual = cutover.request(after.employee_detail_row_ids!.riley![0], 1);
    await requestLink(page, annual).click();
    await expectOriginalDetails(page, annual, 'Approved');
  });
});
