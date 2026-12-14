import { expect } from '@playwright/test';
import { advisory, openReview, signInAdmin, test } from '../../support/administrator-review';

const tags = { tag: ['@FEAT-002', '@FAC-003'] };
const cases = [
  {
    title: 'Ignore leave for a different employee on a shared date',
    otherStep: "And the only other request is Casey Example's Pending Personal leave for July 12, 2027",
    employee: 'Casey Example', status: 'Pending',
  },
  {
    title: 'Ignore declined leave on the same dates',
    otherStep: "And the only other request is Riley's Declined Personal leave for those same dates",
    employee: 'Riley Example', status: 'Declined',
  },
  {
    title: 'Ignore withdrawn leave on the same dates',
    otherStep: "And the only other request is Riley's Withdrawn Personal leave for those same dates",
    employee: 'Riley Example', status: 'Withdrawn',
  },
  {
    title: 'Ignore approved leave with no shared date',
    otherStep: "And the only other request is Riley's Approved Personal leave from July 15 through July 16, 2027",
    employee: 'Riley Example', status: 'Approved',
  },
  { title: 'Do not count a request as overlapping itself' },
];

for (const scenarioCase of cases) {
  test(scenarioCase.title, tags, async ({ page, reviewSeed }) => {
    const reviewed = reviewSeed.review();

    await test.step('Given Morgan Example is signed in as the designated administrator', async () => {
      await signInAdmin(page, reviewSeed.admin);
    });
    if (scenarioCase.otherStep) {
      await test.step('And Riley Example has Pending Annual leave from July 12 through July 14, 2027', async () => {
        expect(reviewed).toMatchObject({ status: 'Pending', leave_type: { label: 'Annual' } });
      });
      await test.step(scenarioCase.otherStep, async () => {
        const others = reviewSeed.requests.filter(({ id }) => id !== reviewed.id);
        expect(others).toHaveLength(1);
        expect(others[0].detail).toMatchObject({
          employee: { display_name: scenarioCase.employee }, status: scenarioCase.status,
          leave_type: { label: 'Personal' },
        });
      });
    } else {
      await test.step("And the only request is Riley Example's Pending Annual leave from July 12 through July 14, 2027", async () => {
        expect(reviewSeed.requests.map(({ id }) => id)).toEqual([reviewed.id]);
        expect(reviewed).toMatchObject({ status: 'Pending', leave_type: { label: 'Annual' } });
      });
    }
    await test.step("When Morgan opens Riley's Annual request for review", async () => {
      await openReview(page, reviewed);
    });
    await test.step('Then no Overlapping leave advisory is shown', async () => {
      expect(reviewSeed.scenario.expected_overlap_request_ids).toEqual([]);
      await expect(advisory(page)).toHaveCount(0);
    });
  });
}
