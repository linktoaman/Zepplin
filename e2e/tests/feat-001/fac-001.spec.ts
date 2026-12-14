import { expect, type Page } from '@playwright/test';
import {
  details, expectDetailDates, expectHistoryEntry, expectRequestCount, fillAndSubmit, labels,
  openApplication, requestLink, signInEmployee, submissionSummary, test,
} from '../../support/employee-leave';

async function expectAvailableLeaveTypes(page: Page) {
  await openApplication(page);
  const leaveType = page.getByLabel(labels.leave_type_id, { exact: true });
  for (const label of ['Annual', 'Personal']) {
    await expect(leaveType.getByRole('option', { name: label, exact: true })).toBeEnabled();
  }
}

test('Submit a single day of leave without a note', { tag: ['@FEAT-001', '@FAC-001'] }, async ({ page, leave }) => {
  const submission = leave.submissions.find(({ id }) => id === 'submit-single-day-no-note')!;
  const request = submissionSummary(leave, submission);

  await test.step('Given Riley Example is signed in and has no leave requests', async () => {
    await signInEmployee(page, leave.accounts[0]);
    await expectRequestCount(page, 0);
  });
  await test.step('And Annual and Personal leave are available', async () => {
    await expectAvailableLeaveTypes(page);
  });
  await test.step('When Riley applies for Annual leave for February 8, 2027 with no note', async () => {
    await fillAndSubmit(page, submission.input);
  });
  await test.step('Then My requests shows a new Pending Annual request for February 8, 2027', async () => {
    await expectHistoryEntry(page, request);
  });
  await test.step('When Riley opens the new request from My requests', async () => {
    await requestLink(page, request).click();
  });
  await test.step('Then the request details show that no note was provided', async () => {
    await expect(details(page).getByText(submission.expected_note ?? 'No note provided.', { exact: true })).toBeVisible();
  });
});

test('Submit an inclusive range of leave with a note', { tag: ['@FEAT-001', '@FAC-001'] }, async ({ page, leave }) => {
  const submission = leave.submissions.find(({ id }) => id === 'submit-continuous-range-with-note')!;
  const request = submissionSummary(leave, submission);

  await test.step('Given Riley Example is signed in and has no leave requests', async () => {
    await signInEmployee(page, leave.accounts[0]);
    await expectRequestCount(page, 0);
  });
  await test.step('And Annual and Personal leave are available', async () => {
    await expectAvailableLeaveTypes(page);
  });
  await test.step('When Riley applies for Personal leave from March 15 through March 17, 2027 with the note "Family visit"', async () => {
    await fillAndSubmit(page, submission.input);
  });
  await test.step('Then My requests shows one new Pending Personal request covering March 15 through March 17, 2027', async () => {
    await expectRequestCount(page, 1);
    await expectHistoryEntry(page, request);
  });
  await test.step('When Riley reopens the new request from My requests', async () => {
    await requestLink(page, request).click();
  });
  await test.step('Then the request details show the full date range and the saved note "Family visit"', async () => {
    await expectDetailDates(page, request);
    await expect(details(page).getByText(submission.expected_note!, { exact: true })).toBeVisible();
  });
});
