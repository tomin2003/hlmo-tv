// SPDX-License-Identifier: GPL-3.0-or-later
function powerMenu(){
    openPrompt('power','Power',true);
    const first=button(prompt,'☾  Suspend',()=>powerConfirm('suspend','Suspend','Put HLMO TV into sleep mode?'));
    button(prompt,'↻  Restart',()=>powerConfirm('reboot','Restart','Restart HLMO TV?'));
    button(prompt,'⏻  Power off',()=>powerConfirm('poweroff','Power off','Shut down HLMO TV?'));
    button(prompt,'Cancel',()=>closePrompt());
    focus(first);
}
function powerConfirm(actionName,label,question){
    confirmDialog(question,actionName==='suspend'?'Pause playback first. Use the physical power button if remote wake fails.':'Any active playback will be interrupted.',async()=>{
        try{await api(endpoint('power',actionName),{confirmed:true});message(label+' requested')}
        catch(e){message(e.message)}
    },label);
}
