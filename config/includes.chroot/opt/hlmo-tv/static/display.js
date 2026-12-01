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
    heading('Detected connectors');
    for(const o of d.outputs)row(details,o.name,o.connected?o.modes.length+' supported resolutions':'No cable detected',o.connected?'Connected':'Disconnected');
    empty('Changes are tested temporarily. Confirm when the picture is visible, or wait 20 seconds to revert.');
}
async function watchDisplay(){
    let seen=false;
    for(let i=0;i<35;i++){
        try{
            const d=await api(endpoint('display'));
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
