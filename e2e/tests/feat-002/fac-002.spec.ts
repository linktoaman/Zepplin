import { expect } from '@playwright/test';
import {
  confirmDecision, expectDecisionOptions, expectOverlap, expectQueue, expectReviewStatus,
  openReview, returnToQueue, signInAdmin, test,
} from '../../support/administrator-review';

const tags = { tag: ['@FEAT-002', '@FAC-002'] };
const cases = [
  {
    title: 'Warn about a shared boundary with pending leave without blocking approval',
    otherStep: 'And Riley has separate Pending Personal leave from July 14 through July 16, 2027',
    advisoryStep: 'Then the Overlapping leave advisory lists only the Pending Personal leave from July 14 through July 16, 2027',
    status: 'Pending', source: 'native', approve: true,
  },
  {
    title: 'Warn about a shared boundary with approved leave',
    otherStep: 'And Riley has Approved Personal leave from July 10 through July 12, 2027',
    advisoryStep: 'Then the Overlapping leave advisory lists only the Approved Personal leave from July 10 through July 12, 2027',
    status: 'Approved', source: 'native', approve: false,
  },
  {
    title: 'Warn about a shared boundary with migrated approved leave',
    otherStep: 'And Riley has Approved Personal leave carried forward from the previous tracker from July 14 through July 15, 2027',
    advisoryStep: 'Then the Overlapping leave advisory lists only the Approved Personal leave from July 14 through July 15, 2027',
    status: 'Approved', source: 'legacy', approve: false,
  },
];

for (const scenarioCase of cases) {
  test(scenarioCase.title, tags, async ({ page, reviewSeed }) => {
    const { scenario, request } = reviewSeed;
    const reviewed = reviewSeed.review();
    const matches = scenario.expected_overlap_request_ids!.map(request);

    await test.step('Given Morgan Example is signed in as the designated administrator', async () => {
      await signInAdmin(page, reviewSeed.admin);
    });
    await test.step('And Riley Example has Pending Annual leave from July 12 through July 14, 2027', async () => {
      expect(reviewed).toMatchObject({ status: 'Pending', leave_type: { label: 'Annual' } });
    });
    await test.step(scenarioCase.otherStep, async () => {
      expect(matches).toHaveLength(1);
      expect(matches[0]).toMatchObject({
        employee: reviewed.employee, leave_type: { label: 'Personal' },
        status: scenarioCase.status, source: scenarioCase.source,
      });
    });
    await test.step("When Morgan opens Riley's Annual request for review", async () => {
      await openReview(page, reviewed);
    });
    await test.step(scenarioCase.advisoryStep, async () => {
      await expectOverlap(page, matches);
    });
    if (scenarioCase.approve) {
      await test.step('When Morgan confirms approval of the Annual request despite the advisory', async () => {
        await confirmDecision(page, scenario.decision!.status);
      });
      await test.step('Then the Annual request shows Approved', async () => {
        await expectReviewStatus(page, scenario.expected_status_after!);
      });
      await test.step('And the separate Personal request remains Pending in the queue', async () => {
        await returnToQueue(page);
        await expectQueue(page, scenario.expected_pending_request_ids_after!.map(request));
      });
    } else {
      await test.step('And Morgan can still choose to approve or decline the Annual request', async () => {
        await expectDecisionOptions(page);
      });
    }
  });
}
