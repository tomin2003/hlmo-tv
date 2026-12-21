// SPDX-License-Identifier: GPL-3.0-or-later
const $ = s => document.querySelector(s);
const $$ = (s, root=document) => Array.from(root.querySelectorAll(s));
const details = $('#details'), prompt = $('#prompt');
let category='network', generation=0, pairingTimer=null, promptKind='', returnFocus=null;
let busy=false, noticeTimer=null, tokenPromise=null, promptCancel=null;

function controls(root=prompt.hidden?document:prompt) {
    return $$('button,input,[tabindex="0"]',root).filter(b=>b.getClientRects().length&&!b.disabled);
}
function focus(b) {
    if (!b) return;
    b.focus({preventScroll:true});
    b.scrollIntoView({block:'nearest',inline:'nearest'});
}
function selectCategory(name) {
    $$('[data-category]').forEach(b=>b.setAttribute('aria-current',String(b.dataset.category===name)));
}
function message(s, permanent=false) {
    clearTimeout(noticeTimer);
    $('#status').textContent=s;
    if(s&&!permanent) noticeTimer=setTimeout(()=>$('#status').textContent='',5000);
}
async function api(path,data) {
    if(!tokenPromise) tokenPromise=fetch('/api/apps').then(r=>r.json()).then(d=>d.token).catch(e=>{tokenPromise=null;throw e});
    const options={headers:{'X-HLMO-Token':await tokenPromise}};
    if(data!==undefined){options.method='POST';options.headers['Content-Type']='application/json';options.body=JSON.stringify(data)}
    const r=await fetch(path,options), result=await r.json().catch(()=>({}));
    if(!r.ok)throw Error(result.error||'Request failed');
    return result;
}
const endpoint=(c,a)=>'/api/settings/'+c+(a?'/'+a:'');
function el(tag,text,parent,cls) {
    const e=document.createElement(tag);
    if(text!==undefined)e.textContent=text;
    if(cls)e.className=cls;
    if(parent)parent.append(e);
    return e;
}
function button(parent,label,fn,key) {
    const b=el('button',label,parent);b.type='button';b.onclick=fn;
    if(key)b.dataset.focus=key;
    if(label==='Cancel')b.dataset.cue='back';
    return b;
}
function heading(s,parent=details){return el('h3',s,parent,'section-title')}
function empty(s,parent=details){return el('p',s,parent,'empty')}
function row(parent,title,subtitle,value,fn,key) {
    const r=fn?button(parent,undefined,fn,key):el('div',undefined,parent);
    r.className='row';
    const text=el('span',undefined,r,'row-text');
    el('span',title,text,'row-title');
    if(subtitle)el('span',subtitle,text,'sub');
    if(value!==undefined&&value!=='')el('span',value,r,'row-value');
    return r;
}
function lineActions(title,subtitle,items) {
    const r=row(details,title,subtitle);
    const actions=el('div',undefined,r,'actions');
    for(const [label,fn,key] of items)button(actions,label,fn,key);
    return r;
}
