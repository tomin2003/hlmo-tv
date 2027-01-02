// SPDX-License-Identifier: GPL-3.0-or-later
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const script=fs.readFileSync('config/includes.chroot/opt/hlmo-tv/static/power-overlay.js','utf8');
let poll,raw='',root,now=1000;
const frames=[],acks=[],workingAcks=[],hits=[],handlers={},modalEvents=[];
class Node {
    constructor(){this.style={};this.children=[]}
    append(node){this.children.push(node);node.parent=this;node.isConnected=true}
    getBoundingClientRect(){const i=this.parent.children.indexOf(this);return {left:20,right:200,top:i*30,bottom:(i+1)*30}}
    attachShadow(){return root=new Node()}
    setAttribute(name,value){this[name]=value}
    showPopover(){}
    replaceChildren(){this.children=[]}
    remove(){this.isConnected=false}
}
const media=paused=>({paused,isConnected:true,plays:0,
    pause(){this.paused=true},play(){this.plays++;this.paused=false;return Promise.resolve()}});
const playing=media(false),paused=media(true),focus={};
const doc={activeElement:focus,documentElement:new Node(),createElement:()=>new Node(),
    createElementNS:()=>new Node(),querySelectorAll:()=>[playing,paused],addEventListener(){},dispatchEvent:e=>modalEvents.push(e.type)};
doc.documentElement.dataset={};
const win={__hlmoReadPower:()=>raw,__hlmoPowerPainted:(r,w)=>{acks.push(r);workingAcks.push(w)},__hlmoPowerPointer:(r,i)=>hits.push([r,i]),
    addEventListener:(name,fn)=>handlers[name]=fn};
const update=revision=>{
    raw=JSON.stringify({revision,theme:'sakura',choices:['standby','reboot','poweroff','cancel'],index:revision-1,confirm:null});
    poll();
};
const powerPalette=fs.readFileSync('config/includes.chroot/opt/hlmo-tv/static/palette.css','utf8');
const location={origin:'https://media.example'};
vm.runInNewContext(script,{window:win,document:doc,location,powerPalette,performance:{now:()=>now},
    requestAnimationFrame:fn=>frames.push(fn),setInterval:fn=>{poll=fn},Event:class{constructor(type){this.type=type}}});
update(1);
assert.ok(playing.paused&&paused.paused);
assert.deepEqual(modalEvents,['hlmo:system-modal']);
assert.equal(root.children[1]['data-theme'],'sakura');
assert.ok(root.children[0].textContent.includes(powerPalette));
assert.match(root.children[0].textContent,/background:var\(--selected\)/);
assert.match(root.children[0].textContent,/backdrop-filter:blur/);
assert.equal(doc.documentElement.children.length,1);
frames.shift()();assert.deepEqual(acks,[]);
update(2);
while(frames.length)frames.shift()();
assert.deepEqual(acks,[2]);
assert.deepEqual(workingAcks,[false]);
const event=(name,y,extra={})=>handlers[name]({isTrusted:true,button:0,pointerType:'mouse',clientX:60,clientY:y,
    composedPath:()=>[doc.documentElement.children[0]],stopImmediatePropagation(){},preventDefault(){},...extra});
event('pointerdown',45);event('pointerup',45);assert.deepEqual(hits,[[2,0]]);
event('pointerdown',45);event('pointerup',75);assert.equal(hits.length,1);
event('pointerdown',45,{isTrusted:false});event('pointerup',45);assert.equal(hits.length,1);
assert.deepEqual(modalEvents,['hlmo:system-modal']);
assert.equal(doc.documentElement.children.length,1);
const key=()=>{
    let count=0;
    handlers.keydown({stopImmediatePropagation(){count++},preventDefault(){count++}});
    return count;
};
assert.equal(key(),2);
raw='';poll();
assert.equal(key(),2);
now+=200;
assert.equal(key(),0);
assert.equal(playing.plays,1);
assert.equal(paused.plays,0);
assert.equal(doc.activeElement,focus);
assert.equal(doc.documentElement.children[0].isConnected,false);
// External pages never receive the launcher audio-generation marker.
raw=JSON.stringify({revision:3,choices:['standby'],index:0,working:true});
poll();
assert.equal(doc.documentElement.dataset.hlmoAudioReset,undefined);
raw='';poll();
location.origin='http://127.0.0.1:8080';
doc.documentElement.dataset={theme:'mistral'};
update(1);
assert.equal(root.children[1]['data-theme'],'mistral');
assert.equal(doc.documentElement.dataset.hlmoAudioReset,undefined);
raw=JSON.stringify({revision:5,choices:['standby'],index:0,working:true});
poll();
assert.equal(root.children[1]['data-standby'],'yes');
while(frames.length)frames.shift()();
assert.equal(workingAcks.at(-1),true);
assert.equal(doc.documentElement.dataset.hlmoAudioReset,'5');
assert.ok(playing.paused);
raw=JSON.stringify({revision:6,choices:['standby'],index:0,error:'Wi-Fi unavailable'});
poll();
assert.equal(root.children[1]['data-standby'],'no');
assert.equal(doc.documentElement.dataset.hlmoAudioReset,'5');
raw='';poll();
assert.equal(doc.documentElement.dataset.hlmoAudioReset,'5');
raw=JSON.stringify({revision:7,choices:['standby'],index:0,working:true});
poll();
assert.equal(doc.documentElement.dataset.hlmoAudioReset,'7');
console.log('PASS power overlay, frame acknowledgement, input guard, focus, selective playback restore and local standby audio generation');
