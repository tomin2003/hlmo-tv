// Optional real-browser fixture: CHROMIUM=/usr/bin/chromium node tests/pointer-cursor.cjs
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'../config/includes.chroot/opt/hlmo-tv/static/pointer-cursor.js'),'utf8');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM||undefined,args:['--no-sandbox']});
 try{
  const page=await browser.newPage({viewport:{width:1366,height:768}});
  await page.setContent('<button style="width:160px;height:80px" onclick="window.clicked=(window.clicked||0)+1">Target</button><div style="height:200vh"></div>');
  await page.evaluate('window.__hlmoSoftwareCursor=true;'+src);
  const cursor=page.locator('[data-hlmo-cursor]');
  assert.equal(await cursor.count(),0);
  await page.mouse.move(60,40);
  await cursor.waitFor({state:'visible'});
  assert.equal(await cursor.evaluate(e=>getComputedStyle(e).pointerEvents),'none');
  // A later top-layer popover must not paint over an already visible cursor.
  await page.evaluate(()=>{
    const dialog=document.createElement('div');dialog.id='test-popover';
    dialog.style.cssText='position:fixed;inset:0;width:150px;height:80px;margin:0;background:red';
    dialog.setAttribute('popover','manual');document.body.append(dialog);dialog.showPopover();
    document.dispatchEvent(new Event('hlmo:input-modal'));
  });
  assert(await cursor.evaluate(e=>e.matches(':popover-open')));
  await page.evaluate(()=>document.querySelector('#test-popover').remove());
  await page.mouse.click(60,40);
  assert.equal(await page.evaluate(()=>window.clicked),1);
  await cursor.waitFor({state:'hidden',timeout:4500});
  await page.mouse.wheel(0,100);
  await cursor.waitFor({state:'visible'});
  await page.keyboard.press('ArrowDown');
  await cursor.waitFor({state:'hidden'});
  await page.mouse.move(100,50);
  await cursor.waitFor({state:'visible'});
  await page.evaluate(()=>document.dispatchEvent(new Event('hlmo:system-modal')));
  await cursor.waitFor({state:'hidden'});
  await page.evaluate(()=>window.dispatchEvent(new PointerEvent('pointermove',{clientX:10,clientY:20})));
  assert.equal(await cursor.isVisible(),false);
  console.log('TV cursor browser fixture passed');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
