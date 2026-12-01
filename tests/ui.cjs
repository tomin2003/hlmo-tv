const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const dir=path.join(__dirname,'../config/includes.chroot/opt/hlmo-tv/static');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM||undefined,args:['--no-sandbox']});
 try{
  const page=await browser.newPage(); const errors=[],posts=[];
  page.on('pageerror',e=>errors.push(e.message));
  const remote={mapping:{},devices:[{id:'pad',name:'Test pad'}],hold:1500,actions:['up'],mapped:{}};
  const updates={policy:'Debian package updates',automatic:true,installed:true,enabled:true,time:'04:00',available:7,running:false};
  const volume={available:true,level:35,muted:false,fixed:false,event:''};
  await page.route('http://tv.test/**',async route=>{
   const url=new URL(route.request().url()),p=url.pathname;
   if(p.startsWith('/api/')){
    const name=p.split('/')[3];
    if(route.request().method()==='POST')posts.push(p);
    if(p.endsWith('/learn'))remote.learning={raw:'103',released:true};
    if(p.endsWith('/updates/start'))updates.running=true;
    const data={storage:{mode:'Installed',persistent:true,device:'disk',identity:'uuid',total:100,used:60,available:40,candidates:[]},updates,remote,network:{devices:[],wifi:false,networks:[],saved:[]},audio:{available:false},volume,indicators:{}}[name]||{token:'test'};
    return route.fulfill({json:data});
   }
   await route.fulfill({path:path.join(dir,p==='/'?'index.html':p.split('/').pop())});
  });
  await page.goto('http://tv.test/');
  await page.keyboard.press('ArrowRight');assert.equal(await page.locator(':focus').innerText(),'Jellyfin');
  await page.locator('#settings-button').click();
  await page.locator('[data-category="storage"]').click();
  await page.getByText('Installed',{exact:true}).waitFor();
  await page.getByText('Factory reset appliance data').click();
  assert.equal(await page.locator(':focus').innerText(),'Cancel');
  await page.keyboard.press('Escape');assert(!posts.some(p=>p.endsWith('/reset')));
  await page.locator('[data-category="updates"]').click();await page.getByText('Unattended updates').waitFor();
  await page.locator('[data-focus="update-now"]').click();
  await page.getByRole('button',{name:'Update',exact:true}).click();
  await page.locator('[data-focus="update-now"]').getByText('Updating…').waitFor();
  assert(posts.includes('/api/settings/updates/start'));
  updates.running=false;updates.available=2;
  await page.locator('[data-focus="update-now"]').getByText('2 updatable').waitFor();
  volume.level=40;
  await page.waitForFunction(()=>document.querySelector('#volume-label').textContent==='40%');
  await page.locator('[data-category="remote"]').click();
  await page.getByText('Input device',{exact:true}).click();
  await page.getByText('Test pad',{exact:true}).click();
  await page.locator('[data-focus="remote:up"]').click();await page.getByText('Linux key 103',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Save',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('#prompt').hidden);
  assert(posts.includes('/api/settings/remote/save'));
  await page.route('http://media.test/**',r=>r.fulfill({contentType:'text/html',body:'<input type="password"><textarea></textarea>'}));
  const bundle='(()=>{const keyboardCSS='+JSON.stringify(fs.readFileSync(path.join(dir,'keyboard.css'),'utf8'))+';'+['keyboard-layout.js','external-keyboard.js'].map(f=>fs.readFileSync(path.join(dir,f),'utf8')).join('\n')+'})();';
  await page.addInitScript({content:bundle});await page.goto('http://media.test/');
  const field=page.locator('input');await field.focus();
  await page.keyboard.press('ArrowDown');await page.keyboard.press('Enter');assert.equal(await field.inputValue(),'q');
  await page.keyboard.press('Escape');assert(await field.evaluate(e=>document.activeElement===e));
  await page.keyboard.press('F8');await page.keyboard.press('Enter');assert.equal(await field.inputValue(),'q1');
  await page.addInitScript({content:'window.__volume={available:true,level:35,muted:false,fixed:false,event:""};window.__hlmoReadVolume=()=>JSON.stringify(window.__volume);\n'+fs.readFileSync(path.join(dir,'volume-feedback.js'),'utf8')});
  await page.reload();
  await page.evaluate(()=>{window.__volume.level=40;window.__volume.event="1"});
  const overlay=page.locator('[data-hlmo-volume]');
  await overlay.waitFor();
  assert.equal(await overlay.getAttribute('aria-label'),'Volume 40 percent');
  await overlay.waitFor({state:'detached'});
  assert.deepEqual(errors,[]);console.log('Launcher navigation, reset cancellation, update status, mapping review and external keyboard passed.');
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exit(1)});
