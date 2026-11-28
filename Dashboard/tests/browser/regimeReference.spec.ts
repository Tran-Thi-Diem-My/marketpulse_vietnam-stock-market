import { test, expect } from '@playwright/test';

test('ALL regime uses HOSE reference and latest confirmed Quiet with contrary confirmations', async ({ page, request }) => {
  const all = (await (await request.get('/api/market/overview?board=ALL')).json()).data;
  const hose = (await (await request.get('/api/market/overview?board=HOSE')).json()).data;
  expect(all.metadata.indicatorBoards).toEqual(['HOSE','HNX','UPCOM']);
  expect(all.metadata.benchmarkBoard).toBe('HOSE');
  expect(all.marketStatus).toMatchObject({ tradingDate: '2026-11-17', regime: 'Quiet', confirmationStatus: 'CONFIRMED' });
  expect(all.marketStatus.contradictingSignals).toEqual(['breadth_not_neutral','ew_not_neutral']);
  expect(all.charts.equalWeightVsIndex.at(-1).vnIndexReturnPct).toBe(hose.charts.equalWeightVsIndex.at(-1).vnIndexReturnPct);
  expect(all.metadata.indicators.net_breadth_pct).not.toBe(hose.metadata.indicators.net_breadth_pct);
  await page.goto('/');
  await page.getByLabel('Phạm vi EOD').selectOption('ALL');
  const card = page.getByText('Trạng thái thị trường', { exact: true }).locator('..').locator('..');
  await expect(card).toContainText('Đã xác nhận mới nhất · 2026-11-17 · ALL', { timeout: 60000 });
  await expect(card.locator('span.truncate').filter({ hasText: /^Quiet$/ })).toBeVisible();
  await expect(card).toContainText('2 tín hiệu xác nhận trái chiều');
  await card.screenshot({ path: 'test-results/all-regime-vnindex-reference.png', animations: 'disabled' });
  await expect(page.getByLabel('Nguồn dữ liệu EOD')).toHaveCount(0);
  await page.getByRole('tab', { name: 'Provisional Analytics', exact: true }).click();
  await expect(page.getByTestId('historical-analytics-section')).toHaveCount(0);
  await page.getByRole('tab', { name: 'Verified Analytics', exact: true }).click();
  await expect(card).toContainText('Đã xác nhận mới nhất · 2026-11-17 · ALL');
  await expect(card.locator('span.truncate').filter({ hasText: /^Quiet$/ })).toBeVisible();
});
