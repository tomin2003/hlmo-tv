// SPDX-License-Identifier: GPL-3.0-or-later
function openPrompt(kind,title,compact=false) {
    if(prompt.hidden)returnFocus=document.activeElement;
    promptKind=kind;promptCancel=null;prompt.className=compact?'compact':'';
    prompt.hidden=false;$('#scrim').hidden=false;prompt.replaceChildren();
    const h=el('h2',undefined,prompt);
    if(kind==='failure'||kind==='recovery'){
        h.className='warning-heading';
        const icon=el('span','⚠',h,'recovery-symbol');icon.setAttribute('aria-hidden','true');
    }
    el('span',title,h);
    prompt.setAttribute('aria-label',title);
}
function closePrompt(cancel=false) {
    if(prompt.hidden)return;
    const cb=promptCancel;
    prompt.hidden=true;$('#scrim').hidden=true;prompt.replaceChildren();promptKind='';promptCancel=null;
    const prev=returnFocus;returnFocus=null;
    if(prev&&prev.isConnected&&prev.getClientRects().length)focus(prev);
    else focus($('#settings').hidden?$('#settings-button'):$('[data-category="'+category+'"]'));
    if(cancel&&cb)cb();
}
function dialogActions(){return el('div',undefined,prompt,'dialog-actions')}
function confirmDialog(title,description,accept,label='Confirm') {
    openPrompt('confirm',title,true);
    el('p',description,prompt,'sub');
    const actions=dialogActions();
    focus(button(actions,'Cancel',()=>closePrompt()));
    button(actions,label,()=>{closePrompt();accept()});
}
function ask(label,secret,submit,cancel,initial='') {
    openPrompt('input',label);promptCancel=cancel||null;
    const input=el('input',undefined,prompt);input.type=secret?'password':'text';
    input.autocomplete='off';input.spellcheck=false;input.setAttribute('aria-label',label);
    input.value=initial;
    const keys=el('div',undefined,prompt,'keys');
    let shift=false;
    function draw() {
        drawKeyboardKeys(keys,shift,(grid,ch)=>button(grid,ch,()=>{input.value+=ch}));
    }
    draw();
    const actions=dialogActions();
    const shiftBtn=button(actions,'Shift',()=>{shift=!shift;shiftBtn.textContent=shift?'Shift ✓':'Shift';draw()});
    button(actions,'Space',()=>{input.value+=' '});
    button(actions,'⌫ Delete',()=>{input.value=input.value.slice(0,-1)});
    button(actions,'Clear',()=>{input.value=''});
    function done(){const value=input.value;closePrompt();submit(value)}
    button(actions,'OK',done);button(actions,'Cancel',()=>closePrompt(true));
    input.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();done()}});
    // A remote can start typing immediately; a physical keyboard can use the input too.
    focus(keys.firstElementChild);
}
