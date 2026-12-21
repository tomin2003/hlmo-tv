// SPDX-License-Identifier: GPL-3.0-or-later
function home() {
    generation++;closePrompt(true);$('#settings').hidden=true;$('#home').hidden=false;
    message('');focus($('#settings-button'));
}
async function load(name,enter=false,audible=false) {
    category=name;selectCategory(name);const g=++generation;
    details.scrollTop=0;details.textContent='Loading…';message('');
    try{
        const result=await api(endpoint(name));
        if(g!==generation)return;
        render(name,result);
        if(enter){
            const before=document.activeElement;
            focus(controls(details)[0]||$('[data-category="'+name+'"]'));
            if(audible&&document.activeElement!==before)playUISound('move');
        }
    }catch(e){if(g===generation)details.textContent=e.message}
}
async function action(c,a,data={}) {
    if(busy)return;busy=true;const g=generation;
    const before=document.activeElement;
    message('Working…',true);
    try{
        const r=await api(endpoint(c,a),data);
        if(c==='appearance')applyAppearance(r);
        if(c==='remote'&&['save','reset','clear'].includes(a))refreshAppearance();
        if(c==='bluetooth'&&a==='pair'){
            message('Pairing…',true);
            watchPairing(r.attempt);
            return;
        }
        if(g===generation&&!$('#settings').hidden&&category===c){
            const active=document.activeElement;
            const restore=details.contains(active)||active===before&&details.contains(before);
            const key=active.dataset.focus, index=controls(details).indexOf(active);
            const scroll=details.scrollTop;
            render(c,r);details.scrollTop=scroll;
            if(restore){
                const all=controls(details);
                focus(all.find(b=>key&&b.dataset.focus===key)||all[Math.max(0,Math.min(index,all.length-1))]||$('[data-category="'+c+'"]'));
            }
        }
        message('');
        indicators();
    }catch(e){showFailure(e.message)}finally{busy=false}
}
function showFailure(text){
    if(!prompt.hidden){message(text);return}
    message('');
    openPrompt('failure','Something went wrong',true);
    el('p',text,prompt,'sub');
    focus(button(prompt,'Close',()=>closePrompt()));
}
function choose(title,options,selected,callback){
    openPrompt('choice',title);
    const list=el('div',undefined,prompt,'dialog-list');let first=null;
    for(const o of options){
        const b=row(list,o.label,o.subtitle||'',o.id===selected?'Selected':'',()=>{closePrompt();callback(o.id)},'choice:'+o.id);
        if(o.id===selected)first=b;
    }
    const cancel=button(dialogActions(),'Cancel',()=>closePrompt());
    focus(first||controls(list)[0]||cancel);
}
function openSettings(name){
    closePrompt(true);$('#home').hidden=true;$('#settings').hidden=false;
    load(name);focus($('[data-category="'+name+'"]'));
}
