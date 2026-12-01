// SPDX-License-Identifier: GPL-3.0-or-later
function audioVisual(parent,d){
    const label=el('p',d.fixed?'Fixed volume · TV controls volume':d.available?(d.muted?'Muted · ':'Volume · ')+d.level+'%':'No adjustable playback mixer',parent,'sub');
    label.classList.add('audio-label');
    const meter=el('div',undefined,parent,'volume-meter');
    const fill=el('span',undefined,meter);fill.style.width=(d.level||0)+'%';
    return {label,fill};
}
function setAudioVisual(v,d) {
    v.label.textContent=d.fixed?'Fixed volume · TV controls volume':d.available?(d.muted?'Muted · ':'Volume · ')+d.level+'%':'No adjustable playback mixer';
    v.fill.style.width=(d.level||0)+'%';
}
function updateAudioButton(d){
    $('#volume-label').textContent=d.fixed?'Fixed':d.available?(d.muted?'Muted':d.level+'%'):'Volume';
    for(const parent of [details,prompt]){
        const label=parent.querySelector('.audio-label'),fill=parent.querySelector('.volume-meter span');
        if(label&&fill)setAudioVisual({label,fill},d);
        const mute=parent.querySelector('[data-focus="volume:mute"]');
        if(mute)mute.textContent=d.muted?'Unmute':'Mute';
        for(const b of $$('[data-focus^="volume:"]',parent))b.disabled=!d.available||d.fixed;
    }
}
async function audioOp(a,visual){
    try{
        const d=await api(endpoint('audio',a),{});
        if(visual)setAudioVisual(visual,d);updateAudioButton(d);
    }catch(e){message(e.message)}
}
function audioControls(parent,d){
    const v=audioVisual(parent,d), actions=el('div',undefined,parent,'dialog-actions');
    for(const [label,a] of [['−','down'],[d.muted?'Unmute':'Mute','mute'],['+','up']]){
        button(actions,label,()=>audioOp(a,v),'volume:'+a).disabled=!d.available||d.fixed;
    }
    return actions;
}
async function audioDialog(){
    openPrompt('audio','Volume',true);
    const waiting=empty('Reading audio mixer…',prompt);
    const close=button(prompt,'Close',()=>closePrompt());focus(close);
    try{
        const d=await api(endpoint('audio'));
        if(promptKind!=='audio'||!waiting.isConnected)return;
        waiting.remove();close.remove();
        const actions=audioControls(prompt,d);
        button(prompt,'Close',()=>closePrompt());
        focus(controls(actions)[0]||controls(prompt)[0]);updateAudioButton(d);
    }catch(e){if(waiting.isConnected)waiting.textContent=e.message}
}
