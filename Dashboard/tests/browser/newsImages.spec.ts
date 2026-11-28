import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';

test('article images load with skeleton, fixed media, lazy loading and isolated 403 fallback', async ({ page, request }) => {
  const latest = await (await request.get('/api/market/news')).json();
  const day = latest.metadata.availableDates[0];
  expect(day).toBeTruthy();
  const real = await (await request.get(`/api/market/news?date=${day}`)).json();
  const base = real.data[0];
  expect(base).toBeTruthy();
  const items = [
    { ...base, id: 'test-image-a', title: 'Fixture: valid image', imageStatus: 'VALID', imageSource: 'RSS', imageUrl: 'https://cafefcdn.com/fixtures-news-valid.jpg' },
    { ...base, id: 'test-image-b', title: 'Fixture: forbidden image', imageStatus: 'VALID', imageSource: 'RSS', imageUrl: 'https://cafefcdn.com/fixtures-news-forbidden.jpg' },
  ];
  await page.route('**/api/market/news*', route => route.fulfill({ json: { ...real, data: items } }));
  let release!: () => void;
  const ready = new Promise<void>(resolve => { release = resolve; });
  const image = fs.readFileSync(fileURLToPath(new URL('../fixtures/news-image.png', import.meta.url)));
  await page.route('https://cafefcdn.com/fixtures-news-valid.jpg', async route => {
    await ready;
    await route.fulfill({ status: 200, contentType: 'image/png', body: image });
  });
  await page.route('https://cafefcdn.com/fixtures-news-forbidden.jpg', route => route.fulfill({ status: 403, body: 'Forbidden' }));
  await page.goto('/');
  await page.getByRole('button', { name: 'Tin tức', exact: true }).click();
  const cards = page.getByTestId('rss-news-card');
  const first = cards.filter({ hasText: items[0].title });
  const second = cards.filter({ hasText: items[1].title });
  await expect(first.getByTestId('news-image-skeleton')).toBeVisible();
  const before = await first.getByTestId('news-media').boundingBox();
  release();
  await expect(first.locator('img')).toHaveCSS('opacity', '1');
  await expect(first.locator('img')).toHaveAttribute('loading', 'eager');
  await expect(first.locator('img')).toHaveAttribute('alt', /Fixture: valid image/);
  await expect(first.getByRole('link').first()).toHaveAttribute('href', base.url);
  await expect(first.getByRole('link').first()).toHaveAttribute('target', '_blank');
  const after = await first.getByTestId('news-media').boundingBox();
  expect(after!.height).toBeCloseTo(before!.height, 1);
  await second.scrollIntoViewIfNeeded();
  await expect(second.locator('img')).toHaveCount(0);
  await expect(second.getByRole('img', { name: /Ảnh minh họa chủ đề/ })).toBeVisible();
  await first.getByRole('button', { name: 'Xem trích đoạn', exact: true }).click();
  await expect(page.getByRole('dialog').locator('img')).toHaveAttribute('src', items[0].imageUrl);
  await page.getByRole('button', { name: 'Đóng tin RSS', exact: true }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});
