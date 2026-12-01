// Exercise the real isolated-world script using a simulated mixer and DOM.
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const code=fs.readFileSync(path.join(__dirname,'../config/includes.chroot/opt/hlmo-tv/static/volume-feedback.js'),'utf8');
class Element{
    constructor(tag){this.tagName=tag.toUpperCase();this.children=[];this.style={};this.dataset={};this.isConnected=false}
    append(node){this.children.push(node);node.parent=this;node.isConnected=true}
    attachShadow(){return this.shadow=new Element('shadow')}
    setAttribute(name,value){this[name]=value}
    remove(){this.isConnected=false;this.parent.children=this.parent.children.filter(x=>x!==this)}
}
let poll,hide,events=[];
const state={available:true,level:35,muted:false,fixed:false,event:''};
const document={body:new Element('body'),createElement:t=>new Element(t)};
const window={__hlmoReadVolume:()=>JSON.stringify(state),dispatchEvent:e=>events.push(e),addEventListener(){}};
window.top=window;
const context={window,document,location:new URL('https://media.example/'),setInterval:f=>poll=f,setTimeout:f=>hide=f,clearTimeout(){}};
vm.runInNewContext(code,context);
assert.equal(document.body.children.length,0);
state.level=40;state.event='1';poll();
const overlay=document.body.children[0];
assert.equal(overlay['aria-label'],'Volume 40 percent');
assert(overlay.style.cssText.includes('right:3.3vw'));
const panel=overlay.shadow.children[1],number=panel.children[0].children[1],fill=panel.children[1].children[0];
assert.equal(number.textContent,'40');assert.equal(fill.style.height,'40%');
state.muted=true;state.event='2';poll();
assert.equal(document.body.children.length,1);
assert.equal(overlay['aria-label'],'Muted, Volume 40 percent');
assert.equal(fill.style.opacity,'.4');
hide();assert.equal(document.body.children.length,0);
// The home launcher emits only a data event, not an external overlay.
vm.runInNewContext(code,{...context,location:new URL('http://127.0.0.1:8080/'),CustomEvent:class{constructor(type,options){this.type=type;this.detail=options.detail}}});
assert.equal(JSON.parse(events.at(-1).detail).level,40);
assert.equal(document.body.children.length,0);
console.log('Volume feedback: baseline, vertical meter, numeric updates, mute, dismissal and launcher event passed.');
