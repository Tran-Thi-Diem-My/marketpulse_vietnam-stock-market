import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';

test('provisional analytics follows the committed release across all scopes and retains blocked values', async ({ page, request }) => {
  const pointer = JSON.parse(readFileSync(new URL('../../../data/eod_sync/provisional_active.json', import.meta.url), 'utf8'));
  const latest = pointer.latest_provisional_trading_date;
  const snapshots: Record<string, any> = {};
  for (const scope of ['HOSE', 'ALL', 'HNX', 'UPCOM']) {
    const response = await (await request.get(`/api/market/provisional?board=${scope}`)).json();
    expect(response.status).toBe('available');
    expect(response.data.releaseId).toBe(pointer.release_id);
    expect(response.data.tradingDate).toBe(latest);
    const c = response.data.coverage;
    expect(c.advancers + c.decliners + c.unchanged).toBe(c.validCount);
    snapshots[scope] = response.data;
  }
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
  expect(provRes.data.tradingDate).toBe(latest);
  expect(provRes.data.confirmedHistoricalThrough).toBe('2026-11-17');
  expect(provRes.data.availableDates).toEqual(pointer.provisional_sessions);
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
  await expect(page.getByTestId('provisional-analytics-section')).toContainText(`Phiên: ${latest} · Phạm vi: HOSE`);
  const counts = (scope: string) => { const c = snapshots[scope].coverage; return `${c.expectedCount} / ${c.validCount} / ${c.unresolvedCount}`; };
  await expect(page.getByTestId('provisional-counts')).toContainText(counts('HOSE'));

  // Verify 7 ready indicators and 2 blocked indicators + Market Regime Official label: null
  await expect(page.getByTestId('provisional-ready-indicators').locator('> div')).toHaveCount(7);
  await expect(page.getByTestId('prov-blocked-net_breadth_ma5')).toHaveText('BLOCKED (null)');
  await expect(page.getByTestId('prov-blocked-ad_line')).toHaveText('BLOCKED (null)');
  await expect(page.getByTestId('provisional-regime-card')).toContainText('Official label: null');
  await expect(page.getByTestId('provisional-regime-status')).toHaveText('INDETERMINATE (BLOCKED)');

  // Test scope switching across ALL, HNX, UPCOM, HOSE
  const scopeGroup = page.getByRole('group', { name: 'Bộ lọc sàn Provisional' });
  await scopeGroup.getByRole('button', { name: 'ALL', exact: true }).click();
  await expect(page.getByTestId('provisional-analytics-section')).toContainText(`Phiên: ${latest} · Phạm vi: ALL`, { timeout: 60000 });
  await expect(page.getByTestId('provisional-counts')).toContainText(counts('ALL'), { timeout: 60000 });

  await page.getByRole('group', { name: 'Bộ lọc sàn Provisional' }).getByRole('button', { name: 'HNX', exact: true }).click();
  await expect(page.getByTestId('provisional-analytics-section')).toContainText(`Phiên: ${latest} · Phạm vi: HNX`, { timeout: 60000 });
  await expect(page.getByTestId('provisional-counts')).toContainText(counts('HNX'), { timeout: 60000 });

  await page.getByRole('group', { name: 'Bộ lọc sàn Provisional' }).getByRole('button', { name: 'UPCOM', exact: true }).click();
  await expect(page.getByTestId('provisional-analytics-section')).toContainText(`Phiên: ${latest} · Phạm vi: UPCOM`, { timeout: 60000 });
  await expect(page.getByTestId('provisional-counts')).toContainText(counts('UPCOM'), { timeout: 60000 });

  // Switch provisional session date to 2026-11-18
  await page.getByLabel('Phiên Sơ bộ Provisional').selectOption('2026-11-18');
  await expect(page.getByTestId('provisional-analytics-section')).toContainText('Phiên: 2026-11-18 · Phạm vi: UPCOM', { timeout: 60000 });

  // Return to HOSE & 2026-11-25 and capture full-page screenshot evidence
  await page.getByLabel('Phiên Sơ bộ Provisional').selectOption(latest);
  await page.getByRole('group', { name: 'Bộ lọc sàn Provisional' }).getByRole('button', { name: 'HOSE', exact: true }).click();
  await expect(page.getByTestId('provisional-analytics-section')).toContainText(`Phiên: ${latest} · Phạm vi: HOSE`, { timeout: 60000 });
  await page.screenshot({ path: 'test-results/provisional-analytics.png', fullPage: true });

  expect(errors).toEqual([]);
});
