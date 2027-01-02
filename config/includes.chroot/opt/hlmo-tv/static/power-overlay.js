// SPDX-License-Identifier: GPL-3.0-or-later
// Installed only in the isolated WPE world. A trusted hit must also match a
// physical left-button release observed by the privileged input manager.
(function installPowerOverlay(){
    const read=window.__hlmoReadPower, painted=window.__hlmoPowerPainted;
    if(typeof read!=='function')return;
    const labels={standby:'Standby', reboot:'Restart', poweroff:'Power off', cancel:'Cancel'};
    const icons={
        standby:'M3 4h18v13H3zM8 21h8M12 17v4',
        reboot:'M4 10a8 8 0 1 1 1 7M4 4v6h6',
        poweroff:'M12 2v10M6 5a9 9 0 1 0 12 0',
        cancel:'M6 6l12 12M18 6 6 18'
    };
    const css=powerPalette+`
      :host{color-scheme:dark}
      *{box-sizing:border-box}
      .shade{position:absolute;inset:0;display:grid;place-items:center;
        background:var(--scrim);-webkit-backdrop-filter:blur(1.05vh) saturate(.85);
        backdrop-filter:blur(1.05vh) saturate(.85);font:500 2.45vmin system-ui,sans-serif;
        color:var(--text);text-align:left;letter-spacing:normal;direction:ltr}
      .shade[data-standby=yes]{background:black;backdrop-filter:none;-webkit-backdrop-filter:none}
      .shade[data-standby=yes] .panel{display:none}
      .panel{width:53vmin;padding:3vmin;border-radius:var(--radius);
        background:var(--panel);border:1px solid var(--edge);
        box-shadow:inset 0 0 0 1px #ffffff36,0 2vmin 7vmin #0006}
      @supports (backdrop-filter:blur(1px)) or (-webkit-backdrop-filter:blur(1px)){
        .panel{background:var(--dialog)}
      }
      h1{font-size:3.3vmin;margin:.5vmin 1.6vmin 2.5vmin;line-height:1.2}
      p{font-size:2vmin;color:var(--muted);margin:0 1.6vmin 2.6vmin;overflow-wrap:anywhere}
      .option{cursor:pointer;display:flex;align-items:center;gap:2vmin;border-radius:var(--radius);
        padding:1.55vmin 1.9vmin;margin-top:.65vmin;border:2px solid var(--rim);background:var(--idle)}
      svg{width:3.1vmin;height:3.1vmin;fill:none;stroke:currentColor;stroke-width:1.8;
        stroke-linecap:round;stroke-linejoin:round}
      .selected{background:var(--selected);border-color:var(--focus);
        box-shadow:var(--focus-ring),var(--glow)}
      .danger svg{color:var(--accent);stroke-width:2.4}
      [data-theme=sakura] h1{font-family:Georgia,serif;font-weight:400}
      [data-theme=mistral] h1{font-weight:300;letter-spacing:.08em;text-shadow:0 0 .7em var(--accent)}
      [data-theme=cinema] h1{font-weight:300;border-bottom:1px solid var(--edge);padding-bottom:.3em}
      :is([data-theme=aero],[data-theme=aqua]) .option{text-shadow:0 1px .24em #002744}
    `;
    const paused=new Map();
    let host, shade, panel, previous='', holdUntil=0, current, press, rows=[];
    const pointer=window.__hlmoPowerPointer;
    function element(tag,parent,text){
        const node=document.createElement(tag);
        if(text)node.textContent=text;
        parent.append(node);return node;
    }
    function mount(theme){
        host=document.createElement('div');
        host.style.cssText='all:initial!important;position:fixed!important;inset:0!important;margin:0!important;width:100vw!important;height:100vh!important;z-index:2147483647!important;pointer-events:auto!important';
        const root=host.attachShadow({mode:'closed'});
        element('style',root,css);
        shade=element('div',root);shade.className='shade';
        shade.setAttribute('data-theme',theme);
        panel=element('section',shade);panel.className='panel';
        panel.setAttribute('role','dialog');panel.setAttribute('aria-label','Power');
        document.documentElement.append(host);
        try{host.setAttribute('popover','manual');host.showPopover()}
        catch(e){host.removeAttribute('popover')}
    }
    function option(id,selected,danger=false){
        const row=element('div',panel);rows.push(row);
        row.className='option'+(selected?' selected':'')+(selected&&danger?' danger':'');
        const ns='http://www.w3.org/2000/svg';
        const svg=document.createElementNS(ns,'svg'), path=document.createElementNS(ns,'path');
        svg.setAttribute('viewBox','0 0 24 24');path.setAttribute('d',icons[id]);
        svg.append(path);row.append(svg);element('span',row,labels[id]);
    }
    function draw(state){
        if(!host?.isConnected){
            // Local theme previews can differ from the saved theme used in media apps.
            const preview=location.origin==='http://127.0.0.1:8080'&&document.documentElement.dataset.theme;
            mount(preview||state.theme||'classic');
        }
        current=state;press=null;rows=[];
        panel.replaceChildren();
        const id=state.choices[state.index];
        shade.setAttribute('data-standby',state.working&&id==='standby'?'yes':'no');
        if(state.error){
            element('h1',panel,'Action unavailable');element('p',panel,state.error);
            option('cancel',true);
        }else if(state.working){
            element('h1',panel,labels[id]+'…');
        }else if(state.confirm===null){
            element('h1',panel,'Power');
            state.choices.forEach((choice,i)=>option(choice,i===state.index));
        }else{
            element('h1',panel,id==='standby'?'Enter standby?':labels[id]+' HLMO TV?');
            element('p',panel,id==='standby'?'Wi-Fi will disconnect. Press any remote key to wake.':
                'This will end the current session.');
            option('cancel',!state.confirm);option(id,state.confirm,id==='poweroff'||id==='reboot');
        }
        // Give the compositor a frame before acknowledging the revision.
        // Only a committed power action parks the page thread.
        requestAnimationFrame(()=>requestAnimationFrame(()=>{
            if(host?.isConnected&&previous===read()&&previous&&
               JSON.parse(previous).revision===state.revision)painted(state.revision,!!state.working);
        }));
    }
    function pause(media){
        if(!media.paused&&!media.ended){paused.set(media,media.currentSrc);media.pause()}
    }
    function poll(){
        if(!document.documentElement)return;
        const raw=read();
        if(raw===previous)return;
        const opening=!previous;
        previous=raw;
        if(!raw){
            host?.remove();host=panel=null;current=press=null;rows=[];
            holdUntil=performance.now()+150;
            for(const [media,source] of paused){
                if(media.isConnected&&media.paused&&!media.ended&&media.currentSrc===source)media.play().catch(()=>{});
            }
            paused.clear();return;
        }
        // Close in-page input modals when opening or committing power. Keep
        // the cursor visible across interactive revisions.
        const state=JSON.parse(raw);
        if(opening||state.working)document.dispatchEvent(new Event('hlmo:system-modal'));
        document.querySelectorAll('video,audio').forEach(pause);
        if(typeof painted==='function'){
            // Share only a local DOM generation with the launcher's sound
            // engine, before the black frame is acknowledged and DRM parks.
            // Both the timers and manual standby pass through this state.
            if(location.origin==='http://127.0.0.1:8080'&&state.working&&state.choices[state.index]==='standby')
                document.documentElement.dataset.hlmoAudioReset=String(state.revision);
            draw(state);
        }
    }
    document.addEventListener('playing',event=>{if(previous)pause(event.target)},true);
    function hit(event){
        if(!current||current.working||!host?.isConnected||!event.isTrusted||
           event.button!==0||event.pointerType!=='mouse'||!event.composedPath().includes(host))return -1;
        return rows.findIndex(row=>{
            const r=row.getBoundingClientRect();
            return event.clientX>=r.left&&event.clientX<r.right&&event.clientY>=r.top&&event.clientY<r.bottom;
        });
    }
    for(const name of ['keydown','keyup','keypress','click','contextmenu','auxclick',
                       'pointerdown','pointerup','pointercancel','mousedown','mouseup','wheel']){
        window.addEventListener(name,event=>{
            if(previous||performance.now()<holdUntil){
                if(name==='pointerdown'){
                    const row=hit(event);
                    press=row>=0?{revision:current.revision,row}:null;
                }else if(name==='pointerup'){
                    const row=hit(event);
                    if(row>=0&&press?.revision===current.revision&&press.row===row)
                        pointer?.(current.revision,row);
                    press=null;
                }else if(name==='pointercancel')press=null;
                event.stopImmediatePropagation();event.preventDefault();
            }
        },{capture:true,passive:false});
    }
    poll();setInterval(poll,100);
})();
