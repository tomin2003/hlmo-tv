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
    aqua: {
        move:   [[0,89,355,.17,825,4],[4,50,710,.035,1650]],
        select: [[0,117,320,.17,755,4],[69,162,560,.14,1280,5],[90,115,1490,.024,1740]],
        back:   [[0,102,665,.14,385,4],[58,137,383,.14,240,6]]
    },
    aero: {
        move:   [[0,74,610,.12,1090,3],[10,75,1568,.04]],
        select: [[0,88,465,.14,813],[42,115,784,.1,1160],[92,204,1319,.079,1319,6],[99,125,1976,.029]],
        back:   [[0,97,1175,.086,988],[49,129,830,.115,552],[52,145,415,.075,276]]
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
    sakura: {
        move:   [[0,98,988,.09,988,5],[0,72,2016,.021,2016,3]],
        select: [[0,163,880,.088,880,5],[0,92,1795,.022],[64,209,1109,.077,1109,6],
                 [126,257,1319,.061,1319,8],[127,142,2691,.012]],
        back:   [[0,130,988,.086,988,4],[72,210,740,.09,740,8],[75,120,1509,.016]]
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

const playUISound=(()=>{
    let context, lastMove=-Infinity, sequence=0;
    const cache=new Map();
    const fallback=new Map();
    function legacy(name,gain){
        if(!fallback.has(name))fallback.set(name,new Audio('/static/sounds/'+name+'.wav'));
        const clip=fallback.get(name);
        clip.volume=gain;
        clip.currentTime=0;
        clip.play().catch(()=>{});
    }
    return function(name){
        const {theme,sounds}=document.documentElement.dataset;
        if(sounds==='off'||!Object.hasOwn(soundBanks.classic,name))return;
        if(name==='move'){
            const now=performance.now();
            if(now-lastMove<65)return;
            lastMove=now;
        }
        const request=++sequence;
        const level=sounds==='quiet' ? .35 : 1;
        const id=Object.hasOwn(soundBanks,theme)?theme:'classic';
        try{
            context??=new AudioContext({latencyHint:'interactive'});
            // A browser may defer resume until a later gesture. Never queue old
            // key presses to play together when audio becomes available.
            if(context.state==='suspended'){
                const at=performance.now();
                context.resume().then(()=>{
                    if(request===sequence&&performance.now()-at<180&&context.state==='running'
                       &&document.documentElement.dataset.sounds!=='off')start();
                }).catch(()=>{});
                return;
            }
            start();
        }catch{
            legacy(name,level);
        }
        function start(){
            const key=id+'/'+name;
            if(!cache.has(key)){
                const pcm=renderCue(soundBanks[id][name],context.sampleRate);
                const clip=context.createBuffer(1,pcm.length,context.sampleRate);
                clip.getChannelData(0).set(pcm);
                cache.set(key,clip);
            }
            const source=context.createBufferSource(), gain=context.createGain();
            source.buffer=cache.get(key);
            gain.gain.value=level;
            source.connect(gain);
            gain.connect(context.destination);
            source.onended=()=>{source.disconnect();gain.disconnect()};
            source.start();
        }
    };
})();

document.addEventListener('keydown',e=>{
    if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))playUISound('move');
    else if(['Escape','BrowserBack','GoBack'].includes(e.key))playUISound('back');
});
document.addEventListener('click',e=>{
    const button=e.target.closest('button');
    if(button)playUISound(button.id==='back'?'back':'select');
},true);
