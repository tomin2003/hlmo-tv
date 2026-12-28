// SPDX-License-Identifier: GPL-3.0-or-later
function storageMenu(s){
    const size=n=>(n/1073741824).toFixed(1)+' GiB';
    heading('Storage & persistence');
    row(details,'Scan storage','Look for available persistence volumes','↻',()=>refreshCategory('system','storage-scan'),'storage-scan');
    if(!s||s.error){empty(s?.error||'Storage status unavailable');return}
    row(details,s.mode,s.device+' · '+(s.persistent?'Settings survive shutdown':'Changes lost on shutdown'),s.persistent?'Persistent':'Temporary');
    row(details,'Space available',size(s.used)+' used of '+size(s.total),size(s.available));
    if(s.initialized)empty('Storage initialized. Restart with the drive connected to activate persistence.');
    if(s.warning)empty(s.warning);
    if(s.reset_pending)empty('A reset is scheduled for the next boot.');
    for(const p of s.candidates)row(details,'Enable persistence',p.device+' · '+p.uuid,'›',()=>confirmDialog('Initialize '+p.device+'?','Use this empty ext4 partition for settings and accounts. Reboot after initialization.',()=>action('storage','initialize',{identity:p.uuid,confirmed:true}),'Initialize'));
    if(s.mode==='Stateless live'&&!s.candidates.length)empty('Connect a separate disk with an empty ext4 partition labelled persistence to enable storage.');
}
// Destructive actions stay on a dedicated page, with existing confirmations.
function resetMenu(s){
    heading('Reset options');
    if(s.reset_pending){empty('A reset is scheduled for the next boot.');return}
    if(!s.persistent||!s.identity){empty('Reset options require persistent storage.');return}
    for(const [kind,title,description] of [['browser','Reset application data','All browser logins and site data'],['settings','Reset preferences','Launcher, display, input and audio preferences'],['factory','Factory reset appliance data','Browser data, preferences, network profiles, Bluetooth pairings and appliance SSH keys']]){
        row(details,title,'Applies at next boot','›',()=>confirmDialog(title+'?',description+' on '+s.device+' will be removed. Other files and Linux accounts are retained.',()=>action('storage','reset',{kind,identity:s.identity,confirmed:true}),'Schedule reset'));
    }
}
