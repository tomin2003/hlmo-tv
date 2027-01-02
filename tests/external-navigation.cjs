// SPDX-License-Identifier: GPL-3.0-or-later
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const root='config/includes.chroot/opt/hlmo-tv/static/';
const handlers={},docHandlers={},played=[];
let media=[],modal=false,power=false;
const target={matches:q=>q.startsWith('button,')},textField={matches:q=>q.startsWith('textarea,')};
const document={hidden:false,querySelector:()=>modal?{}:null,querySelectorAll:()=>media,
 addEventListener:(name,fn)=>docHandlers[name]=fn};
const window={addEventListener:(name,fn)=>handlers[name]=fn,__hlmoInputPowerVisible:()=>power};window.top=window;
const context={window,document,location:new URL('https://www.youtube.com/tv'),innerWidth:1000,innerHeight:600,playExternalSound:n=>played.push(n)};
vm.runInNewContext(fs.readFileSync(root+'external-navigation.js','utf8'),context);
const press=(key,extra={})=>handlers.keydown({isTrusted:true,key,composedPath:()=>[target],...extra});
press('ArrowDown');press('Enter');press('Escape');assert.deepEqual(played,['move','select','back']);
press('ArrowRight',{isTrusted:false});press('Enter',{repeat:true});press('ArrowLeft',{composedPath:()=>[textField]});
modal=true;press('ArrowDown');modal=false;
power=true;press('Enter');power=false;
media=[{tagName:'VIDEO',paused:false,ended:false,readyState:4,getBoundingClientRect:()=>({left:0,top:0,right:1000,bottom:600})}];
press('ArrowRight');assert.equal(played.length,3);
media[0].getBoundingClientRect=()=>({left:0,top:0,right:100,bottom:50});press('ArrowRight');
handlers.click({isTrusted:true,button:0,detail:1,composedPath:()=>[target]});
handlers.click({isTrusted:true,button:0,detail:0,composedPath:()=>[target]});
assert.deepEqual(played,['move','select','back','move','select']);
// Run the very same sound engine in an external world, not a second sound bank.
let prefs='quiet',theme='aqua',now=0,gain,source,timeout;
const buffers=[],contexts=[];
class AudioContext{
 state='running';sampleRate=48000;get currentTime(){return now/1000}
 constructor(){contexts.push(this)}
 createBuffer(c,n){const pcm=new Float32Array(n);return{getChannelData:()=>pcm}}
 createBufferSource(){return{connect(){},disconnect(){},stop(){},start(){if(!this.loop){source=this;buffers.push(this.buffer);this.onended()}}}}
 createGain(){const g={};return{gain:g,connect(){gain=g.value},disconnect(){}}}
 close(){this.state='closed';return Promise.resolve()}
}
const external={window:{__hlmoReadInputTheme:()=>theme,__hlmoReadInputSounds:()=>prefs,__hlmoInputPowerVisible:()=>false,addEventListener(){}},
 document:{hidden:false,documentElement:{dataset:{theme:'classic',sounds:'off'}},addEventListener:(n,f)=>docHandlers[n]=f},
 AudioContext,Audio:class{constructor(){throw Error('must never fetch external sound assets')}},
 performance:{now:()=>now},setTimeout:f=>{timeout=f;return 1},clearTimeout(){}};
const play=vm.runInNewContext(fs.readFileSync(root+'sounds.js','utf8')+';playUISound',external);
play('move');assert.equal(buffers.length,1);assert.equal(gain,.35);
theme='sakura';now=150;play('move');assert.notEqual(buffers[0],buffers[1]);
prefs='off';play('select');assert.equal(buffers.length,2);assert.equal(contexts[0].state,'closed');
prefs='normal';play('select');assert.equal(gain,1);assert.equal(contexts.length,2);
timeout();assert.equal(contexts.at(-1).state,'closed');
play('back');docHandlers['hlmo:system-modal']();assert.equal(contexts.at(-1).state,'closed');
console.log('External navigation cues, trusted input, playback silence, theme/mute/quiet and context cleanup passed');
