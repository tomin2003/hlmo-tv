// SPDX-License-Identifier: GPL-3.0-or-later
function prettyZone(z){return z.replace(/_/g,' ').replace(/\//g,' / ')}
function zonePicker(d,region=null){
    const groups=new Map();
    for(const z of d.zones){
        const r=z.includes('/')?z.split('/')[0]:'Other';
        if(!groups.has(r))groups.set(r,[]);
        groups.get(r).push(z);
    }
    openPrompt('zone',region?'Time zone · '+region:'Select region');
    const list=el('div',undefined,prompt,'dialog-list');
    let initial=null;
    if(region){
        for(const zone of groups.get(region)||[]){
            const b=row(list,prettyZone(zone.includes('/')?zone.slice(zone.indexOf('/')+1):zone),'',zone===d.zone?'Selected':'',()=>{
                closePrompt();action('time','zone',{zone});
            },'zone:'+zone);
            if(zone===d.zone)initial=b;
        }
    }else{
        for(const r of Array.from(groups.keys()).sort()){
            const b=row(list,r,groups.get(r).length+' time zones','›',()=>zonePicker(d,r),'region:'+r);
            if(groups.get(r).includes(d.zone))initial=b;
        }
    }
    const actions=dialogActions();
    button(actions,region?'‹ Regions':'Cancel',()=>region?zonePicker(d):closePrompt());
    promptCancel=region?()=>zonePicker(d):null;
    focus(initial||controls(list)[0]||controls(actions)[0]);
}
