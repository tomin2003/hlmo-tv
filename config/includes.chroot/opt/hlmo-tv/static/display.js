// SPDX-License-Identifier: GPL-3.0-or-later
async function requestDisplay(output,mode){
    closePrompt();message('Applying display mode…',true);
    try{await api(endpoint('display','preview'),{output,mode})}
    catch(e){showFailure(e.message)}
}
function displayMenu(d){
    heading('Display output');
    const opts=[{id:'auto',label:'Automatic · prefer HDMI',subtitle:'Preferred connected display'}].concat(d.outputs.filter(x=>x.connected).map(o=>({id:o.id,label:o.name,subtitle:o.id})));
    const selected=opts.find(o=>o.id===d.selected);
    row(details,'Output',selected?selected.label:'Previously selected output unavailable','›',()=>choose('Select display',opts,d.selected,o=>requestDisplay(o,'auto')),'display-output');
    const connected=d.outputs.filter(o=>o.connected&&(d.selected==='auto'||o.id===d.selected));
    const modes=connected.length?connected[0].modes.filter(m=>connected.every(o=>o.modes.includes(m))):[];
    const modeOpts=[{id:'auto',label:'Automatic / preferred'}].concat(modes.concat(d.rates||[]).map(m=>({id:m,label:m.replace('x',' × ').replace('@',' @ ') +(m.includes('@')?' Hz':'')})));
    row(details,'Resolution',d.mode==='auto'?'Automatic / preferred':d.mode,'›',()=>choose('Display resolution',modeOpts,d.mode,m=>requestDisplay(d.selected,m)),'display-mode');
    if(d.remotes)protectionMenu(d);
    heading('Detected connectors');
    for(const o of d.outputs)row(details,o.name,o.connected?o.modes.length+' supported resolutions':'No cable detected',o.connected?'Connected':'Disconnected');
    empty('Changes are tested temporarily. Confirm when the picture is visible, or wait 20 seconds to revert.');
}
async function watchDisplay(){
    let seen=false;
    for(let i=0;i<35;i++){
        try{
            const d=await api(endpoint('display')+'?preview=1');
            if(!d.preview){if(seen&&promptKind==='display-preview')closePrompt();if(seen||i>4)return}
            else if(d.remaining>0){
                if(!seen){
                    seen=true;openPrompt('display-preview','Keep this display setting?',true);
                    el('p','',prompt,'sub').id='display-countdown';
                    const a=dialogActions();
                    focus(button(a,'Revert',async()=>{await api(endpoint('display','revert'),{});closePrompt()}));
                    button(a,'Keep',async()=>{try{await api(endpoint('display','confirm'),{});closePrompt();load('display',true)}catch(e){showFailure(e.message)}});
                    promptCancel=()=>api(endpoint('display','revert'),{}).catch(()=>{});
                }
                const p=$('#display-countdown');if(p)p.textContent='Reverting automatically in '+d.remaining+' seconds.';
            }
        }catch(e){}
        await new Promise(resolve=>setTimeout(resolve,800));
    }
}

function protectionMenu(d){
    const save=(key,value)=>action('display','idle',{key,value});
    const toggle=(key,title,description)=>row(details,title,description,d[key]?'On':'Off',()=>save(key,!d[key]),key);
    function picker(key,title,description,options){
        const selected=options.find(o=>o.id===d[key]);
        row(details,title,description,selected?.label||'Unavailable',
            ()=>choose(title,options,d[key],value=>save(key,value)),key);
    }
    heading('Screen protection');
    picker('protection','Burn-in protection','Shift launcher pixels and dim idle screens',[
        {id:'off',label:'Off'},
        {id:'standard',label:'Standard',subtitle:'Dim after 2 minutes · black after 6'},
        {id:'oled',label:'Aggressive (OLED)',subtitle:'Dim after 1 minute · black after 3'}
    ]);
    if(d.protection!=='off')toggle('blank','Blank display',d.backlight?
        'Power down supported backlights after 10 min (OLED) or 15 min (Standard)':
        'No backlight control detected. Screen stays black.');
    heading('Sleep and wake');
    toggle('manual','Manual suspend','Allow Suspend from the power menu');
    picker('minutes','Automatic suspend','Idle time without playback · test wake first',
        [0,15,30,60,120].map(id=>({id,label:id?id+' min':'Off'})));
    picker('wake_remote','Bluetooth wake','Paired, trusted BLE input devices only',
        [{id:'',label:'Off'},...d.remotes]);
    const current=d.remotes.find(r=>r.id===d.wake_remote);
    if(d.sleep_mode && d.sleep_modes.length>1){
        const labels={s2idle:'Suspend to idle (s2idle)',shallow:'Light suspend (shallow)',deep:'Suspend to RAM (S3/deep)'};
        picker('sleep_mode','Sleep mode','Applies to manual and automatic suspend until reboot',
            d.sleep_modes.map(id=>({id,label:labels[id]})));
    }else row(details,'Sleep modes',d.modes);
    if(current)row(details,'Remote status',current.subtitle);
    empty([d.sleepStatus,d.wakeStatus,'Remote wake depends on firmware. Use the physical power button if needed.'].filter(Boolean).join(' · '));
    row(details,'Refresh wake status','','↻',()=>load('display',true),'wake-refresh');
}
