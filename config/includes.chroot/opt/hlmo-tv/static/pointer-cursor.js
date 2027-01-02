// SPDX-License-Identifier: GPL-3.0-or-later
// Isolated world: paint a non-interactive TV pointer without synthesizing events.
if (window.__hlmoSoftwareCursor === true) {
    (() => {
        let host, timer, visible=false;
        const hide=()=>{
            clearTimeout(timer);
            if(!host || !visible)return;
            visible=false;
            try{host.hidePopover()}catch(e){}
            host.style.setProperty('display','none','important');
        };
        function create(){
            host=document.createElement('div');
            host.dataset.hlmoCursor='';
            host.setAttribute('aria-hidden','true');
            host.style.cssText='all:initial!important;position:fixed!important;inset:auto!important;top:0!important;left:0!important;margin:0!important;padding:0!important;border:0!important;background:transparent!important;width:clamp(28px,4.6vh,52px)!important;height:clamp(28px,4.6vh,52px)!important;pointer-events:none!important;overflow:visible!important;z-index:2147483647!important;display:none!important';
            const shadow=host.attachShadow({mode:'closed'});
            const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
            svg.setAttribute('viewBox','0 0 40 40');
            svg.setAttribute('width','100%');svg.setAttribute('height','100%');
            svg.style.cssText='display:block;filter:drop-shadow(0 2px 3px #000b);pointer-events:none';
            const path=document.createElementNS(svg.namespaceURI,'path');
            path.setAttribute('d','M2 2 L2 31 L10 23 L17 37 L23 34 L16 20 L28 20 Z');
            path.setAttribute('fill','#fff');path.setAttribute('stroke','#101820');
            path.setAttribute('stroke-width','2.5');path.setAttribute('stroke-linejoin','round');
            svg.append(path);shadow.append(svg);
            document.documentElement.append(host);
        }
        function show(e){
            if(!e.isTrusted || (e.pointerType && e.pointerType!=='mouse') ||
               !Number.isFinite(e.clientX) || !Number.isFinite(e.clientY) ||
               document.hidden || window.__hlmoInputPowerVisible?.())return;
            if(!document.documentElement)return;
            if(!host?.isConnected){visible=false;create()}
            host.style.setProperty('transform','translate('+e.clientX+'px,'+e.clientY+'px)','important');
            if(!visible){
                host.style.setProperty('display','block','important');
                // A manual popover also appears above modal dialogues and the OSK.
                try{host.setAttribute('popover','manual');host.showPopover()}
                catch(e){host.removeAttribute('popover')}
                visible=true;
            }
            clearTimeout(timer);timer=setTimeout(hide,3000);
        }
        for(const name of ['pointermove','pointerdown','pointerup','wheel'])
            window.addEventListener(name,show,{capture:true,passive:true});
        window.addEventListener('pointerout',e=>{if(!e.relatedTarget)hide()},true);
        for(const name of ['keydown','blur','pagehide'])
            window.addEventListener(name,hide,true);
        document.addEventListener('hlmo:system-modal',hide);
        document.addEventListener('visibilitychange',hide);
        document.addEventListener('fullscreenchange',hide);
    })();
}
