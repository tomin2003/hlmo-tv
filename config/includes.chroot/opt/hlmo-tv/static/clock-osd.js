// SPDX-License-Identifier: GPL-3.0-or-later
// Read-only state exposed by the native extension, not by an external page.
function attachClockOSD(){
    if(window.top!==window||!/^https?:$/.test(location.protocol))return;
    const read=window.__hlmoReadClock;
    if(typeof read!=='function')return;
    let host=null, digits=null, activeFull=null, last='', formatKey='', formatter=null;
    function remove(){if(host){host.remove();host=null;digits=null;last=''}}
    function mount(full){
        remove();
        host=document.createElement('div');
        host.dataset.hlmoClock='';
        host.style.cssText='all:initial!important;position:fixed!important;inset:9vh auto auto 7.5vw!important;z-index:2147483647!important;pointer-events:none!important;margin:0!important;padding:0!important;border:0!important;background:transparent!important;overflow:visible!important';
        host.setAttribute('aria-hidden','true');
        const root=host.attachShadow({mode:'closed'});
        const style=document.createElement('style');
        style.textContent='.clock{white-space:nowrap;color:white;font:700 clamp(24px,8vh,120px)/1 "DejaVu Sans Mono",monospace;font-variant-numeric:tabular-nums;letter-spacing:-.045em;-webkit-text-stroke:.055em #111;paint-order:stroke fill;text-shadow:0 1px 1px #111}';
        digits=document.createElement('span');digits.className='clock';
        root.append(style,digits);
        (full&&!['VIDEO','IFRAME'].includes(full.tagName)?full:document.body).append(host);
        if(typeof host.showPopover==='function'){
            try{host.setAttribute('popover','manual');host.showPopover()}
            catch(e){host.removeAttribute('popover')}
        }
        activeFull=full;
    }
    function update(){
        try{
            const s=JSON.parse(read());
            if(s.enabled!==true||!document.body){remove();return}
            const key=s.zone+'|'+s.format;
            if(key!==formatKey){
                formatter=new Intl.DateTimeFormat('en-GB',{timeZone:s.zone||undefined,hour:'numeric',minute:'2-digit',
                    hourCycle:s.format==='12'?'h12':'h23'});
                formatKey=key;
            }
            const now=formatter.formatToParts(new Date());
            // Broadcast-style numerals: single-digit hours are not zero-padded.
            const h=Number(now.find(p=>p.type==='hour').value);
            const m=now.find(p=>p.type==='minute').value;
            const suffix=s.format==='12'?' '+now.find(p=>p.type==='dayPeriod').value.toUpperCase():'';
            const value=h+':'+m+suffix;
            const full=document.fullscreenElement;
            if(!host||!host.isConnected||full!==activeFull)mount(full);
            if(value!==last){digits.textContent=value;last=value}
        }catch(e){remove()}
    }
    update();setInterval(update,1000);
    document.addEventListener('fullscreenchange',update);
}
if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',attachClockOSD,{once:true});
else attachClockOSD();
