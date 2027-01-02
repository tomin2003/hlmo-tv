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
    // Use one in-page modal at a time. Never ask Cog for a separate popup surface.
    const themes=['classic','aqua','cinema','sakura','midnight','mistral','aero'];
    const readTheme=window.__hlmoReadInputTheme, readPower=window.__hlmoInputPowerVisible;
    const theme=()=>{
        const saved=typeof readTheme==='function'?readTheme().trim():'';
        return themes.includes(saved)?saved:'classic';
    };
    const powerOpen=()=>typeof readPower==='function'&&!!readPower();
    let host, target, root, panel, mode, shifted=false, row=0, col=0, buttons=[];
    let blockedField=null, suspended=false;
    let choices=[], index=0, optionList, observer;
    const consumed=new Set();
    const cue=name=>{if(typeof playExternalSound==='function')playExternalSound(name)};
    const eligible=t=>t&&!t.disabled&&!t.readOnly&&!t.matches?.(':disabled')&&
        (t instanceof HTMLTextAreaElement || t instanceof HTMLInputElement && ['text','password','search','email','url','tel'].includes(t.type));
    const dropdown=t=>t instanceof HTMLSelectElement&&!t.multiple&&t.size<=1&&!t.matches(':disabled');
    const enabled=o=>!o.disabled&&!o.hidden&&!o.closest('optgroup')?.disabled&&!o.closest('optgroup')?.hidden;
    const active=()=>{
        let field=document.activeElement;
        while(field?.shadowRoot?.activeElement)field=field.shadowRoot.activeElement;
        return field;
    };
    function dismiss(){
        observer?.disconnect();observer=null;
        if(host)host.remove();
        host=target=root=panel=optionList=null;mode=null;buttons=[];choices=[];
    }
    const visible=t=>t?.isConnected&&t.getClientRects().length&&
        !['hidden','collapse'].includes(window.getComputedStyle?.(t)?.visibility);
    // Keep auto-opening suppressed for a field explicitly dismissed by the
    // user, until it loses focus/becomes hidden or is explicitly activated.
    function dismissForField(){
        const field=active();
        if(eligible(field))blockedField=field;
        dismiss();
    }
    function valid(){
        return host?.isConnected&&visible(target)&&active()===target&&
            (mode==='select'?dropdown(target):eligible(target));
    }
    function mount(t,kind){
        if(!document.body||powerOpen())return false;
        dismiss();target=t;mode=kind;
        host=document.createElement('div');host.dataset.hlmoInput=kind;
        host.style.cssText='all:initial!important;position:fixed!important;inset:0!important;margin:0!important;width:100vw!important;height:100vh!important;z-index:2147483647!important;pointer-events:none!important;display:block!important;box-sizing:border-box!important';
        root=host.attachShadow({mode:'closed'});
        const style=document.createElement('style');style.textContent=inputPalette+keyboardCSS+`
          *{box-sizing:border-box}
          .shade{position:absolute;inset:0;display:grid;place-items:end center;padding:2vh 0;
            color:var(--text);font:clamp(16px,2.4vh,30px) system-ui,sans-serif;
            direction:ltr;text-align:left;letter-spacing:normal}
          .shade.select{place-items:center;padding:4vh 4vw;background:var(--scrim);pointer-events:auto}
          section{pointer-events:auto;padding:1em;background:var(--panel);border:1px solid var(--edge);
            border-radius:var(--radius);box-shadow:0 1em 3em #0007;color:var(--text);width:min(84vw,48em)}
          @supports (backdrop-filter:blur(1px)) or (-webkit-backdrop-filter:blur(1px)){
            section{background:var(--dialog);-webkit-backdrop-filter:blur(.68em) saturate(135%);
                backdrop-filter:blur(.68em) saturate(135%)}
          }
          button{background:var(--idle);color:inherit;font:inherit;border:2px solid var(--rim);
            border-radius:var(--radius);cursor:pointer;min-width:0;box-shadow:inset 0 1px #ffffff38}
          #prompt .keys button,.dialog-actions button{border-radius:var(--radius)}
          button[data-selected]{border-color:var(--focus);background:var(--selected);
            box-shadow:var(--focus-ring),var(--glow)}
          button:disabled{opacity:.55;cursor:default}
          .dialog-actions{margin-top:.4em}
          .select section{width:min(68vw,34em);max-height:88vh;display:flex;flex-direction:column;gap:.45em}
          h2{font-size:1.2em;margin:0 .2em .15em;overflow-wrap:anywhere}
          .list{min-height:0;overflow-y:auto;overscroll-behavior:contain;padding:.35em;scroll-padding:.35em}
          .choice{width:100%;display:flex;align-items:center;text-align:left;padding:.55em .75em;margin:.2em 0;gap:.75em}
          .choice span:first-child{flex:1;overflow-wrap:anywhere;white-space:pre-wrap}
          .choice span:last-child{flex:none;color:var(--accent)}
          .group{font-size:.82em;color:var(--muted);padding:.6em .75em .1em;overflow-wrap:anywhere}
          .empty{color:var(--muted);padding:.5em}
          [data-theme=sakura] h2{font-family:Georgia,serif;font-weight:400}
          :is([data-theme=aero],[data-theme=aqua],[data-theme=mistral]) button{text-shadow:0 1px .24em #002744}
          @media(max-height:550px){.shade{padding:1vh 0}section{padding:.55em}#prompt .keys button{min-height:1.45em;padding:.05em 0}}
        `;root.append(style);
        const shade=document.createElement('div');shade.className='shade '+kind;shade.dataset.theme=theme();
        root.append(shade);panel=document.createElement('section');panel.id='prompt';
        panel.setAttribute('role','dialog');panel.setAttribute('aria-label',kind==='select'?'Choose option':'Keyboard');
        panel.setAttribute('aria-modal','true');shade.append(panel);
        // Keep the editable/select field focused. Buttons work with a mouse too.
        for(const name of ['pointerdown','mousedown'])(kind==='select'?shade:panel).addEventListener(name,e=>e.preventDefault());
        shade.addEventListener('click',e=>{if(e.target===shade&&kind==='select')dismiss()});
        const full=document.fullscreenElement;
        (full&&!['VIDEO','IFRAME'].includes(full.tagName)?full:document.body).append(host);
        if(typeof host.showPopover==='function'){
            try{host.setAttribute('popover','manual');host.showPopover()}
            catch(e){host.removeAttribute('popover')}
        }
        document.dispatchEvent?.(new Event('hlmo:input-modal'));
        return true;
    }
    function edit(key){
        if(!valid()){dismiss();return}
        if(key==='Shift'){shifted=!shifted;draw();return}
        if(key==='Cancel'){dismissForField();return}
        if(key==='Enter'){
            const input=target;dismissForField();
            if(input instanceof HTMLTextAreaElement) document.execCommand('insertText',false,'\n');
            else if(input.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',bubbles:true,cancelable:true}))){
                if(input.form)input.form.requestSubmit();
            }
            input.dispatchEvent(new KeyboardEvent('keyup',{key:'Enter',code:'Enter',bubbles:true}));
            return;
        }
        if(key==='Clear')target.select();
        if(key==='Delete'||key==='Clear')document.execCommand('delete');
        else document.execCommand('insertText',false,key==='Space'?' ':key);
    }
    function paint(){
        buttons.flat().forEach(b=>b.removeAttribute('data-selected'));
        buttons[row][col].setAttribute('data-selected','');
    }
    function draw(){
        panel.replaceChildren();
        const grid=document.createElement('div');grid.className='keys';panel.append(grid);
        function make(parent,k){
            const b=document.createElement('button');b.type='button';b.tabIndex=-1;
            b.textContent=k==='Delete'?'⌫ Delete':k==='Enter'?'OK':k==='Shift'&&shifted?'Shift ✓':k;
            b.dataset.key=k;b.onclick=e=>{if(e?.isTrusted)cue(k==='Cancel'?'back':'select');edit(k)};parent.append(b);return b;
        }
        buttons=drawKeyboardKeys(grid,shifted,make);
        const actions=document.createElement('div');actions.className='dialog-actions';panel.append(actions);
        buttons.push(['Shift','Space','Delete','Clear','Enter','Cancel'].map(k=>make(actions,k)));
        paint();
    }
    function show(t){
        if(!eligible(t)||!visible(t)||active()!==t||host&&target===t)return;
        if(!mount(t,'keyboard'))return;
        blockedField=null;
        row=col=0;shifted=false;draw();
    }
    function choose(i){
        const select=target, option=choices[i]?.option;
        if(!valid()||!option||!enabled(option)||!Array.from(select.options).includes(option)){
            dismiss();return;
        }
        const changed=select.selectedIndex!==option.index;
        select.selectedIndex=option.index;
        dismiss();
        if(changed){
            select.dispatchEvent(new Event('input',{bubbles:true,composed:true}));
            select.dispatchEvent(new Event('change',{bubbles:true}));
        }
    }
    function paintChoice(){
        for(let i=0;i<choices.length;i++){
            const item=choices[i].button;
            if(i===index)item.setAttribute('data-selected','');
            else item.removeAttribute('data-selected');
        }
        choices[index]?.button.scrollIntoView({block:'nearest'});
    }
    function showChoices(select){
        if(!dropdown(select)||!visible(select)||powerOpen())return;
        if(host&&target===select&&mode==='select')return;
        select.focus({preventScroll:true});
        if(active()!==select||!mount(select,'select'))return;
        const h=document.createElement('h2');
        h.textContent=select.getAttribute('aria-label')||select.labels?.[0]?.textContent.trim()||'Choose option';
        panel.append(h);
        optionList=document.createElement('div');optionList.className='list';
        optionList.setAttribute('role','listbox');panel.append(optionList);
        let lastGroup=null;
        for(const option of select.options){
            const group=option.closest('optgroup');
            if(option.hidden||group?.hidden)continue;
            if(group!==lastGroup&&group){
                const label=document.createElement('div');label.className='group';label.textContent=group.label;
                optionList.append(label);
            }
            lastGroup=group;
            const button=document.createElement('button');
            button.type='button';button.className='choice';button.tabIndex=-1;
            button.disabled=!enabled(option);button.setAttribute('role','option');
            button.setAttribute('aria-selected',String(option.selected));
            const label=document.createElement('span');label.textContent=option.label;
            const mark=document.createElement('span');mark.textContent=option.selected?'✓':'';
            button.append(label,mark);
            const i=choices.length;choices.push({button,option});button.onclick=e=>{if(e?.isTrusted)cue('select');choose(i)};
            optionList.append(button);
        }
        index=choices.findIndex(c=>c.option.selected&&!c.button.disabled);
        if(index<0)index=choices.findIndex(c=>!c.button.disabled);
        if(!choices.some(c=>!c.button.disabled)){
            const empty=document.createElement('p');empty.className='empty';empty.textContent='No available options';
            panel.append(empty);
        }
        paintChoice();
        observer=new MutationObserver(()=>dismiss());
        observer.observe(select,{subtree:true,childList:true,attributes:true,characterData:true,
            attributeFilter:['disabled','hidden','label','selected','multiple','size']});
    }
    function moveChoice(direction){
        for(let i=index+direction;i>=0&&i<choices.length;i+=direction){
            if(!choices[i].button.disabled){index=i;paintChoice();return}
        }
    }
    function fieldFrom(e){
        const path=e.composedPath();
        return path.find(dropdown)||path.find(n=>n instanceof HTMLLabelElement&&dropdown(n.control))?.control;
    }
    function consume(e){e.preventDefault();e.stopImmediatePropagation()}
    // Native select menus are normally opened from mousedown or a keyboard
    // default action, before the page receives change. Stop those actions.
    for(const name of ['pointerdown','mousedown','click']){
        window.addEventListener(name,e=>{
            if(powerOpen()){dismissForField();e.preventDefault();return}
            if(e.button!==0)return;
            if(e.isTrusted)suspended=false;
            const select=fieldFrom(e);
            if(!select){
                // A click on a field which already has focus must reopen the
                // keyboard even if focusin does not fire a second time.
                if(name==='click'){
                    const field=e.composedPath().find(eligible);
                    if(field&&active()===field)show(field);
                }
                return;
            }
            consume(e);
            if(name==='click'){if(e.isTrusted)cue('select');showChoices(select);}
        },true);
    }
    function reconcileFocus(){
        const field=active();
        if(blockedField&&(field!==blockedField||!visible(blockedField)))blockedField=null;
        if(suspended||document.hidden){if(host)dismiss();return}
        if(host&&!valid())dismiss();
        // SPA views may focus a field before its transition makes it visible,
        // or preserve the same field across visits. Reconcile actual focus
        // rather than depending solely on a fresh focusin event. Idle pages
        // without an active editing field don't need a native power check.
        const pending=!host&&field!==blockedField&&eligible(field)&&visible(field);
        if(!host&&!pending)return;
        if(powerOpen()){dismissForField();return}
        if(pending)show(field);
    }
    window.addEventListener('focusin',reconcileFocus,true);
    window.addEventListener('focusout',e=>{
        const field=e.composedPath()[0];
        if(field===blockedField)blockedField=null;
        if(field===target)dismiss();
    },true);
    for(const name of ['pagehide','blur'])window.addEventListener(name,()=>{
        suspended=true;dismiss();blockedField=null;consumed.clear();
    });
    for(const name of ['pageshow','focus'])window.addEventListener(name,()=>{
        suspended=false;reconcileFocus();
    });
    document.addEventListener('visibilitychange',()=>{
        if(document.hidden){dismiss();blockedField=null}
        else reconcileFocus();
    });
    document.addEventListener('fullscreenchange',dismissForField);
    document.addEventListener('hlmo:system-modal',dismissForField);
    setInterval(reconcileFocus,150);
    reconcileFocus();
    window.addEventListener('keyup',e=>{
        if(e.isTrusted&&consumed.delete(e.key))consume(e);
    },true);
    window.addEventListener('keypress',e=>{if(e.isTrusted&&consumed.has(e.key))consume(e)},true);
    window.addEventListener('keydown',e=>{
        if(powerOpen()){dismissForField();consumed.add(e.key);consume(e);return}
        if(e.isTrusted)suspended=false;
        if(host&&!valid())dismiss();
        const focused=active();
        // Releasing OK/Back after a modal closes must not activate the
        // underlying app or immediately reopen the same modal on repeat.
        if(!host&&e.repeat&&consumed.has(e.key)){consume(e);return}
        if(e.key==='F8'){
            consumed.add(e.key);consume(e);
            if(e.repeat)return;
            if(e.isTrusted)cue(host?'back':'select');
            if(host)dismissForField();
            else if(dropdown(focused))showChoices(focused);
            else if(eligible(focused))show(focused);
            else Array.from(document.querySelectorAll('input,textarea')).find(t=>eligible(t)&&visible(t))?.focus();
            return;
        }
        if(!host&&e.isTrusted&&eligible(focused)&&visible(focused)&&e.key==='Enter'){
            consumed.add(e.key);consume(e);
            if(!e.repeat){cue('select');show(focused);}
            return;
        }
        // Plain D-pad directions belong to the web application's focus
        // navigation until OK explicitly opens a select. Alt+Down/Up and
        // F4 are desktop popup shortcuts and must also stay in-page.
        if(!host&&dropdown(focused)&&(['Enter',' ','Spacebar','F4'].includes(e.key)||
                e.altKey&&['ArrowDown','ArrowUp'].includes(e.key))){
            consumed.add(e.key);consume(e);
            if(!e.repeat){if(e.isTrusted)cue('select');showChoices(focused);}
            return;
        }
        if(!host)return;
        if(e.key==='Tab'){dismissForField();return}
        const back=['Escape','BrowserBack','GoBack'].includes(e.key);
        if(mode==='select'){
            // Even type-ahead keys must not change the underlying native select
            // until the modal explicitly commits an option.
            consumed.add(e.key);consume(e);
            if(!back&&!['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Enter',' ','Spacebar','Home','End'].includes(e.key))return;
            if(back){if(e.isTrusted&&!e.repeat)cue('back');dismiss();return}
            if(['Enter',' ','Spacebar'].includes(e.key)){if(!e.repeat&&index>=0){if(e.isTrusted)cue('select');choose(index);}return}
            const previous=index;
            if(e.key==='Home'||e.key==='End'){
                index=e.key==='Home'?choices.findIndex(c=>!c.button.disabled):choices.map(c=>!c.button.disabled).lastIndexOf(true);
                paintChoice();if(index!==previous&&e.isTrusted)cue('move');return;
            }
            moveChoice(['ArrowDown','ArrowRight'].includes(e.key)?1:-1);
            if(index!==previous&&e.isTrusted)cue('move');return;
        }
        if(!back&&!['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Enter','Backspace'].includes(e.key))return;
        consumed.add(e.key);consume(e);
        if(back){if(e.isTrusted&&!e.repeat)cue('back');dismissForField();return}
        if(e.key==='Enter'){if(!e.repeat){const key=buttons[row][col].dataset.key;if(e.isTrusted)cue(key==='Cancel'?'back':'select');edit(key)}return}
        if(e.key==='Backspace'){if(e.isTrusted)cue('select');edit('Delete');return}
        const previousRow=row,previousCol=col;
        if(e.key==='ArrowDown'||e.key==='ArrowUp'){
            const next=Math.max(0,Math.min(buttons.length-1,row+(e.key==='ArrowDown'?1:-1)));
            if(next!==row&&(next===buttons.length-1||row===buttons.length-1)){
                const from=row===buttons.length-1?6:10,to=next===buttons.length-1?6:10;
                col=Math.floor((col+.5)*to/from);
            }
            row=next;
        }
        col=Math.max(0,Math.min(buttons[row].length-1,col+(e.key==='ArrowRight')-(e.key==='ArrowLeft')));paint();
        if(e.isTrusted&&(row!==previousRow||col!==previousCol))cue('move');
    },true);
}
