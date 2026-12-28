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
    if(d.protection!==undefined)protectionMenu(d);
    row(details,'Detected connectors',d.outputs.filter(o=>o.connected).length+' connected','›',()=>{
        openPrompt('connectors','Detected connectors');
        const list=el('div',undefined,prompt,'dialog-list');
        for(const o of d.outputs){
            const item=row(list,o.name,o.connected?o.modes.join(' · ')||'No reported resolutions':'No cable detected',o.connected?'Connected':'Disconnected');
            item.tabIndex=0;
        }
        const done=button(dialogActions(),'Close',()=>closePrompt());
        focus(controls(list)[0]||done);
    },'display-connectors');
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
    heading('Screen protection');
    idlePicker(d,'protection','Burn-in protection','Shift launcher pixels and dim idle screens',[
        {id:'off',label:'Off'},
        {id:'standard',label:'Standard',subtitle:'Dim after 2 minutes · black after 6'},
        {id:'oled',label:'Aggressive (OLED)',subtitle:'Dim after 1 minute · black after 3'}
    ]);
    if(d.protection!=='off')toggle('blank','Blank display',d.backlight?
        'Power down supported backlights after 10 min (OLED) or 15 min (Standard)':
        'No backlight control detected. Screen stays black.');
}
function idlePicker(d,key,title,description,options,source='display'){
    const selected=options.find(o=>o.id===d[key]);
    row(details,title,description,selected?.label||'Unavailable',
        ()=>choose(title,options,d[key],value=>action(source,'idle',{key,value})),key);
}
function standbyMenu(d){
    const save=(key,value)=>action('power-settings','idle',{key,value});
    heading('Power & standby');
    const durations=values=>values.map(id=>({id,label:id?id+' min':'Off'}));
    const timer=row(details,'Sleep timer','Enter standby once, even during playback',timerLabel(d.timer),
        ()=>choose('Sleep timer',durations([0,15,30,45,60,90,120]),Number(timer.dataset.minutes),
            value=>save('sleep_timer',value)),'sleep_timer');
    timer.dataset.minutes=d.timer.minutes;
    idlePicker(d,'minutes','Idle standby','After inactivity without playback',durations([0,15,30,60,120]),'power-settings');
    empty('Standby turns off Wi-Fi except during package maintenance. Press any remote key to wake.');
}
function timerLabel(timer){
    if(!timer.minutes)return 'Off';
    return timer.remaining?timer.remaining+' min left':'Standby pending';
}
function updateSleepTimer(timer){
    if(typeof currentSettingsData!=='undefined'&&category==='system'&&currentSettingsData?.power)
        currentSettingsData.power.timer=timer;
    const row=$('#details [data-focus="sleep_timer"]');
    if(!row)return;
    row.dataset.minutes=timer.minutes;
    row.querySelector('.row-value').textContent=timerLabel(timer);
}
