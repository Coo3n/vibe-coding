import {request} from '/packages/client/api.js';
import {escapeHTML as e, roomSummary, barWidth} from './render.mjs';

const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const sessionId = sessionStorage.mayakSession ||= crypto.randomUUID();
const state = {spaces:[],selected:0,busy:false};
const icons = {
  grid:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  spark:'<path d="m12 2 2.8 7.2L22 12l-7.2 2.8L12 22l-2.8-7.2L2 12l7.2-2.8L12 2Z"/>',
  chart:'<path d="M3 3v18h18M7 16l4-6 4 3 6-8"/>',
  bolt:'<path d="m13 2-9 12h7l-1 8 10-12h-8l1-8Z"/>',
  layers:'<path d="m12 3 10 5-10 5L2 8l10-5ZM2 12l10 5 10-5M2 16l10 5 10-5"/>',
  clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  book:'<path d="M12 5C8 2 4 3 2 4v15c4-2 7-1 10 1 3-2 6-3 10-1V4c-4-2-7-1-10 1Zm0 0v15"/>',
  shield:'<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z"/><path d="m8 12 3 3 5-6"/>',
};
$$('[data-icon]').forEach(n => n.innerHTML=`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[n.dataset.icon]||icons.grid}</svg>`);
const pages = {
  spaces:['Пространства','Бронирование переговорных','Выберите комнату или попросите помощника подобрать подходящую.'],
  assistant:['AI-помощник','Помощник по бронированию','Поиск комнат, проверка доступности и ответы по правилам студии.'],
  monitor:['Наблюдение','Мониторинг запросов','Запросы, инструменты и ошибки текущего процесса.'],
  load:['Нагрузка и бюджет','Надёжность без лишних расходов','Проверяем кэш, очередь и ограничения на управляемом демо-прогоне.'],
  scenarios:['План команды','Подбор по размеру команды','Сравнение комнат без создания бронирований.'],
};
function route() {
  const view=location.hash.slice(1) || 'spaces', key=pages[view]?view:'spaces';
  $$('.view').forEach(n=>n.hidden=n.id!==`view-${key}`);
  $$('[data-view]').forEach(n=>{n.classList.toggle('active',n.dataset.view===key);n.setAttribute('aria-current',n.dataset.view===key?'page':'false');});
  const [name,title,subtitle]=pages[key];$('#breadcrumb').textContent=name;$('#page-title').textContent=title;$('#page-subtitle').textContent=subtitle;
  $('#ask-top').hidden=key==='assistant';
  if(key==='monitor') refreshMetrics();
  if(key==='assistant') refreshBookings();
}
window.addEventListener('hashchange',route);
$('#ask-top').onclick=()=>{location.hash='assistant';$('#chat-input').focus();};
function notice(text) { $('#notice').hidden=!text;$('#notice').className='notice';$('#notice').textContent=text; }
const rub=value=>Number(value||0).toLocaleString('ru-RU');
function thumb() {return '<svg viewBox="0 0 40 40" fill="none"><rect x="9" y="12" width="22" height="16" rx="4" fill="#c6d9cd" stroke="#719a81"/><path d="M13 8h4m6 0h4M13 32h4m6 0h4M5 17v6m30-6v6" stroke="#94b29d" stroke-width="3" stroke-linecap="round"/></svg>';}
function paintRooms() {
  const summary=roomSummary(state.spaces);
  $('#available-count').textContent=`${summary.available} из ${summary.total} свободно`;
  $('#room-count').textContent=`${summary.total} переговорные · ${summary.seats} места`;
  $('#room-list').innerHTML=state.spaces.map((r,i)=>`<button class="room-row ${i===state.selected?'active':''}" data-room="${i}"><span class="room-thumbnail">${thumb()}</span><span><strong>${e(r.name)}</strong><small>До ${e(r.capacity)} человек · ${r.available?'Свободно':'Занято'}</small></span><span class="row-price">${rub(r.price)} ₽<small>в час</small></span></button>`).join('');
  $$('[data-room]').forEach(n=>n.onclick=()=>{state.selected=Number(n.dataset.room);paintRooms();});
  const r=state.spaces[state.selected];if(!r)return;
  $('#room-detail').innerHTML=`<div class="detail-top"><h2>${e(r.name)}</h2><span class="status-text">${r.available?'Свободна':'Занята'}</span></div><p>${state.selected===0?'Для встреч, которые двигают вперёд.':state.selected===1?'Для мыслей, которым нужна тишина.':'Когда важно собраться всей командой.'}</p><div class="detail-capacity">До ${e(r.capacity)} человек <span>/</span> 3 этаж</div><div class="tags">${(r.tags||['Экран','Wi-Fi']).map(t=>`<span>${e(t)}</span>`).join('')}</div><div class="detail-price">${rub(r.price)} ₽ <small>/ час</small></div><button class="button primary" id="book-room">Подобрать время <span aria-hidden="true">↗</span></button>`;
  $('#book-room').onclick=()=>{location.hash='assistant';$('#chat-input').value=`Забронируй ${r.name} на ${Math.min(6,r.capacity)} человек завтра в 14:00`;$('#chat-input').focus();};
  paintPlan();
}
function paintPlan() {
  const rooms=state.spaces.slice(0,3);
  const windows=Array.from({length:11},(_,i)=>`<path d="M${62+i*43} 30v5" stroke="#a9c5bc" stroke-width="16"/>`).join('');
  const room=([x,y,w,h],r,i)=>{
    const active=i===state.selected, fill=active?'#e1eee7':r.available?'#f0f4ee':'#eeeae3';
    const cx=x+w/2,cy=y+h/2-5;
    const seats=Math.min(8,r.capacity);
    const chairs=Array.from({length:seats},(_,j)=>{
      const side=j%2, k=Math.floor(j/2), n=Math.ceil(seats/2), yy=cy-30+k*60/Math.max(1,n-1);
      return `<rect x="${cx+(side?36:-48)}" y="${yy-8}" width="12" height="16" rx="4" fill="${active?'#79a28b':'#c3d0c4'}" stroke="${active?'#537c64':'#a7bba9'}" stroke-width="1"/>`;
    }).join('');
    return `<g class="room-click" data-plan-room="${i}" tabindex="0" role="button" aria-label="Выбрать ${e(r.name)}"><rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${fill}" stroke="${active?'#3e795f':'#bdc9c0'}" stroke-width="${active?2:1.5}"/><rect x="${x+12}" y="${y+12}" width="${w-24}" height="3" fill="${active?'#3e795f':'#d8e2d9'}"/>${chairs}<rect x="${cx-30}" y="${cy-45}" width="60" height="90" rx="10" fill="${active?'#bed5c5':'#e0e6dc'}" stroke="${active?'#79a48a':'#c3d0bf'}"/><rect x="${cx-13}" y="${cy-2}" width="26" height="4" rx="2" fill="#a2b9a8"/><text x="${cx}" y="${y+h-35}" text-anchor="middle" fill="#304e3b" font-size="15" font-weight="600">${e(r.name)}</text><text x="${cx}" y="${y+h-17}" text-anchor="middle" fill="#607268" font-size="10">до ${e(r.capacity)} человек</text>${active?`<circle cx="${x+w-16}" cy="${y+28}" r="5" fill="#3b7c5c"/>`:''}</g>`;
  };
  $('#floorplan').innerHTML=`<svg viewBox="0 0 600 345" role="img" aria-label="Архитектурный план трёх переговорных"><rect x="28" y="23" width="544" height="294" rx="3" fill="#f8faf6" stroke="#9eafa3" stroke-width="4"/>${windows}<rect x="36" y="241" width="528" height="68" fill="#f4f3ec"/><path d="M36 240h528" stroke="#c7d0c5" stroke-width="2"/><text x="298" y="280" text-anchor="middle" fill="#8c9a8c" font-size="10" letter-spacing="3">ОБЩЕЕ ПРОСТРАНСТВО</text>${rooms.map((r,i)=>room([[38,37,170,202],[213,37,139,202],[357,37,205,202]][i],r,i)).join('')}<path d="M168 239v-30a30 30 0 0 0-30 30M321 239v-27a27 27 0 0 0-27 27M523 239v-30a30 30 0 0 0-30 30" stroke="#a7b7aa" fill="#f5f7f1" stroke-width="1.4"/><g fill="#c9ddcb"><circle cx="64" cy="281" r="14"/><circle cx="541" cy="282" r="14"/></g><g stroke="#82a98d" stroke-width="1.2"><path d="M64 293v-25m-8 8 8 5 8-8M541 293v-25m-8 8 8 5 8-8"/></g><rect x="113" y="265" width="45" height="28" rx="3" fill="#d9e3da"/><rect x="118" y="270" width="35" height="18" rx="2" fill="#c3d0c5"/><text x="299" y="335" text-anchor="middle" fill="#7b8b7e" font-size="9">Северная набережная · вход со стороны двора</text></svg>`;
  $$('[data-plan-room]').forEach(n=>{n.onclick=()=>{state.selected=Number(n.dataset.planRoom);paintRooms();};n.onkeydown=ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();n.onclick();}};});
}
$('#show-list').onclick=()=>{$('#show-list').classList.add('selected');$('#show-plan').classList.remove('selected');$('.booking-layout').hidden=true;};
$('#show-plan').onclick=()=>{$('#show-plan').classList.add('selected');$('#show-list').classList.remove('selected');$('.booking-layout').hidden=false;};
function appendMessage(role,html) {
  const n=document.createElement('div');n.className=`message ${role}`;n.innerHTML=(role==='assistant'?'<span class="message-avatar">м</span>':'')+`<div class="bubble">${html}</div>`;$('#messages').append(n);n.scrollIntoView({block:'nearest',behavior:'smooth'});return n;
}
async function sendChat(message) {
  if(state.busy||!message.trim())return;
  state.busy=true;$('#chat-submit').disabled=true;notice('');
  appendMessage('user',e(message));$('#chat-input').value='';
  const waiting=appendMessage('assistant','<div class="thinking">Проверяю пространства и условия…</div>');
  try {
    const result=await request('/api/chat',{method:'POST',body:{message,client:innerWidth<600?'mobile':'web',sessionId}});
    waiting.remove();
    const tools=(result.tools||[]).map(t=>`<div class="tool-item ${t.status==='error'?'error':''}">${e(t.detail||t.name)} <span class="quiet">${e(t.name)}</span></div>`).join('');
    const sources=(result.sources||[]).map(s=>`<div class="source"><strong>${e(s.title)}</strong><p>«${e(s.quote)}»</p></div>`).join('');
    const pending=result.pendingAction?`<div class="pending"><strong>${e(result.pendingAction.label||'Подтвердите бронирование')}</strong><p>Бронь ещё не создана. Нажмите, чтобы подтвердить действие.</p><button id="confirm-action" class="button primary">Подтвердить бронирование</button></div>`:'';
    const usage=result.usage;
    const n=appendMessage('assistant',`${tools?`<div class="tool-list">${tools}</div>`:''}<p>${e(result.answer)}</p>${sources}${pending}${usage?`<div class="usage">${e(result.mode==='live'?'Модель API':'Демо-провайдер')} · ${Number(usage.inputTokens||0)+Number(usage.outputTokens||0)} токенов · ${result.mode==='demo'?'без платного вызова':`$${Number(usage.costUsd||0).toFixed(5)}`}</div>`:''}`);
    const confirm=n.querySelector('#confirm-action');if(confirm)confirm.onclick=()=>confirmBooking(result.pendingAction.id,confirm);
  } catch(err){waiting.remove();appendMessage('assistant',`<p>Не удалось выполнить запрос: ${e(err.message)}. Можно попробовать ещё раз.</p>`);}
  finally{state.busy=false;$('#chat-submit').disabled=false;}
}
async function confirmBooking(id,button) {
  button.disabled=true;
  try {
    const result=await request('/api/confirm',{method:'POST',body:{actionId:id,sessionId}});
    button.textContent='Бронирование подтверждено';
    appendMessage('assistant',`<div class="tool-item">Бронь создана после вашего подтверждения</div><p>${e(result.answer)}</p>`);
    refreshBookings();await loadSpaces();
  }catch(err){button.disabled=false;notice(err.message);}
}
$('#chat-form').onsubmit=ev=>{ev.preventDefault();sendChat($('#chat-input').value);};
$('#chat-input').onkeydown=ev=>{if(ev.key==='Enter'&&!ev.shiftKey){ev.preventDefault();$('#chat-form').requestSubmit();}};
$$('[data-prompt]').forEach(n=>n.onclick=()=>sendChat(n.dataset.prompt));
async function refreshBookings(){
  try{const data=await request('/api/bookings');$('#bookings').innerHTML=data.bookings.length?data.bookings.slice(-3).map(b=>`<p><strong>${e(b.spaceName||b.name||b.spaceId)}</strong><br>${e(b.time||b.date||'Завтра, 14:00')} · подтверждено</p>`).join(''):'Пока нет подтверждённых броней.';}catch{}
}
function metric(label,value,note){return `<div class="metric"><small>${e(label)}</small><strong>${e(value)}</strong><span>${e(note)}</span></div>`;}
async function refreshMetrics() {
  try {
    const m=await request('/api/metrics');window.mayakMetrics=m;
    const traces=m.traces||m.requests||[], arr=Array.isArray(traces)?traces:[], summary=m.summary||m;
    const count=Number(summary.totalRequests??summary.requests??arr.length)||arr.length;
    const errors=Number(summary.errors??arr.filter(t=>t.error||t.status==='error').length)||0;
    const tokens=Number(summary.totalTokens??summary.tokens??(summary.usage?Number(summary.usage.inputTokens||0)+Number(summary.usage.outputTokens||0):arr.reduce((s,t)=>s+Number(t.inputTokens||t.usage?.inputTokens||0)+Number(t.outputTokens||t.usage?.outputTokens||0),0)))||0;
    const avg=Number(summary.averageLatencyMs??summary.avgLatencyMs??summary.avgDurationMs??(arr.length?arr.reduce((s,t)=>s+Number(t.durationMs||t.latencyMs||0),0)/arr.length:0))||0;
    $('#metrics-strip').innerHTML=metric('Выполнено запросов',count,'С момента запуска API')+metric('Использовано токенов',rub(tokens),'Учёт демо-провайдера')+metric('Среднее время',`${Math.round(avg)} мс`,'Из выполненных запросов')+metric('Ошибки',errors,`${count?Math.round(errors/count*100):0}% от запросов`);
    const recent=arr.slice(-12),max=Math.max(1,...recent.map(t=>t.durationMs||t.latencyMs||0));
    $('#trace-chart').classList.toggle('empty',!recent.length);
    $('#trace-chart').innerHTML=recent.length?recent.map(t=>`<div class="trace-bar ${t.error||t.status==='error'?'error':''}" style="height:${barWidth(t.durationMs||t.latencyMs||1,max)*.85}%"><span>${Math.round(t.durationMs||t.latencyMs||0)} мс</span></div>`).join(''):'Пока нет запросов. Начните разговор с помощником.';
    $('#trace-rows').innerHTML=arr.slice(-6).reverse().map(t=>`<tr><td title="${e(t.message||t.prompt||t.id||'')}">${e((t.message||t.prompt||t.id||'Запрос').slice(0,40))}</td><td>${e(t.model||'demo')}</td><td class="num">${Number(t.inputTokens||t.usage?.inputTokens||0)+Number(t.outputTokens||t.usage?.outputTokens||0)}</td><td class="num">${Math.round(t.durationMs||t.latencyMs||0)} мс</td><td><span class="status-text">${t.error||t.status==='error'?'Ошибка':t.cached||t.cacheHit?'Кэш':'Завершён'}</span></td></tr>`).join('')||'<tr><td colspan="5">Нет запросов в текущем процессе.</td></tr>';
  }catch(err){notice(`Метрики недоступны: ${err.message}`);}
}
$('#refresh-metrics').onclick=refreshMetrics;
$('#observe').onclick=async()=>{
  const b=$('#observe');b.disabled=true;$('#observer-answer').textContent='Читаю метрики и события…';
  try {const r=await request('/api/observe',{method:'POST',body:{}});$('#observer-answer').textContent=r.answer||r.summary||JSON.stringify(r);await refreshMetrics();}
  catch(err){$('#observer-answer').textContent=err.message;}finally{b.disabled=false;}
};
$('#run-load').onclick=async()=>{
  const b=$('#run-load');b.disabled=true;b.textContent='Выполняем запросы…';$('#load-result').textContent='Сравниваем два режима на одинаковых запросах к демо-провайдеру.';
  try {
    const r=await request('/api/loadtest',{method:'POST',body:{count:12}});
    window.mayakLoadResult=r;
    const before=r.before||r.baseline||{},after=r.after||r.optimized||{};
    const beforeCalls=Number(before.providerCalls??before.modelCalls??before.calls??before.requests??0),afterCalls=Number(after.providerCalls??after.modelCalls??after.calls??after.requests??0);
    $('#before-calls').innerHTML=`${beforeCalls} <small>вызовов модели</small>`;$('#after-calls').innerHTML=`${afterCalls} <small>вызовов модели</small>`;
    const n=Number(r.requests||12);
    $('#before-bars').innerHTML=Array.from({length:n},()=>'<span style="height:80%"></span>').join('');
    $('#after-bars').classList.add('optimized');$('#after-bars').innerHTML=Array.from({length:n},(_,i)=>`<span style="height:${i<afterCalls?80:8}%"></span>`).join('');
    $('#before-note').textContent=`${beforeCalls} обращений к провайдеру · ошибки: ${before.errors||0}`;
    $('#after-note').textContent=`Кэш: ${after.cacheHits??Math.max(0,beforeCalls-afterCalls)} повторов · ошибки: ${after.errors||0}`;
    $('#load-result').textContent=`Демо-прогон завершён. Вызовов провайдера: ${beforeCalls} → ${afterCalls}. Реальная стоимость модели не измерялась; демо-провайдер бесплатный.`;
  }catch(err){$('#load-result').textContent=`Проверка завершилась ошибкой: ${err.message}`;}finally{b.disabled=false;b.textContent='Запустить сравнение ↗';}
};
$('#team-size').oninput=()=>$('#team-value').textContent=$('#team-size').value;
$('#run-replay').onclick=async()=>{
  const b=$('#run-replay');b.disabled=true;b.textContent='Сравниваем пространства…';
  try {
    const teamSize=Number($('#team-size').value),r=await request('/api/replay',{method:'POST',body:{teamSize}});
    window.mayakReplay=r;
    const options=r.options||r.recommendations||r.spaces||[];
    $('#scenario-output').innerHTML=`<div class="scenario-lead">Команда из ${teamSize} человек. ${e(r.answer||r.summary||'Проверили вместимость и стоимость доступных пространств.')}</div>${options.map(o=>{
      const room=o.space||o;return `<div class="scenario-room"><div><h3>${e(room.name||o.spaceName)}</h3><p>${e(o.reason||`Вместимость: ${room.capacity} человек`)}</p></div><div class="scenario-score">${room.price?rub(room.price)+' ₽':e(o.score??'—')}<small>${room.price?'в час':'соответствие'}</small></div></div>`;
    }).join('')||'<p class="quiet" style="margin-top:24px">Подходящих комнат нет. Попробуйте уменьшить размер команды.</p>'}<p class="quiet" style="margin-top:22px">Сценарий рассчитан без создания брони.</p>`;
  }catch(err){notice(err.message);}finally{b.disabled=false;b.textContent='Сравнить варианты';}
};
async function loadSpaces(){const data=await request('/api/spaces');state.spaces=data.spaces;state.selected=Math.min(state.selected,Math.max(0,data.spaces.length-1));paintRooms();}
async function boot(){
  route();
  try{await loadSpaces();const h=await request('/api/health');$('#api-state').innerHTML='<i></i>API подключён · '+e(h.mode==='live'?'Модель API':'Демо-провайдер');}
  catch(err){notice(`API недоступен: ${err.message}. Запустите npm start.`);$('#api-state').textContent='API недоступен';}
}
boot();
