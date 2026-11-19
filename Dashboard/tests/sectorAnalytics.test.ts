import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  buildSectorNarrative,
  classifyConsensus,
  compoundReturns,
  computeSectorPeriodStats,
  cumulativeSectorSeries,
  marketPeriodTotals,
  rankSectors,
  sectorStockBreakdown,
  squarify,
} from '../src/lib/sectorAnalytics.ts';
import type { MarketChartsCollection, SectorHistoryPoint, StockQuoteItem } from '../src/types/market.ts';

function row(date: string, sector: string, ew: number | null, value: number | null, up: number, down: number,
  breadth: [number, number, number] = [3, 1, 1]): SectorHistoryPoint {
  return {
    date, sector, ewReturnPct: ew, medianReturnPct: ew, stockCount: 5,
    advancers: breadth[0], decliners: breadth[1], unchanged: breadth[2], unknownReturns: 0,
    tradingValueBillion: value, observedTradingValueBillion: value, turnoverSharePct: null,
    upValueBillion: up, downValueBillion: down,
    foreignNetBillion: null, observedForeignNetBillion: null, foreignCoveragePct: null,
  };
}

const dates = Array.from({ length: 25 }, (_, i) => `2026-10-${String(i + 1).padStart(2, '0')}`);
const history: SectorHistoryPoint[] = dates.flatMap((date) => [
  row(date, 'Tài chính', 1, 60, 40, 10),
  row(date, 'Công nghiệp', -1, 40, 5, 30, [1, 3, 1]),
]);

test('period return compounds daily EW returns and stays null on a gap', () => {
  assert.ok(Math.abs(compoundReturns([1, 1])! - 2.01) < 1e-9);
  assert.equal(compoundReturns([1, null]), null);
  const week = computeSectorPeriodStats(history, 'week');
  const fin = week.find((s) => s.sector === 'Tài chính')!;
  assert.ok(Math.abs(fin.returnPct! - (1.01 ** 5 - 1) * 100) < 1e-9);
  assert.equal(fin.tradingValueBillion, 300);
  assert.ok(Math.abs(fin.sharePct! - 60) < 1e-9);
  assert.ok(Math.abs(fin.shareChangePp!) < 1e-9);
  const gappy = history.map((r) => (r.date === dates[24] && r.sector === 'Tài chính' ? { ...r, ewReturnPct: null } : r));
  assert.equal(computeSectorPeriodStats(gappy, 'week').find((s) => s.sector === 'Tài chính')!.returnPct, null);
});

test('missing sector value removes complete totals and shares instead of zero-filling', () => {
  const missing = history.map((r) => (r.date === dates[24] && r.sector === 'Công nghiệp' ? { ...r, tradingValueBillion: null } : r));
  const day = computeSectorPeriodStats(missing, 'day');
  assert.equal(day.find((s) => s.sector === 'Công nghiệp')!.tradingValueBillion, null);
  assert.equal(day.find((s) => s.sector === 'Tài chính')!.sharePct, null);
});

test('consensus requires price, breadth and up-value share to agree', () => {
  assert.equal(classifyConsensus(1, 20, 60), 'up');
  assert.equal(classifyConsensus(-1, -20, 30), 'down');
  assert.equal(classifyConsensus(1, -20, 60), 'mixed');
  assert.equal(classifyConsensus(null, 20, 60), 'unknown');
  const day = computeSectorPeriodStats(history, 'day');
  assert.equal(day.find((s) => s.sector === 'Tài chính')!.consensus, 'up');
  assert.equal(day.find((s) => s.sector === 'Công nghiệp')!.consensus, 'down');
});

test('rankings only list positive leaders and negative laggards', () => {
  const day = computeSectorPeriodStats(history, 'day');
  assert.deepEqual(rankSectors(day, 'top').map((s) => s.sector), ['Tài chính']);
  assert.deepEqual(rankSectors(day, 'bottom').map((s) => s.sector), ['Công nghiệp']);
});

test('cumulative series breaks on a missing session', () => {
  const gappy = history.map((r) => (r.date === dates[23] && r.sector === 'Tài chính' ? { ...r, ewReturnPct: null } : r));
  const { series } = cumulativeSectorSeries(gappy, 3);
  const fin = series.find((s) => s.sector === 'Tài chính')!;
  assert.equal(fin.values[1], null);
  assert.ok(Math.abs(fin.values[2]! - (1.01 ** 2 - 1) * 100) < 1e-9);
});

test('market totals compare with the preceding equal window', () => {
  const charts = {
    marketTradingValue: dates.map((date, i) => ({ date, tradingValueBillion: i < 20 ? 100 : 150, ma20Billion: null })),
    upDownTradingValue: dates.map((date) => ({ date, upValueBillion: 60, downValueBillion: 30 })),
  } as unknown as MarketChartsCollection;
  const totals = marketPeriodTotals(charts, 'week');
  assert.equal(totals.totalValueBillion, 750);
  assert.equal(totals.previousTotalValueBillion, 500);
  assert.ok(Math.abs(totals.totalChangePct! - 50) < 1e-9);
  assert.equal(totals.upValueBillion, 300);
  assert.ok(Math.abs(totals.upSharePct! - 40) < 1e-9);
});

test('stock breakdown contribution uses valid returns only', () => {
  const stocks = [
    { symbol: 'AAA', sector: 'Tài chính', changePercent: 2, tradingValueBillion: 30 },
    { symbol: 'BBB', sector: 'Tài chính', changePercent: null, tradingValueBillion: 10 },
    { symbol: 'CCC', sector: 'Công nghiệp', changePercent: -1, tradingValueBillion: 5 },
  ] as StockQuoteItem[];
  const rows = sectorStockBreakdown(stocks, 'Tài chính');
  assert.equal(rows.length, 2);
  assert.equal(rows[0].ewContributionPp, 2);
  assert.equal(rows[1].ewContributionPp, null);
  assert.equal(rows[0].sectorValueSharePct, 75);
});

test('narrative is descriptive and never claims net inflow', () => {
  const text = buildSectorNarrative(computeSectorPeriodStats(history, 'day'), 'day').join(' ');
  assert.match(text, /Tài chính dẫn đầu/);
  assert.doesNotMatch(text, /dòng tiền (vào|ra)|tiền ròng/i);
});

test('squarify preserves total area', () => {
  const rects = squarify([{ item: 'a', weight: 6 }, { item: 'b', weight: 3 }, { item: 'c', weight: 1 }, { item: 'd', weight: 0 }], 100, 50);
  assert.equal(rects.length, 3);
  const area = rects.reduce((a, r) => a + r.w * r.h, 0);
  assert.ok(Math.abs(area - 5000) < 1e-6);
  assert.ok(rects.every((r) => r.x >= -1e-9 && r.y >= -1e-9 && r.x + r.w <= 100 + 1e-6 && r.y + r.h <= 50 + 1e-6));
});
