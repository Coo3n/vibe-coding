export function escapeHTML(value) {
  return String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
export function roomSummary(rooms) {
  return {total:rooms.length,available:rooms.filter(r=>r.available).length,seats:rooms.reduce((sum,r)=>sum+Number(r.capacity || 0),0)};
}
export function barWidth(value,max) {
  return max > 0 ? Math.max(0,Math.min(100,value/max*100)) : 0;
}
