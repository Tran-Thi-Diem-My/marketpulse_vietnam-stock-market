import { expect, test, type Locator } from '@playwright/test';
import { cumulativeSectorSeries, sectorValueSeries, shareSeries } from '../../src/lib/sectorAnalytics';
import { formatSignedPercent, formatVnNumber } from '../../src/lib/financialLogic';
import type { MarketOverviewPayload } from '../../src/types/market';

// Use the SVG transform so the checks also cover charts with aspect-ratio padding.
async function hoverPoint(svg: Locator, x: number, y: number) {
  await svg.scrollIntoViewIfNeeded();
  const point = await svg.evaluate((el, p) => {
    const matrix = (el as SVGSVGElement).getScreenCTM()!;
    const screen = new DOMPoint(p.x, p.y).matrixTransform(matrix);
    return { x: screen.x, y: screen.y };
  }, { x, y });
  await svg.page().mouse.move(point.x, point.y);
}

test('sector charts show exact hovered session values and preserve sector selection', async ({ page, request }) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const payload = (await (await request.get('/api/market/overview?board=HOSE')).json()).data as MarketOverviewPayload;
  const history = payload.sectorHistory ?? [];
  await page.goto('/');
  await page.getByRole('button', { name: 'Ngành & Dòng tiền', exact: true }).click();
  const charts = page.getByTestId('sector-time-chart');
  await expect(charts).toHaveCount(4, { timeout: 90000 });
  const tooltip = page.getByRole('tooltip');
  const performance = cumulativeSectorSeries(history, 20);
  const perfSvg = charts.nth(2).locator('svg');
  for (const i of [0, Math.floor(performance.dates.length / 2), performance.dates.length - 1]) {
    await hoverPoint(perfSvg, 44 + i / (performance.dates.length - 1) * 502, 100);
    await expect(tooltip).toContainText(performance.dates[i]);
    await expect(tooltip).toContainText(formatSignedPercent(performance.series[0].values[i], 2));
  }

  const shares = shareSeries(history, 20);
  const polygons = await charts.nth(0).locator('polygon').evaluateAll((els) => els.map((el) => el.getAttribute('points')));
  for (const i of [0, Math.floor(shares.dates.length / 2), shares.dates.length - 1]) {
    await hoverPoint(charts.nth(0).locator('svg'), 36 + i / (shares.dates.length - 1) * 472, 80);
    await expect(tooltip).toContainText(shares.dates[i]);
    const top = [...shares.series].sort((a, b) => (b.values.at(-1) ?? 0) - (a.values.at(-1) ?? 0))[0];
    await expect(tooltip).toContainText(`${formatVnNumber(top.values[i], 2)}%`);
  }
  expect(await charts.nth(0).locator('polygon').evaluateAll((els) => els.map((el) => el.getAttribute('points')))).toEqual(polygons);

  const trading = payload.charts.marketTradingValue.slice(-20);
  await hoverPoint(charts.nth(1).locator('svg'), 42 + 0.5 / trading.length * 444, 80);
  await expect(tooltip).toContainText(trading[0].date);
  await expect(tooltip).toContainText(`${formatVnNumber(trading[0].tradingValueBillion, 2)} tỷ đồng`);
  await expect(tooltip).toContainText('Tỷ trọng GTGD nhóm tăng');

  const sector = await page.getByLabel('Lọc ngành ICB cũ').locator('option').nth(1).getAttribute('value');
  await page.getByLabel('Lọc ngành ICB cũ').selectOption(sector!);
  const liquidity = sectorValueSeries(history, sector!, 20);
  await hoverPoint(charts.nth(3).locator('svg'), 44 + 0.5 / liquidity.length * 464, 80);
  await expect(tooltip).toContainText(liquidity[0].date);
  await expect(tooltip).toContainText('MA20 GTGD');
  await expect(tooltip).toContainText(`${formatVnNumber(liquidity[0].valueBillion, 2)} tỷ đồng`);

  for (const heading of ['Bản đồ nhiệt ngành (GTGD & EW Return)', 'Thay đổi tỷ trọng GTGD theo ngành', 'Tỷ trọng GTGD theo ngành']) {
    const card = page.locator('section').filter({ has: page.getByRole('heading', { name: heading, exact: true }) });
    const target = card.locator('[data-sector]').first();
    if (heading === 'Tỷ trọng GTGD theo ngành') {
      // Hover the arc itself; the circle's bounding-box center is the donut hole.
      const dash = Number((await target.getAttribute('stroke-dasharray'))!.split(' ')[0]);
      const angle = -Math.PI / 2 + dash / (2 * 52);
      await hoverPoint(card.locator('svg[viewBox="0 0 140 140"]'), 70 + 52 * Math.cos(angle), 70 + 52 * Math.sin(angle));
    } else {
      await target.hover();
    }
    await expect(tooltip).toContainText(await target.getAttribute('data-sector') as string);
    await expect(tooltip).toContainText('GTGD khớp lệnh');
    await expect(tooltip).toContainText('Coverage khối ngoại');
    if (heading.startsWith('Bản đồ')) {
      const selected = await target.getAttribute('data-sector');
      await page.getByLabel('Lọc ngành ICB cũ').selectOption('');
      await target.click();
      await expect(page.getByLabel('Lọc ngành ICB cũ')).toHaveValue(selected!);
    }
  }
  await page.mouse.move(0, 0);
  await expect(tooltip).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await hoverPoint(charts.nth(2).locator('svg'), 546, 100);
  await expect(tooltip).toBeVisible();
  const bounds = await tooltip.boundingBox();
  expect(bounds!.x).toBeGreaterThanOrEqual(0);
  expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(390);
  expect(bounds!.y + bounds!.height).toBeLessThanOrEqual(844);
  await page.screenshot({ path: 'test-results/sector-tooltip-mobile.png' });
  expect(errors).toEqual([]);
});
