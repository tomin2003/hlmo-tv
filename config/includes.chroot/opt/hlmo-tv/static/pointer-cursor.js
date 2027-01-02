// SPDX-License-Identifier: GPL-3.0-or-later
// Isolated world: paint an original stemless motion-remote arrow, never hit-test it.
if (window.__hlmoSoftwareCursor === true) {
    (() => {
        let host, graphic, fill, timer, watcher, visible=false;
        const accents={classic:'#8cc9ff',aqua:'#86efff',cinema:'#94dfff',sakura:'#f7a9ca',
            midnight:'#d2c2ff',mistral:'#a9eaff',aero:'#bcffcd'};
        const hide=()=>{
            clearTimeout(timer);
            if(!host || !visible)return;
            visible=false;watcher?.disconnect();
            try{host.hidePopover()}catch(e){}
            host.style.setProperty('display','none','important');
            graphic.style.transform='scale(1)';
        };
        function raise(){
            if(!visible||!host?.isConnected)return;
            // Top-layer painting follows insertion order, not z-index.
            // Reopen our manual popover after a newly opened dialog.
            try{
                if(host.matches(':popover-open'))host.hidePopover();
                host.setAttribute('popover','manual');host.showPopover();
            }catch(e){
                host.removeAttribute('popover');
                // Older WebKit: keep the cursor last in the root stacking context.
                document.documentElement.append(host);
            }
        }
        function create(){
            host=document.createElement('div');
            host.dataset.hlmoCursor='';
            host.setAttribute('aria-hidden','true');
            host.style.cssText='all:initial!important;position:fixed!important;inset:auto!important;top:0!important;left:0!important;margin:0!important;padding:0!important;border:0!important;background:transparent!important;width:clamp(34px,5.2vh,58px)!important;height:clamp(34px,5.2vh,58px)!important;pointer-events:none!important;overflow:visible!important;z-index:2147483647!important;display:none!important';
            const shadow=host.attachShadow({mode:'closed'});
            const ns='http://www.w3.org/2000/svg';
            graphic=document.createElementNS(ns,'svg');
            graphic.setAttribute('viewBox','0 0 48 48');
            graphic.setAttribute('width','100%');graphic.setAttribute('height','100%');
            graphic.style.cssText='display:block;filter:drop-shadow(0 2px 3px #000b);pointer-events:none;transition:transform 90ms ease-out;transform-origin:8.333333% 8.333333%';
            // Original rounded, stemless arrowhead. The tip at (4,4)
            // is the hotspot, and the press animation scales around it.
            const silhouette='M5 4 Q3 3 4 6 L9 41 Q9.6 45 12.5 42 L23.5 30.5 L41 27 Q45 26 41.5 23.8 Z';
            const path=(color,stroke,width)=>{
                const node=document.createElementNS(ns,'path');
                for(const [key,value] of Object.entries({d:silhouette,fill:color,stroke,'stroke-width':width,'stroke-linejoin':'round'}))
                    node.setAttribute(key,String(value));
                graphic.append(node);return node;
            };
            path('#101820','#101820',4.5);
            fill=path('#8cc9ff','#ffffff',1.8);
            shadow.append(graphic);
            document.documentElement.append(host);
        }
        function show(e){
            if(!e.isTrusted || (e.pointerType && e.pointerType!=='mouse') ||
               !Number.isFinite(e.clientX) || !Number.isFinite(e.clientY) ||
               document.hidden || (window.__hlmoInputPowerVisible?.()&&!window.__hlmoInputPowerInteractive?.()))return;
            if(!document.documentElement)return;
            if(!host?.isConnected){visible=false;create()}
            host.style.setProperty('transform','translate('+e.clientX+'px,'+e.clientY+'px) translate(-8.333333%,-8.333333%)','important');
            graphic.style.transform=e.buttons?'scale(.78)':'scale(1)';
            if(!visible){
                const theme=window.__hlmoReadInputTheme?.()?.trim();
                fill.setAttribute('fill',accents[theme]||accents.classic);
                host.style.setProperty('display','block','important');
                visible=true;raise();
                watcher?.observe(document,{subtree:true,childList:true,attributes:true,attributeFilter:['open']});
            }
            clearTimeout(timer);timer=setTimeout(hide,3000);
        }
        for(const name of ['pointermove','pointerdown','pointerup','wheel'])
            window.addEventListener(name,show,{capture:true,passive:true});
        // Our custom selector explicitly signals after adding its top layer.
        document.addEventListener('hlmo:input-modal',raise);
        // Native HTML popovers and dialogs can create their own top layers.
        document.addEventListener('toggle',e=>{if(e.target!==host&&e.newState==='open')raise()},true);
        if(typeof MutationObserver==='function'){
            watcher=new MutationObserver(records=>{
                if(!visible)return;
                if(records.some(r=>r.target!==host&&(r.type==='attributes'&&r.target.matches?.('dialog[open]')||
                    Array.from(r.addedNodes||[]).some(n=>n!==host&&(n.matches?.('dialog[open]')||n.querySelector?.('dialog[open]'))))))
                    raise();
            });
        }
        window.addEventListener('pointerout',e=>{if(!e.relatedTarget)hide()},true);
        for(const name of ['keydown','blur','pagehide'])
            window.addEventListener(name,hide,true);
        document.addEventListener('hlmo:system-modal',hide);
        document.addEventListener('visibilitychange',hide);
        document.addEventListener('fullscreenchange',hide);
    })();
}
