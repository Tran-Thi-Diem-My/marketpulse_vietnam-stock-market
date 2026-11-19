import { test, expect } from '@playwright/test';

test('EOD synchronization dates and partial warning stay visible with usable historical charts', async ({ page, request }) => {
  const result = await request.get('/api/market/sync-status');
  expect(result.ok()).toBe(true);
  const status = await result.json();
  expect(['UP_TO_DATE', 'SYNCING', 'PARTIAL', 'STALE', 'ERROR']).toContain(status.status);
  await page.goto('/');
  const panel = page.getByRole('region', { name: 'Trạng thái đồng bộ EOD' });
  await expect(panel).toContainText('Phiên kỳ vọng:');
  await expect(panel).toContainText('Đã xác nhận:');
  if (status.stale) await expect(panel).toContainText('Biểu đồ tiếp tục dùng phiên đã xác nhận');
  await expect(panel).toContainText(status.latest_synced_trading_date);
  await panel.screenshot({ path: 'test-results/eod-sync-status.png', animations: 'disabled' });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});
