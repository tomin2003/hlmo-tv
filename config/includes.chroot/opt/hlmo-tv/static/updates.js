// SPDX-License-Identifier: GPL-3.0-or-later
function packageLabel(s){
    return s.running?'Updating…':s.available==null?'Unknown':s.available+' updatable';
}
function updatePhase(s){
    if(!s.running)return s.error?'Failed':s.phase==='complete'?'Completed':'Idle';
    return {preparing:'Preparing',network:'Connecting to network',refreshing:'Refreshing package lists',
        upgrading:'Installing upgrades',finishing:'Finishing'}[s.phase]||'Starting…';
}
function updateSummary(s){
    if(s.upgraded==null||s.installed_packages==null)return 'Not verified';
    if(!s.upgraded&&!s.installed_packages)return 'No packages changed';
    return s.upgraded+' upgraded · '+s.installed_packages+' newly installed';
}
function runLabel(s){
    if(!s.started)return 'No recorded run';
    return (s.kind==='automatic'?'Scheduled':'Manual')+' · '+s.started.replace('T',' ').slice(0,19);
}
function recordedTime(value){return value?value.replace('T',' ').slice(0,19):'No recorded run'}
function updateField(name,title,subtitle,value){
    const item=row(details,title,subtitle,value);
    item.dataset.updateField=name;
    return item;
}
function updatesMenu(s){
    heading('System package updates');
    if(s.temporary)empty('Package changes and the schedule last until you restart this live session.');
    const policy=row(details,'Unattended updates',s.protected?'Live boot packages are protected':'Debian packages, including security fixes',s.automatic?'On':'Off',s.enabled?()=>action('updates','automatic',{on:policy.querySelector('.row-value').textContent!=='On'}):null,'update-automatic');
    policy.dataset.updateField='automatic';
    updateField('available','Available packages','From cached APT lists; refresh to check for new packages',packageLabel(s));
    if(s.enabled){
        const manual=row(details,'Update now','Refresh apt lists, then install available upgrades',s.running?'Updating…':'›',()=>{
            if(manual.dataset.running==='true')return;
            confirmDialog('Update Debian packages?','Refresh APT and install available upgrades. Updates run in the background without automatic reboot.',()=>action('updates','start',{confirmed:true}),'Update');
        },'update-now');
        manual.dataset.updateField='manual';
        manual.disabled=Boolean(s.running);
        manual.dataset.running=String(s.running);
        row(details,'Update schedule',s.date?'Once on '+s.date:'Every day, local time',s.time,
            ()=>schedulePicker(s.time,s.date,(time,date)=>action('updates','schedule',{time,date})), 'update-time');
    }else{
        empty('The root filesystem is read-only.');
    }
    heading('Maintenance status');
    updateField('state','Update service',s.error||'Package update status',updatePhase(s));
    updateField('run','Last attempted run','',runLabel(s));
    updateField('refresh','Last successful apt update','Package lists refreshed',recordedTime(s.last_refresh));
    updateField('upgrade','Last successful apt upgrade','Upgrade command completed',recordedTime(s.last_upgrade));
    updateField('changes','Packages changed','Verified against installed package versions',updateSummary(s));
    updateField('counts','Eligible packages before / after','After refresh / after installation',
        (s.before??'Unknown')+' / '+(s.remaining??'Unknown'));
    updateField('last','Last successful update','Entire transaction completed',recordedTime(s.last));
    updateField('reboot','Restart required','',s.reboot?'Yes':'No');
    row(details,'Recent update log','APT and unattended-upgrade output','›',async()=>{
        const g=generation;
        try{
            const data=await api(endpoint('update-log'));
            if(g!==generation||category!=='updates'||!prompt.hidden)return;
            openPrompt('update-log','Recent package update output');
            const list=el('div',undefined,prompt,'dialog-list');
            if(!data.lines.length)empty('No recorded output.',list);
            for(const line of data.lines){const r=el('div',line,list,'log-row');r.tabIndex=0;}
            const done=button(dialogActions(),'Close',()=>closePrompt());
            focus(controls(list)[0]||done);
        }catch(e){if(g===generation)showFailure(e.message)}
    },'update-log');
    row(details,'Refresh update status','', '↻',()=>load('updates',true),'update-refresh');
}
function updatePackageRows(s){
    const set=(name,value)=>{
        const field=details.querySelector('[data-update-field="'+name+'"] .row-value');
        if(field)field.textContent=value;
    };
    set('automatic',s.automatic?'On':'Off');
    set('available',packageLabel(s));set('manual',s.running?'Updating…':'›');
    const manual=details.querySelector('[data-update-field="manual"]');
    if(manual){manual.disabled=Boolean(s.running);manual.dataset.running=String(s.running)}
    set('state',updatePhase(s));set('run',runLabel(s));
    set('refresh',recordedTime(s.last_refresh));set('upgrade',recordedTime(s.last_upgrade));
    set('changes',updateSummary(s));set('counts',(s.before??'Unknown')+' / '+(s.remaining??'Unknown'));
    set('last',recordedTime(s.last));
    const subtitle=details.querySelector('[data-update-field="state"] .sub');
    if(subtitle)subtitle.textContent=s.error||'Package update status';
    set('reboot',s.reboot?'Yes':'No');
}
let updatingStatus=false;
setInterval(async()=>{
    if(updatingStatus||busy||category!=='updates'||$('#settings').hidden)return;
    updatingStatus=true;
    const g=generation;
    try{
        const s=await api(endpoint('updates'));
        if(g===generation&&category==='updates'&&!$('#settings').hidden)updatePackageRows(s);
    }catch(e){message('Could not refresh update status: '+e.message)}finally{updatingStatus=false}
},2000);
