import { test } from 'node:test';
import assert from 'node:assert/strict';
import { INDICATORS, REGIMES, ARCHITECTURE_LAYERS, RETURN_POLICY, RETURN_METHOD } from '../src/lib/methodologyContent.ts';

test('methodology describes nine official indicators including population dispersion', () => {
  assert.equal(INDICATORS.length, 9);
  assert.equal(new Set(INDICATORS.map(row => row.id)).size, 9);
  assert.match(INDICATORS.find(row => row.title === 'Return Dispersion')!.formula, /ddof = 0/);
  assert.match(INDICATORS.find(row => row.title === 'Net Breadth')!.formula, /n_valid.*100/);
  assert.match(INDICATORS.find(row => row.title === 'Cumulative A\/D Line')!.formula, /n_up,t − n_down,t/);
});
test('methodology uses project return policy and actual regime priority, never the imported prototype rules', () => {
  assert.equal(RETURN_METHOD, 'current_reference_fallback');
  assert.match(RETURN_POLICY, /priceChangePercentage/);
  assert.match(RETURN_POLICY, /priceChange \/ refPrice/);
  assert.match(RETURN_POLICY, /Không dùng close\/previous_close/);
  assert.deepEqual(REGIMES.map(row => row.key), ['Narrow Rally', 'Broad Rally', 'Broad Selloff', 'Choppy', 'Quiet']);
  assert.equal(ARCHITECTURE_LAYERS.filter(row => row.id !== 'L0').length, 3);
  assert.equal(ARCHITECTURE_LAYERS.find(row => row.id === 'L0')!.layerLabel, 'Nền dữ liệu');
});
