// SPDX-License-Identifier: GPL-3.0-or-later
function bluetoothMenu(d){
    if(d.error){
        empty(d.error);
        row(details,'Refresh Bluetooth','','↻',()=>refreshSettings('bt-refresh'),'bt-refresh');
        return;
    }
    if(!d.available){empty('No Bluetooth controller available');return}
    row(details,'Bluetooth','Connect wireless accessories',d.powered?'On':'Off',()=>action('bluetooth','radio',{on:!d.powered}),'bt-radio');
    if(!d.powered)return;
    heading('Devices');
    row(details,'Discover devices','Scan for 10 seconds','↻',()=>action('bluetooth','scan'),'bt-scan');
    if(!d.devices.length)empty('No Bluetooth devices discovered');
    for(const n of d.devices){
        const state=n.input_ready===false?'Connected · input not detected':n.connected?'Connected':n.paired?'Paired':'Available';
        row(details,n.name,state,'›',()=>{
            if(!n.paired){action('bluetooth','pair',{mac:n.mac});return}
            openPrompt('bt-device',n.name,true);
            const first=button(prompt,n.connected?'Disconnect':'Connect',()=>{closePrompt();action('bluetooth',n.connected?'disconnect':'connect',{mac:n.mac})});
            button(prompt,'Forget device',()=>confirmDialog('Forget '+n.name+'?','This accessory will be unpaired.',()=>action('bluetooth','remove',{mac:n.mac}),'Forget'));
            button(prompt,'Cancel',()=>closePrompt());focus(first);
        },'bt:'+n.mac);
    }
}
