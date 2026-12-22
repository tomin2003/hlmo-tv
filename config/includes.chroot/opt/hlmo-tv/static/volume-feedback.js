// SPDX-License-Identifier: GPL-3.0-or-later
// Shared by the launcher and external pages through the WebProcess extension.
function attachVolumeFeedback(){
    if(window.top!==window||!/^https?:$/.test(location.protocol))return;
    const readVolume=window.__hlmoReadVolume;
    const local=location.origin==='http://127.0.0.1:8080';
    if(typeof readVolume!=='function')return;
    let previous='',event=null,hideTimer,host,panel,number,fill,icon;
    function showVolume(s){
        if(!document.body||!s.available)return;
        if(!host||!host.isConnected){
            host=document.createElement('div');
            host.dataset.hlmoVolume='';
            host.setAttribute('role','status');
            host.style.cssText='all:initial!important;position:fixed!important;right:3.3vw!important;top:50%!important;left:auto!important;bottom:auto!important;margin:0!important;transform:translateY(-50%)!important;z-index:2147483647!important;pointer-events:none!important;display:block!important';
            const root=host.attachShadow({mode:'closed'});
            const style=document.createElement('style');
            style.textContent=volumePalette+`
                *{box-sizing:border-box}
                .panel{display:flex;align-items:center;gap:.75em;padding:.9em .7em .9em 1em;
                    background:var(--panel);border:1px solid var(--edge);
                    border-radius:var(--radius);color:var(--text);box-shadow:0 .4em 1.8em #0005;
                    font:clamp(16px,2.4vh,30px) system-ui,sans-serif}
                @supports (backdrop-filter:blur(1px)) or (-webkit-backdrop-filter:blur(1px)){
                    .panel{background:var(--dialog);-webkit-backdrop-filter:blur(1em) saturate(125%);
                        backdrop-filter:blur(1em) saturate(125%)}
                }
                .value{display:flex;flex-direction:column;align-items:center;gap:.15em;min-width:3em}
                .icon{font-size:1.05em;color:var(--accent)}
                .number{font-size:1.75em;font-weight:650;font-variant-numeric:tabular-nums;line-height:1}
                .track{width:.42em;height:clamp(92px,24vh,240px);border-radius:1em;background:var(--idle);box-shadow:inset 0 0 0 1px var(--edge);
                    display:flex;align-items:flex-end;overflow:hidden}
                .fill{width:100%;height:0;background:var(--accent);border-radius:inherit;transition:height 80ms linear}
                .panel[data-muted=true] .fill{background:var(--muted)}
            `;
            root.append(style);
            panel=document.createElement('div');panel.className='panel';root.append(panel);
            const value=document.createElement('div');value.className='value';panel.append(value);
            icon=document.createElement('span');icon.className='icon';value.append(icon);
            number=document.createElement('span');number.className='number';value.append(number);
            const track=document.createElement('div');track.className='track';panel.append(track);
            fill=document.createElement('div');fill.className='fill';track.append(fill);
            const full=document.fullscreenElement;
            (full && !['VIDEO','IFRAME'].includes(full.tagName)?full:document.body).append(host);
            if(typeof host.showPopover==='function'){
                // A manual popover is non-modal and can sit above DOM fullscreen.
                try{host.setAttribute('popover','manual');host.showPopover()}
                catch(e){host.removeAttribute('popover')}
            }
        }
        panel.dataset.theme=s.theme||'classic';
        panel.dataset.muted=String(s.muted);
        const level=Math.max(0,Math.min(100,Number(s.level)||0));
        icon.textContent=s.fixed?'Fixed':s.muted?'Muted':'Volume';
        number.textContent=String(level);
        fill.style.height=level+'%';
        fill.style.opacity=s.muted?'.4':'1';
        host.setAttribute('aria-label',(s.muted?'Muted, ':'')+'Volume '+level+' percent');
        clearTimeout(hideTimer);
        hideTimer=setTimeout(()=>{host?.remove();host=null},1700);
    }
    function acceptVolume(raw){
        try{
            if(raw===previous)return;
            const s=JSON.parse(raw);
            if(typeof s.available!=='boolean'||typeof s.event!=='string')return;
            previous=raw;
            if(local)window.dispatchEvent(new CustomEvent('hlmo-volume-state',{detail:raw}));
            else if(event!==null&&s.event&&s.event!==event)showVolume(s);
            event=s.event;
        }catch(e){}
    }
    const poll=()=>acceptVolume(readVolume());
    poll();setInterval(poll,100);
}
if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',attachVolumeFeedback,{once:true});
else attachVolumeFeedback();
