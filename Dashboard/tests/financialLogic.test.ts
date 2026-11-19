import { test } from 'node:test';
import assert from 'node:assert/strict';
import { classifyMarketRegime, computeMovingAverage, getTopMovers, REGIME_META } from '../src/lib/financialLogic.ts';
import type { StockQuoteItem } from '../src/types/market.ts';

test('UI never invents a regime from index/breadth thresholds', () => {
  assert.equal(classifyMarketRegime(5, 90), 'Unclassified');
  assert.equal(classifyMarketRegime(0, 0), 'Unclassified');
  assert.ok(REGIME_META.Choppy && REGIME_META.Quiet);
  assert.equal(REGIME_META.Unclassified.label, 'UNCLASSIFIED');
});
test('MA20 requires twenty complete observations', () => {
  const ma = computeMovingAverage(Array.from({ length: 21 }, (_, i) => i + 1));
  assert.ok(ma.slice(0, 19).every(v => v === null));
  assert.equal(ma[19], 10.5);
  assert.equal(ma[20], 11.5);
});
test('unknown returns never become top gainers or losers', () => {
  const rows = [{ symbol: 'UNKNOWN', changePercent: null }, { symbol: 'UP', changePercent: 2 },
    { symbol: 'DOWN', changePercent: -1 }] as StockQuoteItem[];
  assert.deepEqual(getTopMovers(rows, 'gainers').map(s => s.symbol), ['UP']);
  assert.deepEqual(getTopMovers(rows, 'losers').map(s => s.symbol), ['DOWN']);
});
