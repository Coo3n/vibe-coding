import {test} from 'node:test';
import assert from 'node:assert/strict';
import {escapeHTML, roomSummary, barWidth} from '../apps/web/render.mjs';

test('model and room text cannot inject markup', () => {
  assert.equal(escapeHTML('<img src=x onerror="bad"> &'), '&lt;img src=x onerror=&quot;bad&quot;&gt; &amp;');
});
test('availability totals are computed from rooms, including empty inventory', () => {
  assert.deepEqual(roomSummary([{capacity:4,available:true},{capacity:8,available:false}]), {total:2,available:1,seats:12});
  assert.deepEqual(roomSummary([]), {total:0,available:0,seats:0});
});
test('chart widths reflect zero and never overflow', () => {
  assert.equal(barWidth(0,100),0);
  assert.equal(barWidth(25,100),25);
  assert.equal(barWidth(120,100),100);
  assert.equal(barWidth(10,0),0);
});
