// SPDX-License-Identifier: GPL-3.0-or-later
// Drive the actual setup controller using a minimal DOM and fake API.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
class Element{
    constructor(tag){this.tagName=tag;this.children=[];this.textContent='';this.value='';this.className='';this.listeners={};this.hidden=false;this.disabled=false;this.checked=false;this.classList={toggle:()=>{}};}
    append(...items){this.children.push(...items);for(const item of items)item.parent=this;}
    replaceChildren(...items){this.children=[];this.append(...items);}
    addEventListener(evt,f){this.listeners[evt]=f;}
    setAttribute(){}
    focus(){}
    scrollIntoView(){}
    matches(){return false;}
    querySelector(){return this.children[0]||null;}
    get firstChild(){return this.children[0];}
    get lastChild(){return this.children.at(-1);}
    get isConnected(){return !!this.parent;}
    get text(){return this.textContent+this.children.map(c=>c.text).join(' ');}
    click(){if(!this.disabled){return (this.onclick||this.listeners.click||(()=>{}))();}}
}
const ids={stage:new Element('main'),back:new Element('button'),next:new Element('button'),hint:new Element('span'),'step-label':new Element('span')};
const document={createElement:tag=>new Element(tag),querySelector:selector=>selector.startsWith('meta')?{content:'token'}:ids[selector.slice(1)],addEventListener(){}};
const entries=e=>[e,...e.children.flatMap(entries)];
const find=(tag,text)=>entries(ids.stage).find(e=>e.tagName===tag&&e.text.includes(text));
let connected=false,installed=false,complete=false,poll=null,requests=[];
const drive={path:'/dev/sda',name:'sda',label:'VMware Virtual disk',size:21474836480,sequence:'12',serial:'VM01'};
const ctx=vm.createContext({document,requestAnimationFrame:f=>f(),clearTimeout(){poll=null;},setTimeout:f=>{poll=f;return 1;},fetch:async(url,opts)=>{
    const data=opts.body?JSON.parse(opts.body):null;requests.push([url,data]);let result;
    switch(url){
        case '/api/progress': result={state:complete?'complete':installed?'running':'ready',phase:'Installing Debian',total:6,step:2,log:['Downloading packages']};break;
        case '/api/network':case '/api/scan':result={devices:[{type:'wifi',state:connected?'connected':'disconnected',connection:'Test Wi-Fi'}],networks:[{ssid:'Test Wi-Fi',bssid:'AA:BB:CC:DD:EE:FF',security:'WPA2',signal:'90',active:connected?'*':''}]};break;
        case '/api/connect':assert.equal(data.password,'testpass');connected=true;result={devices:[{type:'wifi',state:'connected',connection:'Test Wi-Fi'}],networks:[]};break;
        case '/api/check-network':assert(connected);result={ok:true};break;
        case '/api/regions':result=[{name:'Canada',code:'CA',zones:['America/Toronto','America/Vancouver']},{name:'Hungary',code:'HU',zones:['Europe/Budapest']}];break;
        case '/api/drives':result=[drive];break;
        case '/api/review':assert.equal(data.zone,'Europe/Budapest');result={drive,ticket:'ticket'};break;
        case '/api/install':assert.equal(data.ticket,'ticket');assert.equal(data.erase,true);installed=true;result={state:'running'};break;
        default:throw Error(url);
    }
    return {ok:true,json:async()=>result};
}});
vm.runInContext(fs.readFileSync('config/appliance-setup/static/setup.js','utf8'),ctx);
const flush=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
    await flush();assert(ids.stage.text.includes('Welcome to HLMO TV'));
    ids.next.click();await flush();
    find('button','Test Wi-Fi').click();
    entries(ids.stage).find(e=>e.tagName==='input'&&e.type==='password').value='testpass';
    find('button','Connect').click();await flush();assert(ids.stage.text.includes('Connected'));
    ids.next.click();await flush();
    const search=entries(ids.stage).find(e=>e.type==='search');
    search.value='Hung';search.listeners.input();assert(!find('button','Canada'));
    find('button','Hungary').click();await flush();find('button','VMware Virtual disk').click();
    ids.next.click();await flush();
    assert(ids.next.disabled);ids.next.click();assert(!installed);
    const check=entries(ids.stage).find(e=>e.type==='checkbox');check.checked=true;check.listeners.change();
    ids.next.click();await flush();assert(installed);assert(ids.stage.text.includes('Installing HLMO TV'));
    complete=true;await poll();assert(ids.stage.text.includes('You’re all set'));assert.equal(ids.next.textContent,'Restart');
    console.log('Standalone setup navigation and confirmation passed');
})().catch(err=>{console.error(err);process.exit(1)});
