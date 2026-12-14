import { expect } from '@playwright/test';
import {
  expectRequestCount, fillAndSubmit, labels, openApplication, openHistory, signInEmployee, test,
} from '../../support/employee-leave';

const scenarios = [
  {
    id: 'validation-missing-leave-type',
    title: 'Leave type is required',
    when: 'When Riley submits a request for April 12 through April 14, 2027 with the note "Travel plans" but leaves Leave type blank',
    then: 'Then Leave type is highlighted with a message to select a leave type',
    retained: 'And the form retains both dates and the note',
  },
  {
    id: 'validation-missing-start-date',
    title: 'Start date is required',
    when: 'When Riley submits an Annual leave request with an end date of April 14, 2027 and the note "Travel plans" but leaves Start date blank',
    then: 'Then Start date is highlighted with a message to enter a start date',
    retained: 'And the form retains Annual leave, the end date and the note',
  },
  {
    id: 'validation-missing-end-date',
    title: 'End date is required',
    when: 'When Riley submits an Annual leave request with a start date of April 12, 2027 and the note "Travel plans" but leaves End date blank',
    then: 'Then End date is highlighted with a message to enter an end date',
    retained: 'And the form retains Annual leave, the start date and the note',
  },
  {
    id: 'validation-reversed-dates',
    title: 'End date cannot precede start date',
    when: 'When Riley submits an Annual leave request starting April 14, 2027 and ending April 12, 2027 with the note "Travel plans"',
    then: 'Then End date is highlighted with a message that it must be on or after the start date',
    retained: 'And the form retains Annual leave, both entered dates and the note',
  },
];

for (const scenario of scenarios) {
  test(scenario.title, { tag: ['@FEAT-001', '@FAC-002'] }, async ({ page, leave }) => {
    const validation = leave.validation_cases.find(({ id }) => id === scenario.id)!;

    await test.step('Given Riley Example is signed in and has no leave requests', async () => {
      await signInEmployee(page, leave.accounts[0]);
      await expectRequestCount(page, 0);
    });
    await test.step(scenario.when, async () => {
      await openApplication(page);
      await fillAndSubmit(page, validation.input);
    });
    await test.step(scenario.then, async () => {
      for (const [field, message] of Object.entries(validation.fields)) {
        const input = page.getByLabel(labels[field as keyof typeof labels], { exact: true });
        await expect(input).toHaveAttribute('aria-invalid', 'true');
        await expect(input).toHaveAccessibleDescription(message);
        await expect(page.getByRole('region', { name: 'Leave application', exact: true })
          .getByText(message, { exact: true }).filter({ visible: true }).first()).toBeVisible();
      }
    });
    await test.step(scenario.retained, async () => {
      for (const [field, value] of Object.entries(validation.input)) {
        await expect(page.getByLabel(labels[field as keyof typeof labels], { exact: true })).toHaveValue(value);
      }
    });
    await test.step('And My requests still has no requests', async () => {
      await openHistory(page);
      await expectRequestCount(page, validation.expected_request_count);
    });
  });
}
