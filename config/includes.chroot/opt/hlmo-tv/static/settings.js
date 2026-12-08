// SPDX-License-Identifier: GPL-3.0-or-later
function render(c,d){
    details.replaceChildren();
    if(c==='storage')storageMenu(d);
    else if(c==='updates')updatesMenu(d);
    else if(c==='network')networkMenu(d);
    else if(c==='bluetooth')bluetoothMenu(d);
    else if(c==='power')sleepSettings(d);
    else if(c==='display')displayMenu(d);
    else if(c==='ssh')sshMenu(d);
    else if(c==='apps')applicationsMenu(d);
    else if(c==='remote')remoteMenu(d);
    else if(c==='time'){
        heading('Date & time');
        row(details,'Automatic date & time','Synchronize with internet time',d.ntp?'On':'Off',()=>action(c,'ntp',{on:!d.ntp}),'ntp');
        row(details,'Time zone',prettyZone(d.zone),'›',()=>zonePicker(d),'timezone');
        row(details,'24-hour format','Clock display',d.format==='24'?'On':'Off',()=>action(c,'format',{format:d.format==='24'?'12':'24'}),'clock-format');
    }else if(c==='system')systemMenu(d);
    else if(c==='audio'){
        heading('Sound output');
        const output=d.outputs.find(o=>o.id===d.selected);
        row(details,'Output device',output?output.label:'Disconnected audio device','›',()=>choose('Audio output',d.outputs,d.selected,o=>action('audio','output',{output:o})),'audio-output');
        row(details,'Fixed volume','Use the TV or external amplifier for volume control',d.fixed?'On':'Off',()=>action('audio','fixed',{on:!d.fixed}),'fixed-volume');
        heading('Playback volume');
        audioControls(details,d);
        empty(d.available?'Mixer: '+d.control+' · use your remote’s volume buttons anywhere.':'No playback device is available.',details);
        row(details,'Refresh audio settings','','↻',()=>load('audio',true),'audio-refresh');
    }
}
async function watchPairing(){
    if(pairingTimer)return;
    let last='';
    pairingTimer=setInterval(async()=>{
        try{
            const d=await api('/api/settings/pairing');
            if(!d.busy){
                clearInterval(pairingTimer);pairingTimer=null;
                if(promptKind.startsWith('pair'))closePrompt();
                if(category==='bluetooth'&&!$('#settings').hidden)load('bluetooth');
                message(d.error||'Pairing complete');return;
            }
            if(!d.prompt)return;
            const key=JSON.stringify(d.prompt);if(key===last)return;last=key;
            const p=d.prompt;
            const reply=(accept,value='')=>api(endpoint('bluetooth','reply'),{accept,value}).catch(e=>message(e.message));
            if(p.kind==='pin'){
                ask(p.message,false,v=>reply(true,v),()=>reply(false));
                promptKind='pair-pin';return;
            }
            openPrompt('pair',p.message,true);promptCancel=()=>reply(false);
            if(p.kind==='confirm'){
                const a=dialogActions();
                focus(button(a,'Reject',()=>{closePrompt();reply(false)}));
                button(a,'Confirm',()=>{closePrompt();reply(true)});
            }else focus(button(prompt,'Close',()=>closePrompt()));
        }catch(e){message(e.message)}
    },700);
}
// Four-way navigation: rank candidates by directional alignment, then distance.
// The settings sidebar stays independent from the scrolling detail pane.
