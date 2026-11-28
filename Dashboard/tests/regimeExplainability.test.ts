import { test } from 'node:test';
import assert from 'node:assert/strict';
import { explainQuery,ExplainabilityInputError } from '../regimeExplainability.ts';
test('regime evidence validates scope and exact session before starting Python',()=>{
  for(const query of [{board:'../data'},{board:['ALL']},{date:['2026-11-17']},{date:'2026-02-31'},{date:'2026/11/17'}])assert.throws(()=>explainQuery(query),ExplainabilityInputError);
  assert.deepEqual(explainQuery({board:'ALL',date:'2026-11-17'}),{board:'ALL',date:'2026-11-17'});
});
