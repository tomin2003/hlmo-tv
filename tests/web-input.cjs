// Optional real-browser fixture: CHROMIUM=/usr/bin/chromium node tests/web-input.cjs
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const dir=path.join(__dirname,'../config/includes.chroot/opt/hlmo-tv/static');
const read=f=>fs.readFileSync(path.join(dir,f),'utf8');
const bundle='(()=>{const keyboardCSS='+JSON.stringify(read('keyboard.css'))+
 ';const inputPalette='+JSON.stringify(read('palette.css'))+';'+read('keyboard-layout.js')+'\n'+read('external-keyboard.js')+'})();';
const options='<option value="old">Original</option><optgroup label="Languages"><option disabled>Disabled</option><option hidden>Hidden</option><option value="new">New</option></optgroup><optgroup disabled label="Unavailable"><option>Unavailable</option></optgroup>'+Array.from({length:40},(_,i)=>'<option>Option '+i+'</option>').join('');
const html='<label for="choice">Language</label><select id="choice">'+options+'</select><select id="next"><option>Next field</option><option>Second</option></select><input type="password"><button id="outside">Outside</button>';
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM||undefined,args:['--no-sandbox']});
 try{
  const page=await browser.newPage({viewport:{width:1366,height:768}});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route('http://media.test/**',r=>r.fulfill({contentType:'text/html',body:html}));
  await page.route('http://127.0.0.1:8080/**',r=>r.fulfill({contentType:'text/html',body:html}));
  await page.addInitScript({content:
    "window.__theme='mistral';window.__power='';window.__hlmoReadInputTheme=()=>window.__theme;window.__hlmoInputPowerVisible=()=>window.__power;"+
    // Tests alone retain the closed root to inspect computed styles.
    "const origAttach=Element.prototype.attachShadow;Element.prototype.attachShadow=function(o){return window.__inputRoot=origAttach.call(this,o)};"+
    bundle});
  await page.goto('http://media.test/');
  const select=page.locator('#choice'),next=page.locator('#next'),input=page.locator('input'),modal=page.locator('[data-hlmo-input]');
  await page.evaluate(()=>{window.events=[];for(const name of ['input','change'])document.querySelector('select').addEventListener(name,e=>window.events.push([name,e.target.value]))});
  await select.focus();await page.keyboard.press('Enter');await modal.waitFor();
  assert.equal(await modal.getAttribute('data-hlmo-input'),'select');
  assert.equal(await page.evaluate(()=>window.__inputRoot.querySelector('.shade').dataset.theme),'mistral');
  assert.equal(await page.evaluate(()=>window.__inputRoot.querySelector('[data-selected]').textContent),'Original✓');
  await page.keyboard.press('ArrowDown');assert.equal(await select.inputValue(),'old');
  assert.equal(await page.evaluate(()=>window.__inputRoot.querySelector('[data-selected]').textContent),'New');
  await page.keyboard.press('Enter');await modal.waitFor({state:'detached'});
  assert.equal(await select.inputValue(),'new');
  assert.deepEqual(await page.evaluate(()=>window.events),[['input','new'],['change','new']]);
  assert(await select.evaluate(e=>document.activeElement===e));
  // Simulate the app's D-pad focus manager while the dropdown is closed.
  await page.evaluate(()=>document.addEventListener('keydown',e=>{
    if(e.key==='ArrowDown'&&document.activeElement.id==='choice'){
      e.preventDefault();document.querySelector('#next').focus();
    }
  }));
  await page.keyboard.press('ArrowDown');assert(await next.evaluate(e=>document.activeElement===e));
  assert.equal(await modal.count(),0);
  await page.keyboard.press('Enter');await modal.waitFor();
  assert.equal(await page.evaluate(()=>window.__inputRoot.querySelector('[data-selected]').textContent),'Next field✓');
  assert.equal(await page.evaluate(()=>window.__inputRoot.querySelector('.hint')),null);
  await page.keyboard.press('Escape');
  await select.click();await modal.waitFor();
  await page.keyboard.press('End');
  assert.equal(await page.evaluate(()=>window.__inputRoot.querySelector('[data-selected]').textContent),'Option 39');
  assert(await page.evaluate(()=>window.__inputRoot.querySelector('.list').scrollTop>0));
  await page.keyboard.press('Escape');await modal.waitFor({state:'detached'});
  assert.equal(await select.inputValue(),'new');
  await select.click();await modal.waitFor();
  // Mouse selection inside closed shadow, using its measured real screen location.
  await page.keyboard.press('Home');
  const box=await page.evaluate(()=>{const r=window.__inputRoot.querySelector('[data-selected]').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}});
  await page.mouse.click(box.x,box.y);await modal.waitFor({state:'detached'});
  assert.equal(await select.inputValue(),'old');
  // Simulate the real power-overlay dismissal signal before the page is parked.
  await select.click();await modal.waitFor();
  await page.evaluate(()=>{window.__power='{}';document.dispatchEvent(new Event('hlmo:system-modal'))});
  await modal.waitFor({state:'detached'});
  await page.keyboard.press('Enter');assert.equal(await modal.count(),0);
  await page.evaluate(()=>window.__power='');
  // Both control types use the same validated palette, including light Sakura.
  for(const name of ['classic','aqua','cinema','midnight','mistral','sakura','aero']){
    await page.evaluate(t=>window.__theme=t,name);
    await input.focus();await modal.waitFor();
    assert.equal(await modal.getAttribute('data-hlmo-input'),'keyboard');
    const info=await page.evaluate(()=>{
      const root=window.__inputRoot,p=root.querySelector('section'),r=p.getBoundingClientRect(),b=root.querySelector('button[data-selected]');
      return {theme:root.querySelector('.shade').dataset.theme,y:r.y,bottom:r.bottom,
        fill:getComputedStyle(b).backgroundImage+getComputedStyle(b).backgroundColor,text:getComputedStyle(b).color};
    });
    assert.equal(info.theme,name);assert(info.y>=0&&info.bottom<=768);
    if(name==='sakura')assert.equal(info.text,'rgb(67, 40, 56)');
    if(name==='aero'||name==='aqua'||name==='mistral')assert(info.fill.includes('gradient'));
    await page.keyboard.press('Escape');
    await page.locator('#outside').focus();
  }
  await input.focus();await modal.waitFor();
  await page.keyboard.press('Escape');await modal.waitFor({state:'detached'});
  await page.waitForTimeout(350);assert.equal(await modal.count(),0);
  await page.keyboard.press('Enter');await modal.waitFor();
  await page.keyboard.press('ArrowDown');await page.keyboard.press('Enter');
  assert.equal(await input.inputValue(),'q');
  await select.focus();await page.keyboard.press('Enter');await modal.waitFor();
  await select.evaluate(e=>e.remove());await modal.waitFor({state:'detached'});
  await page.reload();await select.click();await modal.waitFor();
  await page.goto('http://127.0.0.1:8080/');assert.equal(await modal.count(),0);
  assert.deepEqual(errors,[]);
  console.log('PASS real browser: remote and mouse selects, disabled/hidden options, scroll, cancel, events, focus, power, all themes, password editing, navigation');
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exit(1)});
