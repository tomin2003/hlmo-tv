// SPDX-License-Identifier: GPL-3.0-or-later
function render(c,d){
    details.replaceChildren();
    if(c==='appearance')appearanceMenu(d);
    else if(c==='storage')storageMenu(d);
    else if(c==='updates')updatesMenu(d);
    else if(c==='network')networkMenu(d);
    else if(c==='bluetooth')bluetoothMenu(d);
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
function watchPairing(attempt){
    const send=data=>api(endpoint('bluetooth','reply'),{attempt,...data}).catch(e=>message(e.message));
    let last=null;
    async function poll(){
        if(pairingTimer!==poll)return;
        try{
            const d=await api('/api/settings/pairing');
            if(pairingTimer!==poll)return;
            if(d.attempt!==attempt||!d.busy){
                pairingTimer=null;
                if(promptKind.startsWith('pair'))closePrompt();
                if(category==='bluetooth'&&!$('#settings').hidden)load('bluetooth');
                message(d.attempt!==attempt?'Pairing interrupted':d.error||'Pairing complete');
                indicators();
                return;
            }
            const p=d.prompt;
            const key=p?p.id:0;
            if(last!==key){
                last=key;
                const cancel=()=>send({cancel:true});
                if(!p||p.kind==='display'){
                    openPrompt('pair',p?p.message:'Pairing…',true);
                    promptCancel=cancel;
                    focus(button(prompt,'Cancel',()=>closePrompt(true)));
                }else{
                    const reply=(accept,value='')=>send({id:p.id,accept,value});
                    if(p.kind==='pin'){
                        ask(p.message,false,v=>reply(true,v),()=>reply(false));
                        promptKind='pair-pin';
                    }else{
                        openPrompt('pair',p.message,true);
                        promptCancel=()=>reply(false);
                        const a=dialogActions();
                        focus(button(a,'Reject',()=>closePrompt(true)));
                        button(a,'Confirm',()=>{closePrompt();reply(true)});
                    }
                }
            }
        }catch(e){message(e.message)}
        if(pairingTimer===poll)setTimeout(poll,500);
    }
    pairingTimer=poll;
    poll();
}
