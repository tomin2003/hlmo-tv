// SPDX-License-Identifier: GPL-3.0-or-later
// Native remote key events and mouse clicks only; do not generate or block
// application input. Closed-shadow HLMO modals use their own explicit cues.
if (window===window.top && /^https?:$/.test(location.protocol) && location.origin!=='http://127.0.0.1:8080') {
    (() => {
        const directions=new Set(['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Tab']);
        const back=new Set(['Escape','BrowserBack','GoBack','Backspace']);
        const actionable='button,a[href],select,input[type=button],input[type=submit],input[type=checkbox],input[type=radio],[role=button],[role=menuitem],[role=option],[role=tab],[role=link],[tabindex]';
        const editing=el=>el?.isContentEditable||el?.matches?.('textarea,input:not([type=button]):not([type=submit]):not([type=checkbox]):not([type=radio]):not([type=range])');
        function playing(){
            return Array.from(document.querySelectorAll('video,audio')).some(media=>{
                if(media.paused||media.ended||media.readyState<2)return false;
                if(media.tagName==='AUDIO')return true;
                const r=media.getBoundingClientRect();
                // Do not mistake small autoplay preview cards for a film.
                const w=Math.min(r.right,innerWidth)-Math.max(0,r.left);
                const h=Math.min(r.bottom,innerHeight)-Math.max(0,r.top);
                return w>0&&h>0&&w*h>=innerWidth*innerHeight*.35;
            });
        }
        const allowed=e=>e.isTrusted&&!document.hidden&&!window.__hlmoInputPowerVisible?.()&&
            !document.querySelector('[data-hlmo-input]')&&!playing()&&!e.composedPath().some(el=>el?.dataset?.hlmoInput);
        window.addEventListener('keydown',e=>{
            if(!allowed(e)||e.ctrlKey||e.metaKey||e.altKey||editing(e.composedPath()[0]))return;
            if(directions.has(e.key))playExternalSound('move');
            else if(!e.repeat&&back.has(e.key))playExternalSound('back');
            else if(!e.repeat&&['Enter',' ','Spacebar'].includes(e.key))playExternalSound('select');
        },true);
        window.addEventListener('click',e=>{
            // A keyboard-generated click is already covered by its OK key.
            if(!allowed(e)||e.button!==0||!e.detail)return;
            const target=e.composedPath().find(el=>el?.matches?.(actionable)&&!el.matches(':disabled,[aria-disabled=true]'));
            if(target)playExternalSound(target.matches('[aria-label="Back"],[data-action="back"]')?'back':'select');
        },true);
    })();
}
