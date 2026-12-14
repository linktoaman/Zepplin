import { expect } from '@playwright/test';
import {
  expectQueue, expectReviewDetails, openQueue, openReview, returnToQueue, signInAdmin, test,
} from '../../support/administrator-review';

const tags = { tag: ['@FEAT-002', '@FAC-001'] };

test('Review pending requests from both employees', tags, async ({ page, reviewSeed }) => {
  const pending = reviewSeed.scenario.expected_pending_request_ids!.map(reviewSeed.request);
  const riley = pending.find(({ employee }) => employee.display_name === 'Riley Example')!;
  const casey = pending.find(({ employee }) => employee.display_name === 'Casey Example')!;

  await test.step('Given Morgan Example is signed in as the designated administrator', async () => {
    await signInAdmin(page, reviewSeed.admin);
  });
  await test.step('And Riley Example has Pending Annual leave from July 12 through July 14, 2027 with the note "Family visit"', async () => {
    expect(riley).toMatchObject({ status: 'Pending', note: 'Family visit' });
  });
  await test.step('And Casey Example has Pending Personal leave for July 12, 2027 without a note', async () => {
    expect(casey).toMatchObject({ status: 'Pending', note: null });
  });
  await test.step('And Riley also has Approved, Declined and Withdrawn leave on file', async () => {
    const statuses = reviewSeed.requests.filter(({ employee_id }) => employee_id === riley.employee.id)
      .map(({ detail }) => detail.status);
    expect(statuses).toEqual(expect.arrayContaining(['Approved', 'Declined', 'Withdrawn']));
  });
  await test.step('When Morgan opens the Pending queue', async () => {
    await openQueue(page);
  });
  await test.step("Then only Riley's Pending Annual request and Casey's Pending Personal request are listed", async () => {
    await expectQueue(page, pending);
  });
  await test.step("When Morgan opens Riley's Annual request from the queue", async () => {
    await openReview(page, riley);
  });
  await test.step('Then the details show Riley Example, Annual leave, the inclusive dates July 12 through July 14, 2027 and the saved note "Family visit"', async () => {
    await expectReviewDetails(page, riley);
  });
  await test.step("When Morgan returns to the queue and opens Casey's Personal request", async () => {
    await returnToQueue(page);
    await openReview(page, casey);
  });
  await test.step('Then the details show Casey Example, Personal leave for July 12, 2027 and "No note provided."', async () => {
    await expectReviewDetails(page, casey);
  });
});

test('Show an empty queue when no leave is pending', tags, async ({ page, reviewSeed }) => {
  await test.step('Given Morgan Example is signed in as the designated administrator', async () => {
    await signInAdmin(page, reviewSeed.admin);
  });
  await test.step('And the only saved leave requests are Approved, Declined or Withdrawn', async () => {
    expect(reviewSeed.requests.map(({ detail }) => detail.status).sort()).toEqual(['Approved', 'Declined', 'Withdrawn']);
  });
  await test.step('When Morgan opens the Pending queue', async () => {
    await openQueue(page);
  });
  await test.step('Then it shows "No pending requests" and lists no requests', async () => {
    await expect(page.getByRole('heading', { name: 'No pending requests', exact: true })).toBeVisible();
    await expectQueue(page, reviewSeed.scenario.expected_pending_request_ids!.map(reviewSeed.request));
  });
});
