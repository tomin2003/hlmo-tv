// SPDX-License-Identifier: GPL-3.0-or-later
// Original launcher earcons. Each voice is [start ms, duration ms, Hz,
// amplitude, optional end Hz, optional attack ms]. Short tails on D-pad moves.
const soundBanks = {
    classic: {
        move:   [[0,52,640,.15,540],[0,17,1420,.045,1090]],
        select: [[0,82,554,.15],[0,28,1108,.044],[52,130,830,.13]],
        back:   [[0,65,523,.15],[43,98,370,.16,347]]
    },
    cinema: {
        move:   [[0,63,880,.12],[0,38,1762,.046],[0,28,340,.06,218]],
        select: [[0,110,659,.13],[0,75,1320,.038],[48,193,988,.115],[52,135,1978,.021]],
        back:   [[0,85,740,.12],[0,43,1482,.035],[44,155,494,.15]]
    },
    // A low impact, a rising bubble and smaller, irregular splash echoes.
    aqua: {
        move:   [[0,33,280,.092,155,1],[4,87,430,.148,1120,3],
                 [26,42,1280,.027,1830,2],[57,53,578,.037,990,4]],
        select: [[0,46,242,.111,148,2],[5,116,331,.144,873,4],[12,44,816,.035,1910,2],
                 [60,69,795,.052,1510,3],[94,132,490,.105,1250,4],
                 [148,77,1170,.028,1880,5],[188,105,601,.021,1040,7]],
        back:   [[0,52,312,.083,160,2],[5,90,579,.122,1080,3],
                 [54,134,283,.14,536,5],[105,108,225,.061,355,6],[162,83,436,.023,690,4]]
    },
    // A warm F major ninth with a bright, slightly detuned desktop-style chime.
    aero: {
        move:   [[0,109,440,.108,436,4],[2,95,659,.054,660,6],[12,92,876,.032,884,6]],
        select: [[0,278,349.23,.103,349.23,7],[0,318,523.25,.072,524,12],
                 [43,289,659.26,.061,659.26,9],[79,310,880,.067,880,9],
                 [88,310,882.5,.025,883,14],[136,294,1174.66,.044,1174.66,9],
                 [186,289,1568,.018,1568,17]],
        back:   [[0,142,698.46,.092,694,5],[3,170,1046.5,.028,1046.5,8],
                 [49,225,523.25,.085,523.25,8],[66,260,349.23,.09,349.23,12]]
    },
    midnight: {
        move:   [[0,84,345,.084,274,8]],
        select: [[0,127,330,.078,325,9],[60,155,440,.062,432,12]],
        back:   [[0,143,330,.087,218,10]]
    },
    mistral: {
        move:   [[0,111,392,.11,388,4],[0,80,788,.054,782],[9,100,1175,.023]],
        select: [[0,231,294,.11,294,6],[0,285,440,.073,442,16],[49,310,659,.071,657,9],
                 [62,340,663,.032,661,23],[102,350,988,.036,988,30]],
        back:   [[0,153,554,.092,518,5],[24,203,370,.085],[49,280,247,.115,243,13]]
    },
    // Let the lower octave support the melody and soften the bell overtones.
    sakura: {
        move:   [[0,109,988,.071,988,8],[0,102,494,.035,494,6],[4,66,2016,.006,2016,7]],
        select: [[0,192,880,.076,880,8],[0,225,440,.036,440,9],[3,93,1795,.007,1795,7],
                 [64,225,1109,.059,1109,10],[67,238,554.5,.029,554.5,9],
                 [126,257,1319,.036,1319,13],[126,306,659.5,.041,659.5,12]],
        back:   [[0,147,988,.066,988,8],[0,151,494,.03,494,8],
                 [72,224,740,.078,740,10],[72,245,370,.039,370,10]]
    }
};

function renderCue(voices,rate){
    const length=Math.ceil(Math.max(...voices.map(([start,ms])=>start+ms))*rate/1000);
    const samples=new Float32Array(length);
    for(const [start,ms,hz,level,end=hz,attack=2] of voices){
        const offset=Math.floor(start*rate/1000), count=Math.floor(ms*rate/1000);
        const rise=attack*rate/1000;
        let phase=0;
        for(let i=0;i<count;i++){
            const t=i/(count-1);
            // Fast initial bend for bubbles, smooth attack and a silent endpoint.
            const pitch=end+(hz-end)*(1-t)**4;
            const envelope=Math.sin(Math.min(1,i/rise)*Math.PI/2)**2*(1-t)**2.4;
            samples[offset+i]+=level*envelope*Math.sin(phase);
            phase+=2*Math.PI*pitch/rate;
        }
    }
    return samples;
}

// Round the leading edge and ease back the higher partials without
// changing note timing, pitch contours, or the length of a D-pad cue.
const softGain=.86;
// Four simultaneous voices (including a fading one) cannot exceed .64 FS.
// Keep natural relative levels; this ceiling is only a safety net for new cues.
const cuePeakLimit=.16, maxVoices=3, releaseSeconds=.008;
// A cosine onset also smooths the summed waveform, not just its individual
// oscillators. Leave the rest of the theme cue (including its tail) intact.
const onsetSeconds=.012, coldLead=.060, warmLead=.012;
function softenOnset(pcm,rate){
    const count=Math.min(pcm.length,Math.round(rate*onsetSeconds));
    for(let i=0;i<count;i++)pcm[i]*=(1-Math.cos(Math.PI*i/count))*.5;
    return pcm;
}
function limitCue(pcm){
    let peak=0;
    for(const sample of pcm)peak=Math.max(peak,Math.abs(sample));
    if(peak>cuePeakLimit){
        const scale=cuePeakLimit/peak;
        for(let i=0;i<pcm.length;i++)pcm[i]*=scale;
    }
    return pcm;
}
function renderThemeCue(theme,name,rate){
    const voices=soundBanks[theme][name];
    if(theme==='midnight')return limitCue(softenOnset(renderCue(voices,rate),rate));
    const softened=voices.map(([start,ms,hz,level,end=hz,attack=2])=>{
        const brightness=Math.min(1,Math.max(0,((hz+end)/2-650)/1100));
        const gain=softGain*(1-.32*brightness);
        return [start,ms,hz,level*gain,end,Math.min(ms*.3,attack*1.2+3)];
    });
    return limitCue(softenOnset(renderCue(softened,rate),rate));
}

// Shared by the launcher and the isolated external-app input bundle. The
// latter never reads preferences from page-owned attributes or fetches sounds
// from the external origin.
const externalSoundWorld=typeof window!=='undefined'&&typeof window.__hlmoReadInputSounds==='function';
const soundState=()=>externalSoundWorld?{
    theme:window.__hlmoReadInputTheme?.()?.trim(),
    sounds:document.hidden||window.__hlmoInputPowerVisible?.()?'off':window.__hlmoReadInputSounds().trim(),
}:document.documentElement.dataset;
const playUISound=(()=>{
    let context, lastMove=-Infinity, sequence=0;
    let generation=soundState().hlmoAudioReset, expiry;
    const cache=new Map();
    const fallback=new Map();
    const voices=new Set();
    let retiring, legacyPlaying, silence, readyAt=0;
    function legacyBusy(){
        return legacyPlaying&&!legacyPlaying.paused&&!legacyPlaying.ended;
    }
    function releaseContext(){
        const old=context;
        context=undefined;
        cache.clear();
        voices.clear();retiring=undefined;
        if(silence){
            try{silence.stop();silence.disconnect()}catch{}
            silence=undefined;
        }
        readyAt=0;
        if(old&&old.state!=='closed'){
            try{old.close().catch(()=>{})}catch{}
        }
    }
    function resetAudio(){
        if(externalSoundWorld)clearTimeout(expiry);
        sequence++;lastMove=-Infinity;
        releaseContext();
        for(const clip of fallback.values()){
            try{clip.pause()}catch{}
        }
        fallback.clear();legacyPlaying=undefined;
    }
    function syncStandby(){
        const state=soundState(), current=state.hlmoAudioReset;
        // Never keep a stream alive through standby or when sounds are off.
        if(current!==generation){
            generation=current;
            resetAudio();
        }else if(state.sounds==='off'&&(context||fallback.size)){
            resetAudio();
        }
    }
    if(!externalSoundWorld&&typeof MutationObserver==='function'){
        new MutationObserver(syncStandby).observe(document.documentElement,
            {attributes:true,attributeFilter:['data-hlmo-audio-reset','data-sounds']});
    }
    if(typeof window!=='undefined')window.addEventListener('pagehide',resetAudio);
    if(externalSoundWorld){
        // Release the warmed audio output before standby and after leaving
        // the page. A short idle timeout avoids retaining a silent stream
        // throughout an entire film.
        document.addEventListener('hlmo:system-modal',resetAudio);
        document.addEventListener('visibilitychange',()=>{if(document.hidden)resetAudio()});
    }
    function warmOutput(active){
        if(!silence){
            // Keep a zero-valued source active in the Web Audio graph. Do not
            // keep reopening the output pipeline for short, isolated cues.
            silence=active.createBufferSource();
            silence.buffer=active.createBuffer(1,128,active.sampleRate);
            silence.loop=true;
            silence.connect(active.destination);
            silence.start();
            readyAt=active.currentTime+coldLead;
        }
    }
    function legacy(name,gain){
        // The HTML audio fallback cannot share the Web Audio mix. Never
        // overlap fallback clips or abruptly rewind one that is still playing.
        if(externalSoundWorld||legacyBusy())return;
        try{
            if(!fallback.has(name))fallback.set(name,new Audio('/static/sounds/'+name+'.wav'));
            const clip=fallback.get(name);
            clip.volume=gain;
            clip.currentTime=0;
            legacyPlaying=clip;
            clip.play().catch(()=>{if(legacyPlaying===clip)legacyPlaying=undefined});
        }catch{legacyPlaying=undefined}
    }
    return function(name){
        // Also check synchronously in case the observer has not run yet.
        syncStandby();
        if(context?.state==='closed')releaseContext();
        const {theme,sounds}=soundState();
        if(sounds==='off'||!Object.hasOwn(soundBanks.classic,name)||legacyBusy())return;
        if(name==='move'){
            const now=performance.now();
            if(now-lastMove<65)return;
            lastMove=now;
        }
        if(externalSoundWorld){clearTimeout(expiry);expiry=setTimeout(resetAudio,3000)}
        const request=++sequence;
        const level=sounds==='quiet' ? .35 : 1;
        const id=Object.hasOwn(soundBanks,theme)?theme:'classic';
        const fallbackGain=id==='midnight'?level:level*softGain;
        try{
            // Favor stable output buffering over minimum requested latency.
            const active=context??=new AudioContext({latencyHint:'balanced'});
            // A browser may defer resume until a later gesture. Never queue old
            // key presses to play together when audio becomes available.
            if(active.state==='suspended'||active.state==='interrupted'){
                const at=performance.now();
                const current=()=>request===sequence&&context===active&&performance.now()-at<180
                    &&soundState().hlmoAudioReset===generation
                    &&soundState().sounds!=='off';
                active.resume().then(()=>{
                    if(current()&&active.state==='running'){
                        readyAt=active.currentTime+coldLead;
                        start(active);
                    }
                }).catch(()=>{
                    if(current()){
                        releaseContext();
                        legacy(name,fallbackGain);
                    }
                });
                return;
            }
            start(active);
        }catch{
            releaseContext();
            legacy(name,fallbackGain);
        }
        function start(active){
            warmOutput(active);
            const key=id+'/'+name;
            if(!cache.has(key)){
                const pcm=renderThemeCue(id,name,active.sampleRate);
                const clip=active.createBuffer(1,pcm.length,active.sampleRate);
                clip.getChannelData(0).set(pcm);
                cache.set(key,clip);
            }
            // Bound the mixed peak even during rapid click/remote bursts.
            // Retire the oldest cue with a short ramp rather than cutting
            // across a nonzero sample. During that ramp, do not pile on tails.
            if(voices.size>=maxVoices){
                if(retiring)return;
                const oldest=voices.values().next().value;
                const end=active.currentTime+releaseSeconds;
                oldest.gain.gain.setValueAtTime(oldest.gain.gain.value,active.currentTime);
                oldest.gain.gain.linearRampToValueAtTime(0,end);
                oldest.source.stop(end);
                retiring=oldest;
                voices.delete(oldest);
            }
            const source=active.createBufferSource(), gain=active.createGain();
            source.buffer=cache.get(key);
            gain.gain.value=level;
            source.connect(gain);
            gain.connect(active.destination);
            const voice={source,gain};
            voices.add(voice);
            source.onended=()=>{
                voices.delete(voice);
                if(retiring===voice)retiring=undefined;
                source.disconnect();gain.disconnect();
            };
            // Schedule ahead of the render deadline; the cold stream gets
            // additional silent preroll before the first audible sample.
            source.start(Math.max(active.currentTime+warmLead,readyAt));
        }
    };
})();

if(!externalSoundWorld)document.addEventListener('click',e=>{
    const button=e.target.closest('button');
    if(button)playUISound((button.id==='back'||button.dataset?.cue==='back')?'back':'select');
},true);
