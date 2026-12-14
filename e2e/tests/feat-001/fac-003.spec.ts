import { expect } from '@playwright/test';
import { expectHistoryEntry, main, openHistory, requestLink, signInEmployee, test } from '../../support/employee-leave';

test('See the saved status of each request in history and details', { tag: ['@FEAT-001', '@FAC-003'] }, async ({ page, leave }) => {
  const firstVisits: Record<string, string> = {};
  const reopened: Record<string, string> = {};
  const approved = leave.requests.find(({ summary }) => summary.status === 'Approved')!;
  const declined = leave.requests.find(({ summary }) => summary.status === 'Declined')!;
  const visibleStatus = main(page).getByText(/^(Pending|Approved|Declined|Withdrawn)$/).filter({ visible: true });

  await test.step('Given Riley Example is signed in and has the following saved leave requests:', async () => {
    await signInEmployee(page, leave.accounts[0]);
  });
  await test.step('When Riley opens My requests', async () => {
    await openHistory(page);
  });
  await test.step('Then each request shows its saved status alongside its leave type and dates', async () => {
    for (const { summary } of leave.requests) {
      await expectHistoryEntry(page, summary);
    }
  });
  await test.step("When Riley opens each request's details from My requests", async () => {
    for (const { id, summary } of leave.requests) {
      await requestLink(page, summary).click();
      await expect(main(page).getByText(id, { exact: true })).toBeVisible();
      firstVisits[id] = await visibleStatus.innerText();
      await openHistory(page);
    }
  });
  await test.step('Then each detail view shows the same status as its history entry', async () => {
    for (const { id, summary } of leave.requests) {
      expect(firstVisits[id], `Detail status for ${id}`).toBe(summary.status);
    }
  });
  await test.step('When Riley returns to My requests and reopens both decided requests', async () => {
    for (const { id, summary } of [approved, declined]) {
      await openHistory(page);
      await requestLink(page, summary).click();
      await expect(main(page).getByText(id, { exact: true })).toBeVisible();
      reopened[id] = await visibleStatus.innerText();
    }
  });
  await test.step('Then the Personal request for May 10 through May 12 still shows Approved', async () => {
    expect(reopened[approved.id]).toBe(approved.summary.status);
  });
  await test.step('And the Annual request for May 17 through May 18 still shows Declined', async () => {
    expect(reopened[declined.id]).toBe(declined.summary.status);
  });
});
