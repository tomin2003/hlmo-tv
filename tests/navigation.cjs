// SPDX-License-Identifier: GPL-3.0-or-later
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const root='config/includes.chroot/opt/hlmo-tv/static/';
const read=name=>fs.readFileSync(root+name+'.js','utf8');
const cues=[],events={};
const button=(x,y,dataset={})=>({dataset,getBoundingClientRect:()=>({left:x,right:x+20,top:y,bottom:y+20})});
const a=button(0,0),b=button(30,0),cat=button(0,60,{category:'preferences'}),row=button(50,60);
let detailRows=[row];
const details={contains:v=>detailRows.includes(v),scrollTop:0,clientHeight:100,
 getBoundingClientRect:()=>({top:60,bottom:160})},categories={contains:v=>v===cat};
const prompt={hidden:true,querySelector:()=>null},settings={hidden:true},home={hidden:false};
const doc={activeElement:a,addEventListener:(name,fn)=>events[name]=fn};
let list=[a,b],resolve;
const elements={'#settings':settings,'#home':home,'#categories':categories,'#settings-button':b,
 '#back':{},'#audio-button':{},'#power-button':{},'[data-category="preferences"]':cat};
const ctx=vm.createContext({
 document:doc,$:s=>elements[s]||{},$$:()=>[],details,prompt,category:'network',generation:0,
 controls:r=>r===details?detailRows:r===categories?[cat]:list,
 focus:v=>{if(v)doc.activeElement=v},message(){},selectCategory(){},endpoint:x=>x,
 api:()=>new Promise(r=>resolve=r),render(){},closePrompt(){prompt.hidden=true},
 audioDialog(){},powerMenu(){},playUISound:name=>cues.push(name)
});
vm.runInContext(read('launcher')+'\n'+read('navigation').split('let indicatorPolling=')[0],ctx);
const press=key=>events.keydown({key,preventDefault(){}});
(async()=>{
 press('ArrowLeft');assert.deepEqual(cues,[]);
 press('ArrowRight');assert.equal(doc.activeElement,b);assert.deepEqual(cues,['move']);
 press('ArrowRight');press('Escape');assert.deepEqual(cues,['move']);
 ctx.focus(a);assert.deepEqual(cues,['move']);
 settings.hidden=false;list=[cat,row];ctx.focus(cat);
 press('ArrowRight');assert.deepEqual(cues,['move']);resolve({});
 await new Promise(setImmediate);
 assert.equal(doc.activeElement,row);assert.deepEqual(cues,['move','move']);
 press('ArrowLeft');assert.equal(doc.activeElement,cat);assert.deepEqual(cues,['move','move','move']);
 press('Escape');assert.deepEqual(cues,['move','move','move','back']);
 // A stale async response may not move focus or emit a cue.
 settings.hidden=false;ctx.category='network';ctx.focus(cat);
 press('ArrowRight');ctx.generation++;resolve({});
 await new Promise(setImmediate);
 assert.equal(doc.activeElement,cat);assert.deepEqual(cues,['move','move','move','back']);
 // The Display menu ends in read-only connector information. Down must
 // continue scrolling after the last interactive row, and Up reveals it
 // again before navigating to the preceding setting.
 ctx.category='display';
 const first=button(50,60),last=button(50,100);
 first.getBoundingClientRect=()=>({left:50,right:70,top:60-details.scrollTop,bottom:80-details.scrollTop});
 last.getBoundingClientRect=()=>({left:50,right:70,top:100-details.scrollTop,bottom:120-details.scrollTop});
 detailRows=[first,last];list=[cat,...detailRows];
 details.scrollTop=0;ctx.focus(first);
 press('ArrowDown');assert.equal(doc.activeElement,last);
 const cueCount=cues.length;
 press('ArrowDown');assert.equal(doc.activeElement,last);assert.equal(details.scrollTop,75);
 assert.equal(cues.length,cueCount);
 ctx.focus=v=>{if(v){doc.activeElement=v;if(v===last&&details.scrollTop>40)details.scrollTop=40}};
 press('ArrowUp');assert.equal(doc.activeElement,last);assert.equal(details.scrollTop,40);
 press('ArrowUp');assert.equal(doc.activeElement,first);assert.equal(details.scrollTop,0);
 console.log('PASS navigation cues only for focus changes, Back from settings, and current async loads');
})().catch(e=>{console.error(e);process.exitCode=1});
