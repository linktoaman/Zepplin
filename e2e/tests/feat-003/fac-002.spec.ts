import { expect } from '@playwright/test';
import { employeeMap, expectReport, expectReportRows, exportRows, seed, statusMap, test, typeMap, type Run } from '../../support/tracker-cutover';

test('Reject a batch containing unresolved mappings, malformed leave and a duplicate key', { tag: ['@FEAT-003', '@FAC-002'] }, async ({ cutover }) => {
  let preview: Run;
  let imported: Run;

  await test.step('Given the operator has an export with a valid Pending row, ambiguous employee ownership, an unmapped leave type, an invalid date on eligible leave and a reused tracker key', async () => {
    const [valid, ambiguous, unmapped, malformed, duplicate] = exportRows(cutover, 0);
    expect(statusMap[valid.status]).toBe('Pending');
    expect(seed.unverified_employees[ambiguous.employee_identifier]).toHaveLength(2);
    expect(typeMap[unmapped.leave_type]).toBeUndefined();
    expect(statusMap[malformed.status]).toBe('Pending');
    expect(duplicate.source_key).toBe(valid.source_key);
    await cutover.assertHistories(0);
    await cutover.assertQueue(0);
  });
  await test.step('And the ambiguous employee has no verified mapping', async () => {
    for (const identifier of Object.keys(seed.unverified_employees)) {
      expect(employeeMap[identifier]).toBeUndefined();
    }
  });
  await test.step('When the operator previews the export and then attempts to import it', async () => {
    preview = cutover.run(0);
    await cutover.assertHistories(1);
    await cutover.assertQueue(1);
    imported = cutover.run(1);
  });
  await test.step('Then both reports identify the unresolved employee and leave type, the invalid date and the duplicate key', async () => {
    expectReportRows(preview);
    expectReportRows(imported);
  });
  await test.step('And neither operation inserts a request', async () => {
    expectReport(preview);
    expectReport(imported);
  });
  await test.step('And the valid Pending row is absent from the employee histories and Pending queue', async () => {
    await cutover.assertHistories(2);
    await cutover.assertQueue(2);
  });
});
