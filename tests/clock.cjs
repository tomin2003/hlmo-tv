// Test the real isolated-world clock script without a browser dependency.
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const code=fs.readFileSync(path.join(__dirname,'../config/includes.chroot/opt/hlmo-tv/static/clock-osd.js'),'utf8');
class Element{
    constructor(tag){this.tagName=tag.toUpperCase();this.children=[];this.style={};this.dataset={};this.isConnected=false}
    append(...nodes){for(const node of nodes){this.children.push(node);node.parent=this;node.isConnected=true}}
    attachShadow(){return this.shadow=new Element('shadow')}
    setAttribute(name,value){this[name]=value}
    remove(){this.isConnected=false;this.parent.children=this.parent.children.filter(x=>x!==this)}
}
let poll,change;
const state={enabled:false,zone:'Asia/Tokyo',format:'24'};
const document={body:new Element('body'),createElement:t=>new Element(t),addEventListener:(name,f)=>change=f};
const window={__hlmoReadClock:()=>JSON.stringify(state),addEventListener(){}};
window.top=window;
let time='2026-01-01T23:55:00Z';
const FixedDate=class extends Date{constructor(){super(time)}};
const context={window,document,location:new URL('https://media.example/'),setInterval:f=>poll=f,Date:FixedDate,Intl};
vm.runInNewContext(code,context);
assert.equal(document.body.children.length,0);
state.enabled=true;poll();
const host=document.body.children[0];
assert.equal(host.shadow.children[1].textContent,'8:55');
assert(host.style.cssText.includes('7.5vw'));
assert(host.shadow.children[0].textContent.includes('-webkit-text-stroke'));
time='2026-01-02T00:00:00Z';poll();
assert.equal(host.shadow.children[1].textContent,'9:00');
state.zone='UTC';state.format='12';poll();
assert.equal(host.shadow.children[1].textContent,'12:00 AM');
const full=new Element('div');document.fullscreenElement=full;change();
assert.equal(document.body.children.length,0);
assert.equal(full.children[0].shadow.children[1].textContent,'12:00 AM');
state.enabled=false;poll();assert.equal(full.children.length,0);
console.log('OSD clock: opt-in, timezone, time rollover, format, fullscreen mounting and disable passed.');
