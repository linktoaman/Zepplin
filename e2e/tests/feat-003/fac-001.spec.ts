import { expect } from '@playwright/test';
import { employeeMap, expectReport, expectReportRows, exportRows, seed, statusMap, test, typeMap, type Run } from '../../support/tracker-cutover';

test('Preview and import only the leave eligible at cutover', { tag: ['@FEAT-003', '@FAC-001'] }, async ({ cutover }) => {
  let preview: Run;
  let imported: Run;

  await test.step('Given the cutover business date is July 12, 2027 and the portal has no leave requests', async () => {
    expect(seed.cli.argv_after_mode[seed.cli.argv_after_mode.indexOf('--cutover-date') + 1]).toBe('2027-07-12');
    await cutover.assertHistories(0);
    await cutover.assertQueue(0);
  });
  await test.step('And the tracker export contains Pending leave both before and after cutover, Approved leave ending before, on and after cutover, and Declined and Withdrawn leave', async () => {
    expect(exportRows(cutover, 0).map((row) => [statusMap[row.status], row.end_date])).toEqual(expect.arrayContaining([
      ['Pending', '2027-07-10'], ['Pending', '2027-07-20'], ['Approved', '2027-07-11'],
      ['Approved', '2027-07-12'], ['Approved', '2027-08-04'], ['Declined', '2027-07-17'], ['Withdrawn', '2027-07-19'],
    ]));
  });
  await test.step('And the operator has verified the employee, leave type and status mappings', async () => {
    for (const row of exportRows(cutover, 0)) {
      expect(employeeMap[row.employee_identifier]).toBeTruthy();
      expect(typeMap[row.leave_type]).toBeTruthy();
      expect(statusMap[row.status]).toBeTruthy();
    }
  });
  await test.step('When the operator previews the tracker export', async () => {
    preview = cutover.run(0);
  });
  await test.step('Then the preview reports four eligible and three excluded rows, with no errors or insertions', async () => {
    expectReport(preview);
  });
  await test.step('And the eligible rows are both Pending requests, the Approved leave already underway that ends on cutover, and the future Approved leave', async () => {
    expectReportRows(preview);
  });
  await test.step('And the employee histories and Pending queue remain empty', async () => {
    await cutover.assertHistories(1);
    await cutover.assertQueue(1);
  });
  await test.step('When the operator imports the same export', async () => {
    imported = cutover.run(1);
  });
  await test.step('Then the import reports the same eligibility and exclusion counts and inserts exactly four requests', async () => {
    expectReport(imported);
    expectReportRows(imported);
    expect(imported.report.eligible).toBe(preview.report.eligible);
    expect(imported.report.excluded).toBe(preview.report.excluded);
  });
  await test.step('And the employee histories show only the eligible leave for the correct employees with the mapped leave types, original dates and statuses', async () => {
    await cutover.assertHistories(2);
    await cutover.assertQueue(2);
  });
});
