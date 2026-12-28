// SPDX-License-Identifier: GPL-3.0-or-later
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const script=fs.readFileSync('config/includes.chroot/opt/hlmo-tv/static/sounds.js','utf8');
const dataset={},events={},plays=[],fallback=[];
let now=0,volume;
const contexts=[],observers=[],scheduled=[],guards=[];
class FakeAudioContext{
    sampleRate=48000;
    state='running';
    get currentTime(){return now/1000}
    constructor(options){assert.equal(options.latencyHint,'balanced');contexts.push(this)}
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
        return {connect(){},disconnect(){},start(time){
            if(this.loop){
                assert.ok(this.buffer.getChannelData(0).every(sample=>sample===0));
                guards.push(this);return;
            }
            scheduled.push(time);plays.push(this.buffer);this.onended()
        },stop(){this.stopped=true}};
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
            assert.equal(options.attributeFilter[1],'data-sounds');
            observers.push(this.fn);
        }
    }
});
const {soundBanks,renderCue,renderThemeCue,playUISound}=vm.runInContext(script+'\n;({soundBanks,renderCue,renderThemeCue,playUISound})',ctx);
const themes=['classic','aqua','cinema','sakura','midnight','mistral','aero'];
assert.deepEqual(Object.keys(soundBanks).sort(),themes.sort());
for(const rate of [32000,44100,48000,96000]){
    const rendered=new Set();
    for(const theme of themes){
        for(const name of ['move','select','back']){
            const original=renderCue(soundBanks[theme][name],rate);
            const pcm=renderThemeCue(theme,name,rate);
            assert.equal(pcm.length,original.length);
            if(theme==='midnight')assert.deepEqual(pcm.subarray(Math.round(rate*.012)),original.subarray(Math.round(rate*.012)));
            else{
                const energy=buffer=>buffer.reduce((sum,v)=>sum+v*v,0);
                const onset=Math.round(rate*.005);
                assert.ok(energy(pcm)<energy(original));
                assert.ok(energy(pcm.subarray(0,onset))<energy(original.subarray(0,onset))*.6);
            }
            assert.ok(pcm.length<=rate*(name==='move' ? .12 : .5));
            assert.equal(pcm[0],0);
            // Every cue has a gradual attack, including the formerly unchanged Midnight.
            const first=Math.round(rate*.002);
            const energy=a=>a.reduce((sum,v)=>sum+v*v,0);
            assert.ok(energy(pcm.subarray(0,first))<energy(original.subarray(0,first))*.01);
            assert.equal(Math.abs(pcm.at(-1)),0);
            const peak=Math.max(...pcm.map(Math.abs));
            assert.ok(peak>.03&&peak<=.16,theme+' '+name+' '+peak);
            if(theme==='midnight')assert.ok(peak<.09);
            rendered.add(Buffer.from(pcm.buffer).toString('base64'));
        }
    }
    assert.equal(rendered.size,21);
}
playUISound('move');
playUISound('move');
assert.equal(plays.length,1);
assert.equal(guards.length,1);
assert.equal(scheduled[0],.060);
now=90;
playUISound('move');
assert.equal(plays[0],plays[1]);
assert.equal(guards.length,1);
assert.ok(Math.abs(scheduled[1]-.102)<1e-9);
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
assert.ok(guards[0].stopped,'silence stopped when menu audio is disabled');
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
// Keep real voices alive until their buffers end (or their fade completes).
// A stress test with 1000 triggers must not accumulate playback nodes.
const stressDataset={theme:'aero',sounds:'normal'}, live=new Set(), fades=[];
let stressContext, stressObserver, pageHide;
const stressGuards=[];
class StressAudioContext extends FakeAudioContext{
    get currentTime(){return this.time||0}
    constructor(options){super(options);stressContext=this}
    createGain(){
        const gain={
            value:1,
            setValueAtTime(value,time){assert.equal(time,stressContext.currentTime);this.value=value},
            linearRampToValueAtTime(value,time){assert.equal(value,0);fades.push(time)}
        };
        return {gain,connect(){},disconnect(){}};
    }
    createBufferSource(){
        return {
            connect(gain){this.gain=gain?.gain},
            disconnect(){},
            start(time){
                const pcm=this.buffer.getChannelData(0);
                if(this.loop){assert.ok(pcm.every(x=>x===0));this.guard=true;stressGuards.push(this);return;}
                assert.ok(time>=stressContext.currentTime+.012-1e-9);
                this.peak=Math.max(...pcm.map(Math.abs));
                live.add(this);this.end=time+pcm.length/48000;
            },
            stop(time){if(this.guard){this.stopped=true;return;}this.end=Math.min(this.end,time)}
        };
    }
    advance(time){
        this.time=time;
        for(const source of [...live])if(source.end<=time){live.delete(source);source.onended()}
    }
    close(){live.clear();return super.close()}
}
const stressCtx=vm.createContext({
    performance:{now:()=>((stressContext?.currentTime||0)*1000)},AudioContext:StressAudioContext,
    document:{documentElement:{dataset:stressDataset},addEventListener(){}},
    window:{addEventListener(name,fn){assert.equal(name,'pagehide');pageHide=fn}},
    MutationObserver:class{constructor(fn){stressObserver=fn}observe(){}}
});
const stressPlay=vm.runInContext(script+';playUISound',stressCtx);
for(let i=0;i<1000;i++){
    if(stressContext)stressContext.advance(i*.001);
    stressPlay(i%2?'back':'select');
    assert.ok(live.size<=4,'overlapping voice bound');
    const peak=[...live].reduce((sum,source)=>sum+source.peak*source.gain.value,0);
    assert.ok(peak<=.64,'worst-case mix peak '+peak);
}
assert.ok(fades.length>0);
assert.equal(stressGuards.length,1);
stressContext.advance(2);
assert.equal(live.size,0);
stressPlay('select');
assert.equal(live.size,1);
stressDataset.hlmoAudioReset='standby';
stressObserver();
assert.equal(live.size,0);
assert.ok(stressGuards[0].stopped);
stressPlay('back');
assert.equal(live.size,1);
assert.equal(stressGuards.length,2);
stressDataset.sounds='off';
stressObserver();
assert.equal(live.size,0);
assert.ok(stressGuards[1].stopped);
stressDataset.sounds='normal';
stressPlay('back');
assert.equal(stressGuards.length,3);
pageHide();
assert.equal(live.size,0);
assert.ok(stressGuards[2].stopped);

// A missing Web Audio implementation must not rewind/stack fallback sounds.
const legacyClips=[];
const legacyCtx=vm.createContext({
    performance:{now:()=>0},
    document:{documentElement:{dataset:{}},addEventListener(){}},
    Audio:class{
        paused=true;
        constructor(path){this.path=path;legacyClips.push(this)}
        play(){this.paused=false;this.starts=(this.starts||0)+1;return Promise.resolve()}
        pause(){this.paused=true}
    }
});
const legacyPlay=vm.runInContext(script+';playUISound',legacyCtx);
legacyPlay('select');legacyPlay('back');legacyPlay('select');
assert.equal(legacyClips.length,1);
assert.equal(legacyClips[0].starts,1);
legacyClips[0].ended=true;
legacyPlay('back');
assert.equal(legacyClips.length,2);
assert.equal(legacyClips[1].starts,1);
console.log('PASS 21 distinct theme cues, peak headroom, softened onset, silent preroll/stream lifecycle, 1000 rapid triggers, fade-out, key repeat, mute, quiet, fallback, reuse and standby audio recovery');
