import { test, expect } from '@playwright/test';

test('provisional analytics section separates historical confirmed data from provisional 2026-11-18..2026-11-25 across all scopes', async ({ page, request }) => {
  const errors: string[] = [];
  page.on('pageerror', e => errors.push(e.message));

  // Verify backend API separation first
  const histRes = await (await request.get('/api/market/overview?board=HOSE')).json();
  expect(histRes.status).toBe('available');
  expect(histRes.data.metadata.channel).toBe('HISTORICAL_VERIFIED');
  expect(histRes.data.metadata.confirmedHistoricalThrough).toBe('2026-11-17');

  const provRes = await (await request.get('/api/market/provisional?board=HOSE')).json();
  expect(provRes.status).toBe('available');
  expect(provRes.data.channel).toBe('PROVISIONAL');
  expect(provRes.data.publicationStatus).toBe('PROVISIONAL');
  expect(provRes.data.tradingDate).toBe('2026-11-25');
  expect(provRes.data.confirmedHistoricalThrough).toBe('2026-11-17');
  expect(provRes.data.availableDates).toEqual(['2026-11-18', '2026-11-19', '2026-11-20', '2026-11-23', '2026-11-25']);
  expect(provRes.data.marketRegime.officialLabel).toBeNull();
  expect(provRes.data.marketRegime.displayStatus).toBe('INDETERMINATE');
  expect(provRes.data.marketRegime.publicationStatus).toBe('BLOCKED');
  expect(provRes.data.indicatorValues.net_breadth_ma5).toBeNull();
  expect(provRes.data.indicatorValues.ad_line).toBeNull();

  // Open dashboard UI
  await page.goto('/');
  await expect(page.getByTestId('provisional-analytics-section')).toBeVisible({ timeout: 90000 });
  await expect(page.getByTestId('historical-analytics-section')).toBeVisible({ timeout: 90000 });

  // Mandatory disclosure text (TASK-B04 / AC-P05)
  await expect(page.getByTestId('provisional-disclosure-banner')).toContainText(
    'Kết quả sơ bộ được tính trên tập cổ phiếu có dữ liệu hợp lệ, chưa xác nhận khả năng đại diện đầy đủ cho toàn thị trường.'
  );

  // Verify Historical section shows 2026-11-17 and legacy BNW disclosure while Provisional shows 2026-11-25
  await expect(page.getByTestId('historical-analytics-section')).toContainText('Historical Analytics · Kênh Lịch sử Đã công bố (2026-11-17)');
  await expect(page.getByTestId('historical-analytics-section')).toContainText('BNW ngày 14/04/2026');
  await expect(page.getByTestId('provisional-analytics-section')).toContainText('Phiên: 2026-11-25 · Phạm vi: HOSE');
  await expect(page.getByTestId('provisional-counts')).toContainText('412 / 380 / 32');

  // Verify 7 ready indicators and 2 blocked indicators + Market Regime Official label: null
  await expect(page.getByTestId('provisional-ready-indicators').locator('> div')).toHaveCount(7);
  await expect(page.getByTestId('prov-blocked-net_breadth_ma5')).toHaveText('BLOCKED (null)');
  await expect(page.getByTestId('prov-blocked-ad_line')).toHaveText('BLOCKED (null)');
  await expect(page.getByTestId('provisional-regime-card')).toContainText('Official label: null');
  await expect(page.getByTestId('provisional-regime-status')).toHaveText('INDETERMINATE (BLOCKED)');

  // Test scope switching across ALL, HNX, UPCOM, HOSE
  const scopeGroup = page.getByRole('group', { name: 'Bộ lọc sàn Provisional' });
  await scopeGroup.getByRole('button', { name: 'ALL', exact: true }).click();
  await expect(page.getByTestId('provisional-analytics-section')).toContainText('Phiên: 2026-11-25 · Phạm vi: ALL', { timeout: 60000 });
  await expect(page.getByTestId('provisional-counts')).toContainText('1519 / 855 / 664', { timeout: 60000 });

  await page.getByRole('group', { name: 'Bộ lọc sàn Provisional' }).getByRole('button', { name: 'HNX', exact: true }).click();
  await expect(page.getByTestId('provisional-analytics-section')).toContainText('Phiên: 2026-11-25 · Phạm vi: HNX', { timeout: 60000 });
  await expect(page.getByTestId('provisional-counts')).toContainText('299 / 199 / 100', { timeout: 60000 });

  await page.getByRole('group', { name: 'Bộ lọc sàn Provisional' }).getByRole('button', { name: 'UPCOM', exact: true }).click();
  await expect(page.getByTestId('provisional-analytics-section')).toContainText('Phiên: 2026-11-25 · Phạm vi: UPCOM', { timeout: 60000 });
  await expect(page.getByTestId('provisional-counts')).toContainText('808 / 276 / 532', { timeout: 60000 });

  // Switch provisional session date to 2026-11-18
  await page.getByLabel('Phiên Sơ bộ Provisional').selectOption('2026-11-18');
  await expect(page.getByTestId('provisional-analytics-section')).toContainText('Phiên: 2026-11-18 · Phạm vi: UPCOM', { timeout: 60000 });

  // Return to HOSE & 2026-11-25 and capture full-page screenshot evidence
  await page.getByLabel('Phiên Sơ bộ Provisional').selectOption('2026-11-25');
  await page.getByRole('group', { name: 'Bộ lọc sàn Provisional' }).getByRole('button', { name: 'HOSE', exact: true }).click();
  await expect(page.getByTestId('provisional-analytics-section')).toContainText('Phiên: 2026-11-25 · Phạm vi: HOSE', { timeout: 60000 });
  await page.screenshot({ path: 'test-results/provisional-analytics.png', fullPage: true });

  expect(errors).toEqual([]);
});
