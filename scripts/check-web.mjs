import {createRequire} from 'node:module';
import {readdir,mkdir} from 'node:fs/promises';
import {homedir} from 'node:os';
import assert from 'node:assert/strict';
const require=createRequire(import.meta.url);
let playwright;
for(const dir of await readdir(`${homedir()}/.npm/_npx`).catch(()=>[])){
  try{playwright=require(`${homedir()}/.npm/_npx/${dir}/node_modules/playwright`);break;}catch{}
}
if(!playwright)throw new Error('Install Playwright or use the existing local recorder environment.');
const browser=await playwright.chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
const errors=[];
await mkdir('results/checks',{recursive:true});
try{
  const page=await browser.newPage({viewport:{width:1440,height:900}});
  page.on('pageerror',err=>errors.push(err.message));
  await page.goto('http://localhost:8131');
  await page.locator('.room-row').first().waitFor();
  assert.equal(await page.locator('.room-row').count(),3);
  for(const width of [1440,768,390]){
    await page.setViewportSize({width,height:900});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'horizontal overflow at '+width);
    await page.screenshot({path:`results/checks/spaces-${width}.png`});
  }
  await page.setViewportSize({width:1440,height:900});
  await page.locator('[data-view="assistant"]').click();
  await page.locator('#chat-input').fill('Забронируй переговорную на 6 человек завтра в 16:00');
  await page.locator('#chat-submit').click();
  await page.locator('#confirm-action').waitFor();
  assert.equal(await page.locator('.tool-item').count(),2);
  await page.locator('#confirm-action').click();
  await page.getByText('Бронирование подтверждено',{exact:true}).waitFor();
  await page.screenshot({path:'results/checks/assistant-1440.png'});
  await page.locator('[data-view="monitor"]').click();
  await page.locator('#observe').click();
  await page.waitForFunction(()=>document.querySelector('#observer-answer').textContent.includes('За время работы'));
  await page.screenshot({path:'results/checks/monitor-1440.png'});
  await page.locator('[data-view="load"]').click();
  await page.locator('#run-load').click();
  await page.waitForFunction(()=>document.querySelector('#load-result').textContent.includes('завершён'));
  assert.match(await page.locator('#load-result').textContent(),/12 → 2/);
  await page.screenshot({path:'results/checks/load-1440.png'});
  await page.locator('[data-view="scenarios"]').click();
  await page.locator('#run-replay').click();
  await page.locator('.scenario-room').first().waitFor();
  await page.screenshot({path:'results/checks/scenarios-1440.png'});
  assert.deepEqual(errors,[]);
  console.log('PASS: desktop/tablet/mobile layouts, booking confirmation, actual metrics, 12→2 cache calls, room comparison; no browser exceptions.');
}finally{await browser.close();}
