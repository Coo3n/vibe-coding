import {pathToFileURL} from 'node:url';
export function summarize(metrics,thresholds={errorRate:.2,costUsd:1}) {
  const count=Number(metrics.totalRequests||0),errors=Number(metrics.errors||0);
  const errorRate=count?errors/count:0,costUsd=metrics.usage?.costUsd??null;
  return {timestamp:new Date().toISOString(),mode:metrics.mode||'demo',requests:count,errors,errorRate,
    costUsd,averageLatencyMs:metrics.avgLatencyMs||0,
    slowest:(metrics.traces||[]).toSorted((a,b)=>b.durationMs-a.durationMs).slice(0,3).map(t=>({id:t.id,durationMs:t.durationMs,status:t.status})),
    alert:errorRate>thresholds.errorRate||(costUsd!==null&&costUsd>thresholds.costUsd)};
}
async function once(){
  const base=process.env.MAYAK_URL||'http://localhost:8131';
  const r=await fetch(`${base}/api/metrics`,{signal:AbortSignal.timeout(5000)});
  if(!r.ok)throw new Error(`Metrics HTTP ${r.status}`);
  const summary=summarize(await r.json(),{errorRate:Number(process.env.ALERT_ERROR_RATE||.2),costUsd:Number(process.env.ALERT_COST_USD||1)});
  console.log(JSON.stringify(summary,null,2));
  // Webhook is a server-side opt-in; demo sends nothing by default.
  if(process.env.WEBHOOK_URL){
    const url=new URL(process.env.WEBHOOK_URL);
    if(url.protocol!=='https:')throw new Error('Webhook requires HTTPS');
    const sent=await fetch(url,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(summary),signal:AbortSignal.timeout(5000)});
    if(!sent.ok)throw new Error(`Webhook HTTP ${sent.status}`);
  }
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  try{
    await once();
    if(process.argv.includes('--watch'))setInterval(()=>once().catch(e=>console.error(e.message)),60000);
  }catch(e){console.error(e.message);process.exitCode=1;}
}
