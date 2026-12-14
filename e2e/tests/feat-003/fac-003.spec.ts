import { expect } from '@playwright/test';
import { expectReviewStatus } from '../../support/administrator-review';
import { expectReport, expectReportRows, exportRows, test, type Run } from '../../support/tracker-cutover';

test('Preserve portal decisions and withdrawals on an identical rerun', { tag: ['@FEAT-003', '@FAC-003'] }, async ({ page, cutover }) => {
  let rerun: Run;

  await test.step('Given the operator has imported the tracker export', async () => {
    expectReport(cutover.run(0));
    await cutover.assertHistories(0);
  });
  await test.step("And the administrator has approved Riley's imported Pending Annual leave and Casey has withdrawn their imported Pending Personal leave in the portal", async () => {
    await cutover.openReviewForAction(0, 0);
    await cutover.approve(0);
    await expectReviewStatus(page, 'Approved');
    await cutover.withdraw(1, 0);
  });
  await test.step('When the operator imports the unchanged tracker export again', async () => {
    rerun = cutover.run(1);
  });
  await test.step('Then the report counts all four eligible rows as already imported and inserts nothing', async () => {
    expectReport(rerun);
    expectReportRows(rerun);
  });
  await test.step('And the original requests still show the portal approval and withdrawal without duplicates', async () => {
    await cutover.assertHistories(1);
    await cutover.assertQueue(1);
  });
});

test('Reject changed source data for an already imported key', { tag: ['@FEAT-003', '@FAC-003'] }, async ({ page, cutover }) => {
  let revised: Run;

  await test.step("Given the operator has imported the tracker export and the administrator has approved Riley's imported Pending Annual leave", async () => {
    expectReport(cutover.run(0));
    await cutover.assertHistories(0);
    await cutover.openReviewForAction(0, 0);
    await cutover.approve(0);
    await expectReviewStatus(page, 'Approved');
  });
  await test.step('And a revised export changes the dates of that same tracker request and includes a separate new Pending request', async () => {
    const original = exportRows(cutover, 0);
    const [changed, added] = exportRows(cutover, 1);
    const matching = original.find((row) => row.source_key === changed.source_key);
    expect(matching).toBeDefined();
    expect([changed.start_date, changed.end_date]).not.toEqual([matching?.start_date, matching?.end_date]);
    expect(original.some((row) => row.source_key === added.source_key)).toBe(false);
  });
  await test.step('When the operator attempts to import the revised export', async () => {
    revised = cutover.run(1);
  });
  await test.step('Then the report identifies the changed source data as a conflict and inserts nothing', async () => {
    expectReport(revised);
    expectReportRows(revised);
  });
  await test.step("And Riley's original dates and portal approval are unchanged and the new request is absent", async () => {
    await cutover.assertHistories(1);
    await cutover.assertQueue(1);
  });
});
