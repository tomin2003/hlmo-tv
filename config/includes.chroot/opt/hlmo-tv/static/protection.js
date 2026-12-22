// SPDX-License-Identifier: GPL-3.0-or-later
// Runs in the isolated WPE world. No launcher credentials in external pages.
function orbit(step, ratio, width, height){
    const [x,y]=[[1,0],[1,1],[0,1],[-1,1],[-1,0],[-1,-1],[0,-1],[1,-1]][step%8];
    const px=3/ratio;
    return 'translate('+x*px+'px,'+y*px+'px) scale('+(1+2*px/width)+','+(1+2*px/height)+')';
}

function attachProtection(){
    const report=window.__hlmoPlayback;
    if(typeof report!=='function')return;
    const main=window===window.top;
    const launcher=location.origin==='http://127.0.0.1:8080';
    let playing=false, veil, state={}, step=0, previous='', swallowed=false;
    let savedTransform;
    function move(){
        if(!launcher||!main||!document.body)return;
        const style=document.body.style;
        if(!state.preset||state.preset==='off'||playing){
            if(savedTransform!==undefined){
                if(savedTransform)style.transform=savedTransform;
                else style.removeProperty('transform');
                savedTransform=undefined;
            }
        }else if(innerWidth&&innerHeight){
            if(savedTransform===undefined)savedTransform=style.transform||'';
            style.transform=orbit(step,devicePixelRatio||1,innerWidth,innerHeight);
        }
    }
    function paint(){
        if(!main||!document.body)return;
        const level=playing?0:state.level||0;
        if(!level){veil?.remove();veil=null;return}
        if(!veil){
            veil=document.createElement('div');
            veil.style.cssText='all:initial!important;position:fixed!important;inset:0!important;margin:0!important;width:100vw!important;height:100vh!important;background:black!important;pointer-events:none!important;z-index:2147483647!important;transition:opacity 1s linear!important';
            document.documentElement.append(veil);
            try{veil.setAttribute('popover','manual');veil.showPopover()}
            catch(e){veil.removeAttribute('popover')}
        }
        veil.style.setProperty('opacity',String([0,.30,.65,1,1][level]),'important');
    }
    function media(){
        const active=Array.from(document.querySelectorAll('video,audio')).some(m=>!m.paused&&!m.ended&&m.readyState>=2);
        if(main||active)report(active);
        if(active!==playing){playing=active;paint();move()}
    }
    for(const name of ['playing','pause','ended'])document.addEventListener(name,media,true);
    media();setInterval(media,2000);
    if(!main)return;
    function poll(){
        const raw=window.__hlmoReadIdle();
        if(raw===previous)return;
        state=JSON.parse(raw);previous=raw;
        paint();move();
    }
    window.addEventListener('keydown',e=>{
        if(!e.repeat)swallowed=!!(state.guard||(!playing&&state.level>=3));
        if(swallowed){e.stopImmediatePropagation();e.preventDefault()}
        veil?.remove();veil=null;
    },true);
    window.addEventListener('keyup',e=>{
        if(swallowed){e.stopImmediatePropagation();e.preventDefault();swallowed=false}
    },true);
    document.addEventListener('fullscreenchange',()=>{veil?.remove();veil=null;paint()});
    window.addEventListener('resize',move);
    setInterval(()=>{if(state.preset!=='off'&&state.level<3){step++;move()}},60000);
    poll();setInterval(poll,150);
}
if(document.readyState==='loading')window.addEventListener('DOMContentLoaded',attachProtection,{once:true});
else attachProtection();
