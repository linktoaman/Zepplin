import { expect, test } from '@playwright/test';
import { adminNavigation, scenarioRecords, signIn } from '../../support/foundation';
import { initialPassword } from '../../support/settings';

test('Navigate the administrator shell and switch themes', { tag: ['@FEAT-000', '@FAC-005'] }, async ({ page }) => {
  const [admin] = scenarioRecords('FAC-005');
  const main = page.getByRole('main');
  const navigation = adminNavigation(page);

  await test.step('Given Morgan Example is on the credential sign-in screen with the light theme selected', async () => {
    await page.addInitScript(() => window.localStorage.setItem('zepplin-theme', 'light'));
    await page.goto('/sign-in');
    await expect(page.getByRole('heading', { name: 'Sign in', exact: true })).toBeVisible();
    await expect(main).toHaveCSS('color-scheme', 'light');
  });
  await test.step('When Morgan signs in as an administrator', async () => {
    await signIn(page, admin, initialPassword);
  });
  await test.step('Then Morgan lands on Pending queue', async () => {
    await expect(page).toHaveURL(/\/admin\/requests$/);
    const currentPage = navigation.getByRole('link', { name: 'Pending queue', exact: true });
    await expect(currentPage).toBeVisible();
    await expect(currentPage).toHaveAttribute('aria-current', 'page');
  });
  await test.step('When Morgan switches to the dark theme in the administrator shell', async () => {
    await page.getByRole('button', { name: 'Dark theme', exact: true }).click();
  });
  await test.step('Then the administrator shell uses the dark theme', async () => {
    await expect(main).toHaveCSS('color-scheme', 'dark');
  });
  await test.step('When Morgan switches back to the light theme', async () => {
    await page.getByRole('button', { name: 'Light theme', exact: true }).click();
  });
  await test.step('Then the administrator shell uses the light theme', async () => {
    await expect(main).toHaveCSS('color-scheme', 'light');
  });
  await test.step('When Morgan opens Employee accounts from the administrator navigation', async () => {
    await navigation.getByRole('link', { name: 'Employee accounts', exact: true }).click();
  });
  await test.step('Then the Employee accounts page is displayed', async () => {
    await expect(page).toHaveURL(/\/admin\/accounts$/);
    await expect(main.getByRole('heading', { name: 'Employee accounts', exact: true })).toBeVisible();
  });
});
