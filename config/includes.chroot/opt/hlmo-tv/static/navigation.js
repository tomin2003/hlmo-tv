// SPDX-License-Identifier: GPL-3.0-or-later
function spatial(current,candidates,key){
    const horizontal=key==='ArrowLeft'||key==='ArrowRight';
    const sign=(key==='ArrowLeft'||key==='ArrowUp')?-1:1;
    function rect(b){
        const r=b.getBoundingClientRect();
        return horizontal?[r.left,r.right,r.top,r.bottom]:[r.top,r.bottom,r.left,r.right];
    }
    const [a,b,c,d]=rect(current);
    let best=null,bestScore=Infinity;
    for(const candidate of candidates){
        if(candidate===current)continue;
        const [x,y,u,v]=rect(candidate);
        const primary=sign*((x+y)-(a+b))/2;
        if(primary<2)continue;
        const gap=Math.max(0,sign>0?x-b:a-y);
        const perpendicular=Math.abs((u+v-c-d)/2);
        const overlap=Math.min(d,v)-Math.max(c,u);
        const score=gap+primary*.15+perpendicular*(overlap>0?.35:1.8)+(overlap>0?0:60);
        if(score<bestScore){best=candidate;bestScore=score}
    }
    return best;
}
function navigate(key) {
    const current=document.activeElement;
    let list=controls();
    if(!list.includes(current)){focus(list[0]);return}
    const keyboard=prompt.querySelector('.keys');
    if(keyboard&&keyboard.contains(current)){
        const keys=controls(keyboard), i=keys.indexOf(current), col=i%10;
        const step={ArrowLeft:-1,ArrowRight:1,ArrowUp:-10,ArrowDown:10}[key];
        if(key==='ArrowLeft'||key==='ArrowRight'){
            if((key==='ArrowLeft'&&col>0)||(key==='ArrowRight'&&col<9&&i+1<keys.length))focus(keys[i+step]);
            return;
        }
        if(key==='ArrowUp'){
            focus(i>=10?keys[i-10]:prompt.querySelector('input'));return;
        }
        if(i+10<keys.length){focus(keys[i+10]);return;}
        if(Math.floor(i/10)<Math.floor((keys.length-1)/10)){focus(keys[keys.length-1]);return;}
        focus(spatial(current,controls(prompt.querySelector('.dialog-actions')),key));return;
    }
    if(keyboard&&current===prompt.querySelector('input')&&key==='ArrowDown'){
        focus(controls(keyboard)[0]);return;
    }
    if(prompt.hidden&&!$('#settings').hidden){
        const inCat=$('#categories').contains(current),inDetails=details.contains(current);
        if(inCat&&key==='ArrowRight'){
            const name=current.dataset.category;
            if(name&&name!==category){load(name,true,true);return}
            focus(controls(details)[0]);return;
        }
        if(inDetails&&key==='ArrowLeft'){
            const left=spatial(current,controls(details),key);
            if(left){focus(left);return}
            if(typeof leaveSettingsSection==='function'&&leaveSettingsSection())return;
            focus($('[data-category="'+category+'"]'));return;
        }
        if(inCat&&key==='ArrowDown')list=controls($('#categories'));
        if(inCat&&key==='ArrowUp'){
            const target=spatial(current,controls($('#categories')),key);
            if(target){focus(target);return}
            list=controls($('header'));
        }
        // A read-only tail may extend beyond the final actionable row.
        // On the way back, reveal that row before moving focus upward.
        if(inDetails&&key==='ArrowUp'&&current.getBoundingClientRect().bottom<=details.getBoundingClientRect().top){
            focus(current);return;
        }
        if(inDetails&&['network','system','preferences','updates','display','accessories'].includes(category)&&['ArrowUp','ArrowDown'].includes(key)){
            const rows=controls(details),i=rows.indexOf(current);
            const next=i+(key==='ArrowUp'?-1:1);
            if(next>=0&&next<rows.length){focus(rows[next]);if(next===0)details.scrollTop=0;return}
        }
        if(inDetails&&key==='ArrowUp'&&current===controls(details)[0]&&details.scrollTop>0){details.scrollTop=0;return}
        if(inDetails&&['ArrowDown','ArrowUp','ArrowRight'].includes(key)){
            const target=spatial(current,controls(details),key);
            if(target){focus(target);return}
            if(key==='ArrowDown'){
                // Keep read-only connector/status information reachable
                // without making it an actionable or disabled control.
                details.scrollTop+=Math.max(1,Math.floor(details.clientHeight*.75));
                return;
            }
            if(key==='ArrowUp')list=controls($('header'));else return;
        }
    }
    const target=spatial(current,list,key);if(target)focus(target);
}
$$('[data-app]').forEach(b=>b.onclick=()=>{message('Opening '+b.dataset.app+'…',true);api('/api/launch',{app:b.dataset.app}).catch(e=>showFailure(e.message))});
$('#settings-button').onclick=()=>{$('#home').hidden=true;$('#settings').hidden=false;load('network');focus($('[data-category="network"]'))};
$$('[data-category]').forEach(b=>b.onclick=()=>load(b.dataset.category,true));
$('#back').onclick=home;
$('#audio-button').onclick=audioDialog;
$('#power-button').onclick=powerMenu;
document.addEventListener('keydown',e=>{
    if(['Escape','BrowserBack','GoBack'].includes(e.key)){
        e.preventDefault();
        if(!prompt.hidden){
            playUISound('back');
            if(promptKind==='zone'&&promptCancel){const back=promptCancel;back()}
            else closePrompt(true);
        }else if(!$('#settings').hidden&&details.contains(document.activeElement)){
            const before=document.activeElement;
            if(leaveSettingsSection()){playUISound('back');return;}
            focus($('[data-category="'+category+'"]'));
            if(document.activeElement!==before)playUISound('back');
        }else if(!$('#settings').hidden){home();playUISound('back')}
        return;
    }
    if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){
        e.preventDefault();
        const before=document.activeElement;
        navigate(e.key);
        if(document.activeElement!==before)playUISound('move');
        return;
    }
    if(e.key==='Tab'&&!prompt.hidden){
        e.preventDefault();const list=controls();const i=list.indexOf(document.activeElement);
        if(list.length)focus(list[(i+(e.shiftKey?-1:1)+list.length)%list.length]);
        return;
    }
    if(promptKind==='input'||promptKind==='pair-pin'){
        const input=prompt.querySelector('input');
        if(input&&document.activeElement!==input){
            if(e.key==='Backspace'){e.preventDefault();input.value=input.value.slice(0,-1)}
            else if(e.key.length===1&&e.key!==' '&&!e.ctrlKey&&!e.altKey&&!e.metaKey){e.preventDefault();input.value+=e.key}
        }
    }
});
let indicatorPolling=false;
async function indicators(){
    if(indicatorPolling)return;
    indicatorPolling=true;
    try{
        const d=await api(endpoint('indicators'));
        const wifi=$('#wifi-icon'), bt=$('#bt-icon');
        wifi.hidden=!d.wifi_available;
        const strength=d.wifi_signal==null?'unknown':d.wifi_signal>=75?3:d.wifi_signal>=45?2:1;
        wifi.src='/static/icons/wifi-'+(d.wifi?strength:d.wifi_enabled===false?'off':'idle')+'.svg';
        wifi.alt=wifi.title=d.wifi?'Wi-Fi connected'+(d.wifi_signal==null?'':' ('+d.wifi_signal+'%)'):d.wifi_enabled===false?'Wi-Fi off':d.wifi_enabled===true?'Wi-Fi disconnected':'Wi-Fi status unavailable';
        $('#ethernet-icon').hidden=!d.ethernet;
        bt.hidden=!d.bt_available;
        bt.src='/static/icons/bluetooth-'+(d.bt_connected?'connected':d.bluetooth===false?'off':'idle')+'.svg';
        bt.classList.toggle('radio-busy',!!d.bt_busy);
        bt.alt=bt.title=d.bt_busy?'Bluetooth discovering':d.bt_connected?'Bluetooth connected':d.bluetooth===false?'Bluetooth off':d.bt_connected===null?'Bluetooth connection status unavailable':'Bluetooth on';
        $('#clock').textContent=d.clock;
        updateHintSource(d.hint_source);
        if(d.timer)updateSleepTimer(d.timer);
    }catch(e){}
    finally{indicatorPolling=false}
}
let volumePolling=false,nativeVolume=false,lastVolumePoll=0,volumeRevision=0;
async function updateVolume(){
    if(volumePolling)return;
    lastVolumePoll=performance.now();
    volumePolling=true;
    const revision=volumeRevision;
    try{const state=await api(endpoint('volume'));if(revision===volumeRevision)updateAudioButton(state)}catch(e){}
    finally{volumePolling=false}
}
indicators();updateVolume();setInterval(indicators,2500);
window.addEventListener('hlmo-volume-state',e=>{
    try{updateAudioButton(JSON.parse(e.detail));nativeVolume=true;volumeRevision++;lastVolumePoll=performance.now()}catch(error){}
});
// Native events are immediate; the cached endpoint covers ordinary browsers
// and any WebKit configuration where the isolated event cannot be delivered.
setInterval(()=>{if(!nativeVolume||performance.now()-lastVolumePoll>=3000)updateVolume()},150);
focus($('[data-app="YouTube"]'));
const initial=new URLSearchParams(location.search);
if(initial.get('settings')==='display'){openSettings('display');watchDisplay()}
else if(initial.get('settings')==='audio')openSettings('audio');
else if(initial.has('recovery'))recoveryMenu();
else startFirstBoot();
