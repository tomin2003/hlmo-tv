// SPDX-License-Identifier: GPL-3.0-or-later
function powerMenu(){
    openPrompt('power','Power',true);
    const first=button(prompt,'☾  Suspend',()=>prepareSuspend(first));
    button(prompt,'↻  Restart',()=>powerConfirm('reboot','Restart','Restart HLMO TV?'));
    button(prompt,'⏻  Power off',()=>powerConfirm('poweroff','Power off','Shut down HLMO TV?'));
    button(prompt,'Cancel',()=>closePrompt());
    focus(first);
}
async function prepareSuspend(trigger){
    if(trigger.disabled)return;
    trigger.disabled=true;
    try{
        const state=await api(endpoint('power'));
        if(!trigger.isConnected)return;
        if(!state.supported){message('System suspend is unavailable.');return}
        const description=state.wake_ready
            ? 'Bluetooth wake is configured. Test your remote on this device.'
            : 'Bluetooth wake is unavailable. Use the system power button to resume.';
        powerConfirm('suspend','Suspend','Put HLMO TV into sleep mode?',description,state.wake_ready);
    }catch(e){if(trigger.isConnected)message(e.message)}
    finally{
        trigger.disabled=false;
        if(trigger.isConnected)focus(trigger);
    }
}
function powerConfirm(actionName,label,question,description='Any active playback will be interrupted.',requireWake=false){
    confirmDialog(question,description,async()=>{
        try{await api(endpoint('power',actionName),{confirmed:true,require_wake:requireWake});message(label+' requested')}
        catch(e){message(e.message)}
    },label);
}
function sleepSettings(d){
    const duration=minutes=>minutes?minutes+' minutes':'Off';
    const choices=d.choices.map(minutes=>({id:minutes,label:duration(minutes)}));
    row(details,'Automatic suspend','After inactivity on the launcher',duration(d.minutes),
        ()=>choose('Suspend after',choices,d.minutes,minutes=>action('power','timer',{minutes})),'sleep-timer');
    row(details,'Suspend mode','',!d.supported?'Unavailable':d.mode==='s2idle'?'Suspend to idle':'System default');
    heading('Bluetooth wake');
    if(d.bluetooth_error)empty(d.bluetooth_error);
    else if(!d.inputs.length)empty('Pair a Bluetooth LE remote that supports wake.');
    else for(const remote of d.inputs){
        const subtitle=remote.controller_wake?'Wake permission':'Controller wake unavailable';
        row(details,remote.name,subtitle,remote.allowed?'Allowed':'Off',
            ()=>action('power','wake',{device:remote.id,on:!remote.allowed}),'wake:'+remote.id);
    }
    if(d.minutes&&!d.wake_ready)empty('Automatic suspend is paused until Bluetooth wake is available.');
    row(details,'Refresh sleep settings','','↻',()=>load('power',true),'sleep-refresh');
}
