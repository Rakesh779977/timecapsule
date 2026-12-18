import { expect, test } from '@playwright/test';

test('end-to-end: login, generate demo trace, inspect waterfall, replay with fault, compare diff', async ({
  page,
}) => {
  await page.goto('/login');
  await page.getByLabel('Email').fill(process.env.TIMECAPSULE_ADMIN_EMAIL || 'admin@timecapsule.local');
  await page
    .getByLabel('Password')
    .fill(process.env.TIMECAPSULE_ADMIN_PASSWORD || 'timecapsule-admin-dev');
  await page.getByRole('button', { name: 'Sign In' }).click();

  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByText('Observability Overview')).toBeVisible();

  // Trigger a genuine demo trace via checkout-service
  await page.getByRole('button', { name: /Generate Demo Trace/i }).click();
  await page.getByRole('button', { name: /Healthy Checkout/i }).click();

  await expect(page).toHaveURL(/\/app\/traces\/.+/);
  await expect(page.getByText('Execution Waterfall')).toBeVisible();

  // Select HTTP 500 fault profile and trigger replay
  await page.getByLabel('Replay fault profile').selectOption('http_500');
  await page.getByRole('button', { name: /Replay Trace/i }).click();

  await expect(page).toHaveURL(/\/app\/replays\?job=.+/);
  await expect(page.getByText(/COMPLETED/i)).toBeVisible({ timeout: 25_000 });
  await expect(page.getByText('BEHAVIOR DIVERGED')).toBeVisible();
  await expect(page.getByText('$.http.status_code')).toBeVisible();
});
