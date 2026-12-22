// SPDX-License-Identifier: GPL-3.0-or-later
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const script=fs.readFileSync('config/includes.chroot/opt/hlmo-tv/static/sounds.js','utf8');
const dataset={},events={},plays=[],fallback=[];
let now=0,volume;
const contexts=[],observers=[];
class FakeAudioContext{
    sampleRate=48000;
    state='running';
    constructor(){contexts.push(this)}
    close(){this.state='closed';return Promise.resolve()}
    createBuffer(channels,length){
        assert.equal(channels,1);
        const pcm=new Float32Array(length);
        return {getChannelData:()=>pcm};
    }
    createGain(){
        const gain={};
        return {gain,connect(){volume=gain.value},disconnect(){}};
    }
    createBufferSource(){
        return {connect(){},disconnect(){},start(){plays.push(this.buffer);this.onended()}};
    }
}
const ctx=vm.createContext({
    performance:{now:()=>now},AudioContext:FakeAudioContext,
    document:{documentElement:{dataset},addEventListener:(name,fn)=>events[name]=fn},
    Audio:class{constructor(path){fallback.push(path)}async play(){}},
    MutationObserver:class{
        constructor(fn){this.fn=fn}
        observe(node,options){
            assert.equal(node.dataset,dataset);
            assert.equal(options.attributeFilter[0],'data-hlmo-audio-reset');
            observers.push(this.fn);
        }
    }
});
const {soundBanks,renderCue,renderThemeCue,playUISound}=vm.runInContext(script+'\n;({soundBanks,renderCue,renderThemeCue,playUISound})',ctx);
const themes=['classic','aqua','cinema','sakura','midnight','mistral','aero'];
assert.deepEqual(Object.keys(soundBanks).sort(),themes.sort());
for(const rate of [44100,48000]){
    const rendered=new Set();
    for(const theme of themes){
        for(const name of ['move','select','back']){
            const original=renderCue(soundBanks[theme][name],rate);
            const pcm=renderThemeCue(theme,name,rate);
            assert.equal(pcm.length,original.length);
            if(theme==='midnight')assert.deepEqual(pcm,original);
            else{
                const energy=buffer=>buffer.reduce((sum,v)=>sum+v*v,0);
                const onset=Math.round(rate*.005);
                assert.ok(energy(pcm)<energy(original));
                assert.ok(energy(pcm.subarray(0,onset))<energy(original.subarray(0,onset))*.6);
            }
            assert.ok(pcm.length<=rate*(name==='move' ? .12 : .5));
            assert.equal(pcm[0],0);
            assert.equal(Math.abs(pcm.at(-1)),0);
            const peak=Math.max(...pcm.map(Math.abs));
            assert.ok(peak>.03&&peak<.3,theme+' '+name+' '+peak);
            if(theme==='midnight')assert.ok(peak<.09);
            rendered.add(Buffer.from(pcm.buffer).toString('base64'));
        }
    }
    assert.equal(rendered.size,21);
}
playUISound('move');
playUISound('move');
assert.equal(plays.length,1);
now=90;
playUISound('move');
assert.equal(plays[0],plays[1]);
dataset.theme='aqua';
dataset.sounds='quiet';
now=200;
playUISound('move');
assert.notEqual(plays[2],plays[1]);
assert.equal(volume,.35);
playUISound('back');
events.click({target:{closest:()=>({id:'back'})}});
assert.equal(plays[3],plays[4]);
events.click({target:{closest:()=>({})}});
assert.notEqual(plays[4],plays[5]);
// Exercise the actual button factory and capture listener, including nested click targets.
const framework=fs.readFileSync('config/includes.chroot/opt/hlmo-tv/static/framework.js','utf8');
ctx.document.querySelector=()=>null;
ctx.document.createElement=()=>({dataset:{},append(){}});
const {button,row}=vm.runInContext(framework+'\n;({button,row})',ctx);
const click=b=>events.click({target:{closest:()=>b}});
click(button(null,'Cancel',()=>{}));
click({id:'back'});
click(button(null,'OK',()=>{}));
click(row(null,'Cancel','','',()=>{}));
assert.equal(plays.length,10);
assert.equal(plays.at(-4),plays.at(-3));
assert.notEqual(plays.at(-3),plays.at(-2));
assert.equal(plays.at(-2),plays.at(-1));
plays.length=6;
dataset.sounds='off';
playUISound('select');
assert.equal(plays.length,6);
assert.equal(fallback.length,0);
dataset.sounds='normal';
ctx.AudioContext=undefined;
vm.runInContext('{'+script+'\nplayUISound("select");}',ctx);
assert.deepEqual(fallback,['/static/sounds/select.wav']);
const resumed=[];
ctx.AudioContext=class extends FakeAudioContext{
    state='suspended';
    resume(){return {then:fn=>{resumed.push(()=>{this.state='running';fn()});return Promise.resolve()}}}
};
vm.runInContext('{'+script+'\nplayUISound("select");playUISound("back");}',ctx);
assert.equal(plays.length,6);
resumed.forEach(fn=>fn());
assert.equal(plays.length,7);
// The black standby frame invalidates even a context that reports running.
// The observer closes it before the native park; wake never plays a cue itself.
const original=contexts[0], previous=plays.length;
dataset.hlmoAudioReset='8';
observers.forEach(fn=>fn());
assert.equal(original.state,'closed');
assert.equal(plays.length,previous);
ctx.AudioContext=FakeAudioContext;
now+=200;
dataset.sounds='quiet';
playUISound('select');
assert.equal(plays.length,previous+1);
const fresh=contexts.at(-1), first=plays.at(-1);
assert.notEqual(fresh,original);
assert.equal(volume,.35);
playUISound('select');
assert.equal(plays.at(-1),first);
// A missed/delayed observer must not retain the old context or cached PCM.
dataset.hlmoAudioReset='9';
playUISound('select');
assert.equal(fresh.state,'closed');
assert.notEqual(plays.at(-1),first);
const after=contexts.at(-1);
after.state='closed';
playUISound('select');
assert.notEqual(contexts.at(-1),after);
// Old deferred resumes are invalid even before the mutation callback runs.
ctx.AudioContext=class extends FakeAudioContext{
    state='suspended';
    resume(){return {then:fn=>{resumed.push(()=>{this.state='running';fn()});return Promise.resolve()}}}
};
const beforeDeferred=plays.length;
vm.runInContext('{'+script+'\nplayUISound("select");}',ctx);
const late=resumed.at(-1);
dataset.hlmoAudioReset='10';
late();
assert.equal(plays.length,beforeDeferred);
observers.forEach(fn=>fn());
dataset.sounds='off';
ctx.AudioContext=FakeAudioContext;
playUISound('select');
assert.equal(plays.length,beforeDeferred);
dataset.sounds='normal';
playUISound('select');
assert.equal(plays.length,beforeDeferred+1);
// Interrupted contexts (including WebKit audio interruptions) are resumed.
const interrupted=contexts.at(-1);
interrupted.state='interrupted';
interrupted.resume=()=>({then:fn=>{interrupted.state='running';fn();return Promise.resolve()}});
playUISound('select');
assert.equal(plays.length,beforeDeferred+2);
console.log('PASS 21 distinct theme cues, peaks, duration, key repeat, mute, quiet, fallback, reuse and standby audio recovery');
