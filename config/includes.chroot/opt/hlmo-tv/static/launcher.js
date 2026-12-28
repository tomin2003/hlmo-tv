// SPDX-License-Identifier: GPL-3.0-or-later
function home() {
    generation++;closePrompt(true);$('#settings').hidden=true;$('#home').hidden=false;
    message('');focus($('#settings-button'));
}
let currentSettingsData=null, settingsSection='', sectionOrigin=null;
const settingsPage=c=>({appearance:'preferences',time:'preferences',apps:'preferences',
    storage:'system',bluetooth:'accessories',remote:'accessories',audio:'display',ssh:'network'}[c]||c);
const pageEndpoint=c=>({network:'network-page',display:'display-page',system:'system-page'}[c]||c);
const renderSettings=()=>render(category,currentSettingsData,settingsSection);
function showSettingsSection(section,key){
    if(!currentSettingsData||busy)return;
    sectionOrigin={key,scroll:details.scrollTop};
    settingsSection=section;
    details.scrollTop=0;renderSettings();
    const items=controls(details);focus(items.find(b=>b.dataset.focus!=='section-back')||items[0]);
}
function leaveSettingsSection(){
    if(!settingsSection)return false;
    const origin=sectionOrigin;
    settingsSection='';sectionOrigin=null;
    renderSettings();details.scrollTop=origin?.scroll||0;
    focus(controls(details).find(b=>b.dataset.focus===origin?.key)||controls(details)[0]||$('[data-category="'+category+'"]'));
    return true;
}
async function load(name,enter=false,audible=false) {
    const requested=name;
    name=settingsPage(name);
    category=name;settingsSection='';sectionOrigin=null;currentSettingsData=null;
    selectCategory(name);const g=++generation;
    details.scrollTop=0;details.textContent='Loading…';message('');
    try{
        const result=await api(endpoint(pageEndpoint(name)));
        if(g!==generation)return;
        currentSettingsData=result;renderSettings();
        if(requested==='remote')showSettingsSection('remote','remote-config');
        else if(requested==='ssh')showSettingsSection('advanced','network-advanced');
        else if(enter||requested==='audio'){
            const before=document.activeElement;
            const key=requested==='audio'?'audio-output':null;
            focus(controls(details).find(b=>key&&b.dataset.focus===key)||controls(details)[0]||$('[data-category="'+name+'"]'));
            if(audible&&document.activeElement!==before)playUISound('move');
        }
    }catch(e){if(g===generation)details.textContent=e.message}
}
function mergeSettingsResult(page,c,a,r,previous){
    if(!previous)return null;
    if(page==='network'){
        if(c==='network')return {...previous,network:r};
        if(c==='ssh')return {...previous,advanced:{...previous.advanced,ssh:r}};
    }else if(page==='accessories'&&['remote','bluetooth'].includes(c))return {...previous,[c]:r};
    else if(page==='display'&&['display','audio','appearance'].includes(c))return {...previous,[c]:r};
    else if(page==='system'){
        if(c==='storage')return {...previous,system:{...previous.system,storage:r}};
        if(c==='power-settings'&&a==='idle')return {...previous,power:r};
        if(c==='system')return {...previous,system:r};
    }else if(page==='preferences'&&['appearance','time','apps'].includes(c))return {...previous,[c]:r};
    else if(page===c)return r;
    return null;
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
        if(g===generation&&!$('#settings').hidden){
            const result=mergeSettingsResult(category,c,a,r,currentSettingsData);
            if(result){
                const active=document.activeElement;
                const restore=details.contains(active)||active===before&&details.contains(before);
                const key=active.dataset.focus, index=controls(details).indexOf(active);
                const scroll=details.scrollTop;
                currentSettingsData=result;renderSettings();details.scrollTop=scroll;
                if(restore){
                    const all=controls(details);
                    focus(all.find(b=>key&&b.dataset.focus===key)||all[Math.max(0,Math.min(index,all.length-1))]||$('[data-category="'+category+'"]'));
                }
            }
        }
        message('');
        indicators();
    }catch(e){showFailure(e.message)}finally{busy=false}
}
async function refreshSettings(key){
    const g=generation, page=category, section=settingsSection, scroll=details.scrollTop;
    const active=document.activeElement, restore=details.contains(active), previousKey=active?.dataset?.focus;
    try{
        const result=await api(endpoint(pageEndpoint(page)));
        if(g!==generation||category!==page||$('#settings').hidden)return;
        currentSettingsData=result;renderSettings();
        if(section===settingsSection){
            details.scrollTop=scroll;
            if(key||restore)focus(controls(details).find(b=>b.dataset.focus===(key||previousKey))||controls(details)[0]);
        }
    }catch(e){if(g===generation)showFailure(e.message)}
}
function refreshCategory(name,key){if(category===settingsPage(name))return refreshSettings(key)}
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
    const page=settingsPage(name);
    closePrompt(true);$('#home').hidden=true;$('#settings').hidden=false;
    load(name);focus($('[data-category="'+page+'"]'));
}
