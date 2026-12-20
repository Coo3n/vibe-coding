import {test} from 'node:test';
import assert from 'node:assert/strict';
import {summarize} from '../scripts/observe.mjs';
test('observer uses actual error denominator and reports unknown cost',()=>{
  const r=summarize({totalRequests:10,errors:3,usage:{costUsd:null},avgLatencyMs:205,traces:[]},{errorRate:.2,costUsd:1});
  assert.equal(r.errorRate,.3);assert.equal(r.alert,true);assert.equal(r.costUsd,null);
});
test('no alert is invented for empty history',()=>{
  const r=summarize({totalRequests:0,errors:0,usage:{costUsd:0},traces:[]},{errorRate:.2,costUsd:1});
  assert.equal(r.errorRate,0);assert.equal(r.alert,false);
});
