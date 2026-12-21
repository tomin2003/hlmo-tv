// SPDX-License-Identifier: GPL-3.0-or-later
function bluetoothMenu(d){
    if(d.operation_error)empty(d.operation_error);
    if(d.error){
        empty(d.error);
        row(details,'Refresh Bluetooth','','↻',()=>load('bluetooth',true),'bt-refresh');
    }
    if(!d.available){empty('No Bluetooth controller available');return}
    row(details,'Bluetooth','Connect wireless accessories',d.powered?'On':'Off',()=>action('bluetooth','radio',{on:!d.powered}),'bt-radio');
    if(d.busy){
        const labels={scan:'Scanning for devices…',pair:'Pairing and connecting…',connect:'Connecting…',disconnect:'Disconnecting…',remove:'Forgetting device…',radio:'Changing Bluetooth power…'};
        row(details,labels[d.operation]||'Bluetooth operation…','', 'Cancel',()=>action('bluetooth','cancel'),'bt-cancel');
    }
    if(!d.powered)return;
    heading('Devices');
    row(details,d.discovering||d.operation==='scan'?'Discovering devices…':'Discover devices',d.busy&&d.operation!=='scan'?'Cancel current operation and scan':'Scan for 20 seconds','↻',()=>action('bluetooth','scan'),'bt-scan');
    if(!d.devices.length)empty('No Bluetooth devices discovered');
    for(const n of d.devices){
        const state=n.connected?'Connected':n.paired?'Paired':n.stale?'Previously seen · rediscover':'Available';
        row(details,n.name,state,'›',()=>{
            if(!n.paired){action('bluetooth','pair',{mac:n.mac});return}
            openPrompt('bt-device',n.name,true);
            const first=button(prompt,n.connected?'Disconnect':'Connect',()=>{closePrompt();action('bluetooth',n.connected?'disconnect':'connect',{mac:n.mac})});
            button(prompt,'Forget device',()=>confirmDialog('Forget '+n.name+'?','This accessory will be unpaired.',()=>action('bluetooth','remove',{mac:n.mac}),'Forget'));
            button(prompt,'Cancel',()=>closePrompt());focus(first);
        },'bt:'+n.mac);
    }
}
