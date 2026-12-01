// SPDX-License-Identifier: GPL-3.0-or-later
if (/^https?:$/.test(location.protocol) && location.origin!=='http://127.0.0.1:8080') {
    // Keep visual focus cues while avoiding expensive Jellyfin card animation and blur.
    // Limit this to Jellyfin's web-client path and recognisable application elements.
    if (/\/web(?:\/|$)/.test(location.pathname)) {
        let attempts=0;
        const lighten=()=>{
            if(document.head && (document.querySelector('.skinHeader,.mainAnimatedPages,.cardBox')||/jellyfin/i.test(document.title))){
                const css=document.createElement('style');
                css.textContent='.cardBox,.cardScalable,.cardImageContainer,.backdropImage,.backgroundContainer,.skinHeader{transition-duration:.001s!important;animation-duration:.001s!important;backdrop-filter:none!important;-webkit-backdrop-filter:none!important}';
                document.head.append(css);
            }else if(++attempts<20)setTimeout(lighten,500);
        };
        window.addEventListener('DOMContentLoaded',lighten,{once:true});
    }
    let host, target, root, shifted=false, row=0, col=0, buttons=[];
    const eligible = t => t && !t.disabled && !t.readOnly &&
        (t instanceof HTMLTextAreaElement || t instanceof HTMLInputElement && ['text','password','search','email','url','tel'].includes(t.type));
    function dismiss(){
        if(host) host.remove();
        host=null; target=null;
    }
    function edit(key){
        if(key==='Shift'){shifted=!shifted;draw();return}
        if(key==='Cancel'){dismiss();return}
        if(key==='Enter'){
            const input=target;dismiss();
            if(input instanceof HTMLTextAreaElement) document.execCommand('insertText',false,'\n');
            else if(input.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',bubbles:true,cancelable:true}))){
                if(input.form)input.form.requestSubmit();
            }
            input.dispatchEvent(new KeyboardEvent('keyup',{key:'Enter',code:'Enter',bubbles:true}));
            return;
        }
        // WebKit's editing commands retain the selection and dispatch editing events.
        if(key==='Clear')target.select();
        if(key==='Delete'||key==='Clear')document.execCommand('delete');
        else document.execCommand('insertText',false,key==='Space'?' ':key);
    }
    function paint(){
        buttons.flat().forEach(b=>b.removeAttribute('data-selected'));
        buttons[row][col].setAttribute('data-selected','');
    }
    function draw(){
        root.querySelector('section')?.remove();
        const panel=document.createElement('section');root.append(panel);
        panel.id='prompt';
        const grid=document.createElement('div');grid.className='keys';panel.append(grid);
        function make(parent,k){
            const b=document.createElement('button');b.type='button';b.tabIndex=-1;
            b.textContent=k==='Delete'?'⌫ Delete':k==='Enter'?'OK':k==='Shift'&&shifted?'Shift ✓':k;
            b.dataset.key=k;
            b.onmousedown=e=>e.preventDefault();b.onclick=()=>edit(k);parent.append(b);return b;
        }
        buttons=drawKeyboardKeys(grid,shifted,make);
        const actions=document.createElement('div');actions.className='dialog-actions';panel.append(actions);
        buttons.push(['Shift','Space','Delete','Clear','Enter','Cancel'].map(k=>make(actions,k)));
        paint();
    }
    function show(t){
        if(!eligible(t)||!document.body)return;
        if(host&&target===t)return;
        dismiss();target=t;row=col=0;shifted=false;
        host=document.createElement('div');host.style.cssText='all:initial!important;position:fixed!important;bottom:2vh!important;left:8vw!important;width:84vw!important;z-index:2147483647!important';
        root=host.attachShadow({mode:'closed'});document.body.append(host);
        const style=document.createElement('style');style.textContent=keyboardCSS+'*{box-sizing:border-box}section{padding:1em;background:#192630;border:1px solid #40566c;border-radius:1em;color:#f5f7fa;font:clamp(16px,2.4vh,30px) system-ui,sans-serif}.dialog-actions{margin-top:.4em}button{background:#202c38;color:inherit;font:inherit;border:2px solid transparent;border-radius:.65em;cursor:pointer;min-width:0}button[data-selected]{border-color:#e9f4ff;background:#34475b;box-shadow:0 0 0 2px #8cc9ff55} .dialog-actions button{font-size:.85em;font-weight:600}';root.append(style);draw();
    }
    window.addEventListener('focusin',e=>eligible(e.target)?show(e.target):dismiss(),true);
    window.addEventListener('focusout',e=>{if(e.target===target)dismiss()},true);
    const consumed=new Set();
    window.addEventListener('keyup',e=>{
        if(e.isTrusted && consumed.delete(e.key)){e.preventDefault();e.stopImmediatePropagation()}
    },true);
    window.addEventListener('keydown',e=>{
        if(e.key==='F8'){
            consumed.add(e.key);e.preventDefault();e.stopImmediatePropagation();
            if(e.repeat)return;
            if(host)dismiss();
            else if(eligible(document.activeElement))show(document.activeElement);
            else Array.from(document.querySelectorAll('input,textarea')).find(t=>eligible(t)&&t.getClientRects().length)?.focus();
            return;
        }
        if(!host||!target.isConnected){dismiss();return}
        if(!['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Escape','BrowserBack','GoBack','Enter','Backspace'].includes(e.key))return;
        consumed.add(e.key);e.preventDefault();e.stopImmediatePropagation();
        if(['Escape','BrowserBack','GoBack'].includes(e.key)){dismiss();return}
        if(e.key==='Enter'){if(!e.repeat)edit(buttons[row][col].dataset.key);return}
        if(e.key==='Backspace'){edit('Delete');return}
        if(e.key==='ArrowDown'||e.key==='ArrowUp'){
            const next=Math.max(0,Math.min(buttons.length-1,row+(e.key==='ArrowDown'?1:-1)));
            if(next!==row&&(next===buttons.length-1||row===buttons.length-1)){
                const from=row===buttons.length-1?6:10,to=next===buttons.length-1?6:10;
                col=Math.floor((col+.5)*to/from);
            }
            row=next;
        }
        col=Math.max(0,Math.min(buttons[row].length-1,col+(e.key==='ArrowRight')-(e.key==='ArrowLeft')));paint();
    },true);
}
