import { expect, test, type APIResponse } from '@playwright/test';

test('Report that the portal service is healthy', { tag: ['@FEAT-000', '@FAC-001'] }, async ({ request }) => {
  let response: APIResponse;
  let body: unknown;

  await test.step('Given the portal service is running', async () => {
    await expect(await request.get('/')).toBeOK();
  });
  await test.step('When a client sends a GET request to /api/health', async () => {
    response = await request.get('/api/health');
  });
  await test.step('Then the service responds with HTTP 200 and a JSON body', async () => {
    expect(response.status()).toBe(200);
    expect(response.headers()['content-type']).toMatch(/^application\/json(?:;|$)/i);
    body = await response.json();
  });
  await test.step('And the response reports the service status as "ok"', async () => {
    expect(body).toMatchObject({ status: 'ok' });
  });
});
