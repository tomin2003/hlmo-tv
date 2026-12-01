// SPDX-License-Identifier: GPL-3.0-or-later
function packageLabel(s){
    return s.running?'Updating…':s.available==null?'Not checked':s.available+' updatable';
}
function updatesMenu(s){
    heading('System package updates');
    if(s.temporary)empty('Package changes and the schedule last until you restart this live session.');
    const policy=row(details,'Unattended updates',s.protected?'Live boot packages are protected':'Debian packages, including security fixes',s.automatic?'On':'Off',s.enabled?()=>action('updates','automatic',{on:policy.querySelector('.row-value').textContent!=='On'}):null,'update-automatic');
    policy.dataset.updateField='automatic';
    const count=row(details,'Available packages','From the latest APT package lists',packageLabel(s));
    count.dataset.updateField='available';
    if(s.enabled){
        const manual=row(details,'Update now','Run apt update and apt upgrade',packageLabel(s),()=>{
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
    const last=row(details,'Last successful update','',s.last||'No recorded run');
    last.dataset.updateField='last';
    const state=row(details,'Update service',s.error||'Package update status',s.running?'Running':s.error?'Failed':'Idle');
    state.dataset.updateField='state';
    row(details,'Refresh update status','', '↻',()=>load('updates',true),'update-refresh');
    const reboot=row(details,'Restart required','',s.reboot?'Yes':'No');
    reboot.dataset.updateField='reboot';
}
function updatePackageRows(s){
    const set=(name,value)=>{
        const field=details.querySelector('[data-update-field="'+name+'"] .row-value');
        if(field)field.textContent=value;
    };
    set('automatic',s.automatic?'On':'Off');
    set('available',packageLabel(s));set('manual',packageLabel(s));
    const manual=details.querySelector('[data-update-field="manual"]');
    if(manual){manual.disabled=Boolean(s.running);manual.dataset.running=String(s.running)}
    set('last',s.last||'No recorded run');set('state',s.running?'Running':s.error?'Failed':'Idle');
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
    }catch(e){}finally{updatingStatus=false}
},2000);
