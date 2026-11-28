import assert from 'node:assert/strict';
import test from 'node:test';
import { INTRADAY_GAP_MS, selectIntradayPoint } from '../src/lib/intradayChart.ts';

test('intraday hover selects by receive time rather than uniformly spaced row numbers', () => {
  assert.deepEqual(selectIntradayPoint([0, 1000, 140000], 1200), { index: 1 });
  assert.deepEqual(selectIntradayPoint([0, 1000, 140000], 139900), { index: 2 });
  assert.deepEqual(selectIntradayPoint([0, 1000], 500), { index: 0 });
});

test('intraday hover distinguishes a missing interval from a known boundary observation', () => {
  assert.deepEqual(selectIntradayPoint([0, INTRADAY_GAP_MS + 10000], 150000), { gap: [0, 1] });
  assert.deepEqual(selectIntradayPoint([0, INTRADAY_GAP_MS], 150000), { index: 0 });
  const end = 1800000000000;
  assert.deepEqual(selectIntradayPoint([end - 3600000, end], end - 0.1), { index: 1 });
});

test('intraday hover uses the last actual observation at a repeated receive timestamp', () => {
  assert.deepEqual(selectIntradayPoint([0, 1000, 1000, 2000], 1000), { index: 2 });
  assert.deepEqual(selectIntradayPoint([1000, 1000], 1000), { index: 1 });
});

test('intraday hover handles empty and single-point sessions without invalid indices', () => {
  assert.equal(selectIntradayPoint([], 1000), null);
  assert.equal(selectIntradayPoint([1000], NaN), null);
  assert.deepEqual(selectIntradayPoint([1000], 0), { index: 0 });
  assert.deepEqual(selectIntradayPoint([1000], 2000), { index: 0 });
});
