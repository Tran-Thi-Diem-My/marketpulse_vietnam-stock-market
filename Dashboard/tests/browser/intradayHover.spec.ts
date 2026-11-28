import { test, expect } from '@playwright/test';
import { formatVnNumber } from '../../src/lib/financialLogic';

const time = (iso: string) => new Date(iso).toLocaleTimeString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', hour12: false });

test('intraday hover shows real recorded values, preserves gaps and fits mobile', async ({ page, request }) => {
  const catalog = (await (await request.get('/api/market/intraday')).json()).data;
  const day = catalog.availableDates.at(-1);
  expect(day).toBeTruthy();
  const snapshot = (await (await request.get(`/api/market/intraday?date=${day}`)).json()).data;
  const rows = snapshot.series as { received_at: string; event_time: string | null; index_value: number }[];
  expect(rows.length).toBeGreaterThan(1);
  const first = Date.parse(rows[0].received_at);
  const last = Date.parse(rows.at(-1)!.received_at);
  await page.goto('/');
  await page.getByRole('button', { name: 'Intraday — SSI WebSocket', exact: true }).click();
  await page.getByLabel('Phiên Intraday').selectOption(day);
  const svg = page.getByRole('img', { name: 'VN-Index theo thời điểm nhận dữ liệu SSI', exact: true });
  await expect(svg).toBeVisible({ timeout: 60000 });
  const tooltip = page.getByRole('tooltip');
  const moveTo = async (timestamp: number, touch = false) => {
    await svg.scrollIntoViewIfNeeded();
    const point = await svg.evaluate((element, x) => {
      const point = new DOMPoint(x, 145).matrixTransform((element as SVGSVGElement).getScreenCTM()!);
      return { x: point.x, y: point.y };
    }, 70 + (timestamp - first) / Math.max(1, last - first) * 890);
    if (touch) await svg.dispatchEvent('pointerdown', { clientX: point.x, clientY: point.y, pointerType: 'touch' });
    else await page.mouse.move(point.x, point.y);
  };
  for (const index of [0, Math.floor(rows.length / 2), rows.length - 1]) {
    await moveTo(Date.parse(rows[index].received_at));
    await expect(tooltip).toContainText(`${formatVnNumber(rows[index].index_value)} điểm`);
    await expect(tooltip).toContainText(time(rows[index].received_at));
    await expect(tooltip.getByText('Giờ SSI (UTC+7)', { exact: true }).locator('..')).toContainText(rows[index].event_time ? time(rows[index].event_time!) : 'Không có trong bản tin');
    await expect(page.getByTestId('intraday-hover-point')).toHaveCount(1);
  }
  await page.screenshot({ path: 'test-results/intraday-hover-desktop.png' });
  const gap = rows.findIndex((row, index) => index > 0 && Date.parse(row.received_at) - Date.parse(rows[index - 1].received_at) > 300000);
  if (gap > 0) {
    await moveTo((Date.parse(rows[gap - 1].received_at) + Date.parse(rows[gap].received_at)) / 2);
    await expect(tooltip).toContainText('Khoảng trống dữ liệu');
    await expect(tooltip).toContainText('Không có bản ghi');
    await expect(page.getByTestId('intraday-hover-point')).toHaveCount(0);
  }
  await page.getByRole('heading', { name: 'VN-Index Intraday', exact: true }).hover();
  await expect(tooltip).toHaveCount(0);
  await svg.focus();
  await page.keyboard.press('End');
  await expect(tooltip).toContainText(`${formatVnNumber(rows.at(-1)!.index_value)} điểm`);
  await page.keyboard.press('Home');
  await expect(tooltip).toContainText(`${formatVnNumber(rows[0].index_value)} điểm`);
  await page.setViewportSize({ width: 390, height: 844 });
  await moveTo(last, true);
  await svg.dispatchEvent('pointerup', { pointerType: 'touch' });
  await svg.dispatchEvent('pointerleave', { pointerType: 'touch' });
  await expect(tooltip).toContainText(`${formatVnNumber(rows.at(-1)!.index_value)} điểm`);
  const bounds = await tooltip.boundingBox();
  expect(bounds!.x).toBeGreaterThanOrEqual(0);
  expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(390);
  expect(bounds!.y).toBeGreaterThanOrEqual(0);
  expect(bounds!.y + bounds!.height).toBeLessThanOrEqual(844);
  await page.screenshot({ path: 'test-results/intraday-hover-mobile.png' });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});
