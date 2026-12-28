// SPDX-License-Identifier: GPL-3.0-or-later
function sectionBack(title){
    const back=row(details,'‹ Back',title,'',leaveSettingsSection,'section-back');
    back.classList.add('section-back');back.dataset.cue='back';
}
function sectionData(d,title,renderSection,key){
    if(d&&!d.error){renderSection(d);return}
    heading(title);empty(d?.error||'Status unavailable');
    row(details,'Retry','','↻',()=>refreshSettings(key),key);
}
function soundMenu(d){
    heading('Sound output');
    const output=d.outputs.find(o=>o.id===d.selected);
    row(details,'Output device',output?output.label:'Disconnected audio device','›',()=>choose('Audio output',d.outputs,d.selected,o=>action('audio','output',{output:o})),'audio-output');
    row(details,'Fixed volume','Use the TV or external amplifier for volume control',d.fixed?'On':'Off',()=>action('audio','fixed',{on:!d.fixed}),'fixed-volume');
    heading('Playback volume');
    audioControls(details,d);
    empty(d.available?'Mixer: '+d.control+' · use your remote’s volume buttons anywhere.':'No playback device is available.',details);
    row(details,'Refresh audio settings','','↻',()=>refreshSettings('audio-refresh'),'audio-refresh');
}
let firstBootActive=false;
let firstBootFinishing=false;
let firstBootRun=0;
function exitFirstBoot(){
    firstBootRun++;firstBootActive=false;
    delete document.documentElement.dataset.firstBoot;
    promptCancel=null;home();
}
async function finishFirstBoot(){
    if(firstBootFinishing)return;
    firstBootFinishing=true;firstBootRun++;
    try{
        await api(endpoint('first-boot','complete'),{confirmed:true});
        exitFirstBoot();
    }catch(e){
        const status=prompt.querySelector('.setup-status');
        if(status)status.textContent=e.message;else showFailure(e.message);
    }
    finally{firstBootFinishing=false}
}
function startFirstBoot(){
    if(document.documentElement.dataset.firstBoot!=='pending')return;
    firstBootActive=true;
    openPrompt('first-boot','Welcome to HLMO TV');
    prompt.classList.add('first-boot');
    const icon=el('img',undefined,prompt,'setup-icon');
    icon.src=$('#bt-icon').src;icon.alt='';
    el('h3','Connect your remote',prompt);
    el('p','Put your Bluetooth remote in pairing mode. HLMO TV will discover and connect to it automatically.',prompt,'sub');
    const state=el('p','Searching for your remote…',prompt,'setup-status');
    state.setAttribute('role','status');
    state.setAttribute('aria-live','polite');
    const actions=dialogActions();
    const retry=button(actions,'Try again',()=>search());
    retry.hidden=true;
    const manual=button(actions,'Manual setup',async()=>{
        if(firstBootFinishing)return;
        firstBootFinishing=true;firstBootRun++;
        state.textContent='Stopping automatic search…';
        try{
            await api(endpoint('first-boot','stop'),{});
            promptCancel=null;openSettings('accessories');
        }catch(e){state.textContent=e.message;retry.hidden=false}
        finally{firstBootFinishing=false}
    });
    const skip=button(actions,'Skip for now',finishFirstBoot);
    promptCancel=finishFirstBoot;
    focus(skip);
    async function search(){
        if(firstBootFinishing)return;
        const run=++firstBootRun;
        retry.hidden=true;
        state.textContent='Searching for your remote…';
        const current=()=>run===firstBootRun&&firstBootActive;
        async function display(d){
            if(!current())return;
            if(d.phase==='paired'||!d.pending){
                state.textContent=d.name?'Connected to '+d.name+'!':'Remote setup complete.';
                // No confirmation button required, even after pairing.
                setTimeout(()=>{if(current())exitFirstBoot()},1200);
                return;
            }
            if(d.phase==='manual'||d.phase==='timeout'||d.phase==='idle'){
                state.textContent=d.error||'Automatic setup stopped. Try again or pair manually.';
                retry.hidden=false;
                return;
            }
            state.textContent=d.phase==='pairing'?'Connecting to '+d.name+'…':'Searching for your remote…';
            setTimeout(poll,750);
        }
        async function poll(){
            if(!current())return;
            try{await display(await api(endpoint('first-boot')))}
            catch(e){if(current()){state.textContent=e.message;retry.hidden=false}}
        }
        try{await display(await api(endpoint('first-boot','start'),{}))}
        catch(e){if(current()){state.textContent=e.message;retry.hidden=false}}
    }
    search();
}
function render(c,d,section=''){
    details.replaceChildren();
    if(section){
        sectionBack({remote:'Remotes & accessories',advanced:'Network & Internet',resets:'System',diagnostics:'System'}[section]);
        if(section==='remote')sectionData(d.remote,'Remote configuration',remoteMenu,'remote-retry');
        else if(section==='advanced')sectionData(d.advanced,'Advanced networking',a=>advancedNetworkMenu(a,d.network),'advanced-retry');
        else if(section==='resets')sectionData(d.system?.storage,'Reset options',resetMenu,'reset-retry');
        else if(section==='diagnostics')sectionData(d.system,'Diagnostics',diagnosticsMenu,'diagnostics-retry');
        return;
    }
    if(c==='preferences'){appearanceMenu(d.appearance);timeMenu(d.time);applicationsMenu(d.apps);}
    else if(c==='updates')updatesMenu(d);
    else if(c==='network'){
        sectionData(d.network,'Connections',networkMenu,'network-retry');
        if(!d.network||d.network.error)advancedNetworkLink();
    }else if(c==='accessories'){
        if(firstBootActive){
            heading('First setup · Bluetooth remote');
            empty('Turn Bluetooth on, discover your remote and pair it. Test the arrow and OK buttons before continuing.');
            row(details,'Continue to Home','You can pair or map a remote later','›',finishFirstBoot,'setup-done');
        }
        heading('Input');
        const selected=d.remote?.devices?.find(x=>x.id===d.remote.mapping?.device);
        row(details,'Remote configuration',selected?.name||'Button mapping and input settings','›',()=>showSettingsSection('remote','remote-config'),'remote-config');
        heading('Bluetooth');
        bluetoothMenu(d.bluetooth||{available:false});
    }else if(c==='display'){
        sectionData(d.display,'Display output',displayMenu,'display-retry');
        sectionData(d.audio,'Sound output',soundMenu,'audio-retry');
        heading('Interface sounds');menuSounds(d.appearance);
    }else if(c==='system'){
        sectionData(d.system,'System information',systemMenu,'system-retry');
        sectionData(d.power,'Power & standby',standbyMenu,'power-retry');
        if(d.system&&!d.system.error){
            storageMenu(d.system.storage);
            heading('Advanced');
            row(details,'Diagnostics','Graphics, video decoding and service warnings','›',()=>showSettingsSection('diagnostics','system-diagnostics'),'system-diagnostics');
            row(details,'Reset options','Application data, preferences and factory reset','›',()=>showSettingsSection('resets','system-resets'),'system-resets');
        }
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
                if(category==='accessories'&&!$('#settings').hidden)refreshSettings();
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
