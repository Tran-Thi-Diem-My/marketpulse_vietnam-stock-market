import assert from 'node:assert/strict';
import test from 'node:test';
import { chartBounds, linePath, rangeWindow, technicalCsv } from '../src/lib/technicalChart.ts';
import { technicalQuery, TechnicalInputError } from '../technicalData.ts';
import type { TechnicalBar } from '../src/types/technical.ts';

const bar = (date: string, close: number | null) => ({ date, close, valid: close !== null, reason: close == null ? 'MISSING_SESSION' : null } as TechnicalBar);

test('indicator paths do not connect across missing prices', () => {
  const result = linePath([bar('2026-01-01', 10), bar('2026-01-02', null), bar('2026-01-05', 12)], 'close', i => i * 10, v => v);
  assert.match(result, /M0.00,10.00\s+M20.00,12.00/);
  assert.doesNotMatch(result, /L/);
});

test('bounds remain finite for empty/constant data and include zero for MACD', () => {
  assert.deepEqual(chartBounds([null]), [0, 1]);
  const [low, high] = chartBounds([100, 100]);
  assert.ok(low < 100 && high > 100);
  assert.ok(chartBounds([3, 8], true)[0] < 0);
});

test('calendar zoom keeps precomputed indicator values and export preserves unknowns', () => {
  const data = [bar('2026-02-28', 10), bar('2026-03-31', 12)];
  assert.deepEqual(rangeWindow(data, 1), [0, 2]);
  assert.deepEqual(rangeWindow(data, null), [0, 2]);
  const csv = technicalCsv([bar('2026-02-28', null)]);
  assert.ok(csv.startsWith('\uFEFFdate,valid,reason'));
  assert.ok(csv.includes('"MISSING_SESSION"'));
  assert.ok(!csv.includes('NaN') && !csv.includes('undefined'));
});

test('API validates paths, dates, timeframe, array parameters before spawning Python', () => {
  for (const q of [{ symbol: '../FPT' }, { symbol: ['FPT'] }, { board: 'ALL' }, { timeframe: '1m' }, { date: '2026-02-31' }, { dataset: '../../data' }, { dataset: ['preview'] }]) {
    assert.throws(() => technicalQuery(q), TechnicalInputError);
  }
  assert.equal(technicalQuery({ symbol: 'FPT', board: 'HOSE', date: '2026-11-17' }).date, '2026-11-17');
  assert.equal(technicalQuery({ dataset: 'preview' }).dataset, 'preview');
  assert.equal(technicalQuery({}).dataset, 'confirmed');
});
