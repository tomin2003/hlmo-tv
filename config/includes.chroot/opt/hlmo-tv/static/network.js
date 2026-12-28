// SPDX-License-Identifier: GPL-3.0-or-later
function networkMenu(d) {
    heading('Connections');
    for(const dev of d.devices.filter(x=>x.type==='ethernet')){
        row(details,'Ethernet',dev.device,dev.state==='connected'?'Connected':'Disconnected');
    }
    if(!d.devices.some(x=>x.type==='wifi'))empty('No Wi-Fi adapter detected');
    row(details,'Wi-Fi','Wireless network access',d.wifi?'On':'Off',()=>action('network','radio',{on:!d.wifi}),'wifi-radio');
    advancedNetworkLink();
    if(!d.wifi)return;
    heading('Available networks');
    row(details,'Scan for networks','Refresh nearby Wi-Fi networks','↻',()=>action('network','scan'),'scan');
    for(const n of d.networks) {
        const active=n.active==='*', secured=n.security&&n.security!=='--';
        const saved=d.saved.find(x=>x.name===n.ssid);
        const strength=Number(n.signal)||0;
        const signal=strength>=75?'Strong':strength>=45?'Good':strength>=20?'Fair':'Weak';
        const wifiDev=d.devices.find(x=>x.type==='wifi'&&x.state==='connected');
        const connect=()=> {
            if(active){
                openPrompt('network','Manage '+n.ssid,true);
                if(wifiDev)button(prompt,'Disconnect',()=>confirmDialog('Disconnect Wi-Fi?','Disconnect from '+n.ssid+'.',()=>action('network','disconnect',{device:wifiDev.device}),'Disconnect'));
                if(saved)button(prompt,'Forget network',()=>confirmDialog('Forget '+n.ssid+'?','The saved Wi-Fi password will be removed.',()=>action('network','forget',{uuid:saved.uuid}),'Forget'));
                button(prompt,'Cancel',()=>closePrompt());focus(controls(prompt)[0]);
                return;
            }
            if(saved){
                openPrompt('network','Connect to '+n.ssid);
                const b=button(prompt,'Use saved network',()=>{closePrompt();action('network','activate',{uuid:saved.uuid})});
                button(prompt,'Enter a new password',()=>{if(secured)ask('Password for '+n.ssid,true,password=>action('network','connect',{bssid:n.bssid,password}));else{closePrompt();action('network','connect',{bssid:n.bssid,password:''})}});
                button(prompt,'Forget network',()=>confirmDialog('Forget '+n.ssid+'?','The saved Wi-Fi password will be removed.',()=>action('network','forget',{uuid:saved.uuid}),'Forget'));
                button(prompt,'Cancel',()=>closePrompt());focus(b);
            }else if(secured){
                ask('Password for '+n.ssid,true,password=>action('network','connect',{bssid:n.bssid,password}));
            }else action('network','connect',{bssid:n.bssid,password:''});
        };
        const r=row(details,n.ssid,(secured?n.security:'Open network')+' · '+signal+(saved&&!active?' · Saved':''),active?'Connected':strength+'%',connect,'wifi:'+n.ssid);
        if(active)r.querySelector('.row-value').classList.add('connected');
        else r.querySelector('.row-value').classList.add('signal');
    }
    row(details,'Join hidden network','Enter network name and security','›',()=>ask('Network name',false,ssid=>choose('Security',['--','WPA2','WPA3'].map(id=>({id,label:id==='--'?'Open':id})),'WPA2',security=>{
        const join=password=>action('network','hidden',{ssid,password,security});
        if(security==='--')join('');else ask('Network password',true,join);
    })));
    if(!d.networks.length)empty('No networks found. Try scanning again.');
}
function advancedNetworkLink(){
    row(details,'Advanced networking','Interfaces, saved profiles and SSH','›',()=>showSettingsSection('advanced','network-advanced'),'network-advanced');
}
function advancedNetworkMenu(d,net){
    heading('Remote access');
    if(d.ssh?.error)empty(d.ssh.error);
    else if(d.ssh)sshMenu(d.ssh);
    heading('Network interfaces');
    if(!d.interfaces?.length)empty('No network interfaces detected.');
    for(const n of d.interfaces||[])row(details,n.name,'MAC address',n.mac);
    heading('Saved Wi-Fi profiles');
    const saved=net?.saved||[];
    if(!saved.length)empty('No saved Wi-Fi profiles.');
    const seen=new Set();
    for(const n of saved){
        if(seen.has(n.uuid))continue;seen.add(n.uuid);
        row(details,n.name,'Saved network','›',()=>{
            openPrompt('saved','Manage '+n.name,true);
            el('p','Profile UUID: '+n.uuid,prompt,'sub');
            const b=button(prompt,'Connect',()=>{closePrompt();action('network','activate',{uuid:n.uuid})});
            b.disabled=!net?.wifi;
            button(prompt,'Forget network',()=>confirmDialog('Forget '+n.name+'?','The saved Wi-Fi password will be removed.',()=>action('network','forget',{uuid:n.uuid}),'Forget'));
            const cancel=button(prompt,'Cancel',()=>closePrompt());focus(b.disabled?cancel:b);
        },'saved:'+n.uuid);
    }
    row(details,'Refresh network information','','↻',()=>refreshSettings('advanced-refresh'),'advanced-refresh');
}
