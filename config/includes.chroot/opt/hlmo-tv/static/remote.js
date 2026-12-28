// SPDX-License-Identifier: GPL-3.0-or-later
const remoteLabels={up:'Up',down:'Down',left:'Left',right:'Right',ok:'OK / Select',back:'Back',home:'Home',volume_up:'Volume up',volume_down:'Volume down',mute:'Mute',power:'Power menu',keyboard:'On-screen keyboard'};
let remoteDevice='';
async function learnRemote(actionName){
    openPrompt('learn','Preparing remote…',true);
    el('p','Waiting for the selected input device (15 seconds).',prompt,'sub');
    const cancel=()=>api(endpoint('remote','cancel'),{}).catch(()=>{});
    promptCancel=cancel;
    focus(button(prompt,'Cancel',()=>closePrompt(true)));
    try{
        await api(endpoint('remote','learn'),{device:remoteDevice,action:actionName});
        if(promptKind!=='learn'){await cancel();return}
        prompt.querySelector('h2').textContent='Press '+remoteLabels[actionName]+' on your remote';
        for(let i=0;i<120&&promptKind==='learn';i++){
            await new Promise(resolve=>setTimeout(resolve,500));
            const r=await api(endpoint('remote'));
            if(promptKind!=='learn')return;
            if(r.learning?.raw&&!r.learning.released){
                prompt.querySelector('h2').textContent='Release the captured button';
                continue;
            }
            if(r.learning?.released){
                openPrompt('review',r.learning.button||'Linux key '+r.learning.raw,true);
                promptCancel=cancel;
                el('p',r.learning.conflict?'Replace assignment to '+remoteLabels[r.learning.conflict]+'?':'Assign to '+remoteLabels[actionName]+'?',prompt,'sub');
                focus(button(prompt,'Cancel',()=>closePrompt(true)));
                button(prompt,'Save',()=>{closePrompt();action('remote','save',{replace:!!r.learning.conflict})});
                return;
            }
            if(!r.learning){
                closePrompt();refreshSettings('remote-device');return;
            }
        }
    }catch(e){closePrompt();showFailure(e.message)}
}
function remoteMenu(d){
    heading('Button mapping');
    if(!remoteDevice||!d.devices.some(x=>x.id===remoteDevice))remoteDevice=d.mapping.device||'';
    const selected=d.devices.find(x=>x.id===remoteDevice);
    row(details,'Input device',selected?selected.name:'None · default controls','›',()=>choose('Select remote',[{id:'',label:'None · default controls'},...d.devices.map(o=>({id:o.id,label:o.name,subtitle:o.aliases?.length>1?o.aliases.length+' related input interfaces':''}))],remoteDevice,id=>{remoteDevice=id;if(!id)action('remote','clear');else refreshSettings('remote-device')}),'remote-device');
    row(details,'Refresh input devices','Reconnect a USB or Bluetooth remote to see it here','↻',()=>refreshSettings('remote-refresh'),'remote-refresh');
    if(selected){
        for(const a of d.actions){
            const mapped=d.mapping.device===remoteDevice&&d.mapped[a];
            row(details,remoteLabels[a]||a,mapped||'Press to learn','›',()=>{
                if(!mapped){learnRemote(a);return}
                openPrompt('mapping',remoteLabels[a]||a,true);
                focus(button(prompt,'Learn new button',()=>{closePrompt();learnRemote(a)}));
                button(prompt,'Clear assignment',()=>{closePrompt();action('remote','reset',{action:a})});
                button(prompt,'Cancel',()=>closePrompt());
            },'remote:'+a);
        }
    }
    row(details,'Hold Back for Home','Managed remote · hold duration',(d.hold/1000)+' s',()=>choose('Hold Back duration',[1000,1500,2000,3000].map(n=>({id:String(n),label:n/1000+' seconds'})),String(d.hold),v=>action('remote','hold',{ms:Number(v)})));
    row(details,'Reset button mapping','Restore native input behavior','›',()=>confirmDialog('Reset remote mapping?','All learned buttons will be cleared.',()=>{remoteDevice='';action('remote','clear')}),'remote-clear');
    empty('Release the captured button before saving. Bluetooth media remotes use controlled input automatically. Keep a separate keyboard available during mapping.');
}
async function recoveryMenu(){
    try{
        const d=await api('/api/recovery');
        if(!d.title)return;
        openPrompt('recovery',d.title);prompt.className='recovery';
        el('p',d.detail||'The application could not be opened.',prompt,'sub');
        const a=dialogActions();
        if(['Jellyfin','YouTube'].includes(d.app))button(a,'Retry',()=>{closePrompt();message('Opening '+d.app+'…',true);api('/api/launch',{app:d.app}).catch(e=>showFailure(e.message))});
        button(a,'Network settings',()=>openSettings('network'));
        if(d.app==='Jellyfin')button(a,'Jellyfin settings',()=>openSettings('apps'));
        focus(button(a,'Home',()=>home()));
    }catch(e){showFailure(e.message)}
}
