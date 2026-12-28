// SPDX-License-Identifier: GPL-3.0-or-later
const themes={classic:'HLMO Classic',aqua:'Aqua',cinema:'Cinema',sakura:'Sakura',
    midnight:'Midnight',mistral:'Mistral',aero:'Frutiger Aero'};
const hintModes={auto:'Automatic',remote:'Remote',keyboard:'Keyboard',off:'Off'};
const soundLevels={normal:'Normal',quiet:'Quiet',off:'Off'};
const keyNames={UP:'↑',DOWN:'↓',LEFT:'←',RIGHT:'→',OK:'OK',ENTER:'Enter',SELECT:'Select',
    ESC:'Esc',BACK:'↩',HOME:'⌂',HOMEPAGE:'⌂',VOLUMEUP:'Vol +',VOLUMEDOWN:'Vol −',
    PLAYPAUSE:'▶Ⅱ',PREVIOUSSONG:'Prev',NEXTSONG:'Next',FASTFORWARD:'⏩',REWIND:'⏪'};

function hintGroups(mode,mapped={},source='keyboard'){
    const remote=mode==='remote'||(mode==='auto'&&source!=='keyboard');
    if(mode==='auto'&&source!=='mapped')mapped={};
    function key(action,fallback){
        const name=(mapped[action]||'').replace(/^(KEY|BTN)_/,'');
        return keyNames[name]||(/^[A-Z0-9]{1,6}$/.test(name)?name:fallback);
    }
    const arrows=['up','down','left','right'].map((a,i)=>remote?key(a,'↑↓←→'[i]):'↑↓←→'[i]);
    return [[arrows.join(' '),'Navigate'],[remote?key('ok','OK'):'Enter','Select'],
        [remote?key('back','↩'):'Esc','Back'],[remote?key('home','⌂'):'F12','Home']];
}

let appearanceRevision=0, hintMode='auto', hintSource='keyboard', hintMapping={};
function updateHintSource(source){
    if(!source||source===hintSource)return;
    hintSource=source;
    if(hintMode==='auto')renderHints();
}
function applyAppearance(d){
    appearanceRevision++;
    document.documentElement.dataset.sounds=d.sounds||'normal';
    document.documentElement.dataset.theme=Object.hasOwn(themes,d.theme)?d.theme:'classic';
    hintMode=d.hints||'auto';
    hintMapping=d.mapped||{};
    hintSource=d.hint_source||hintSource;
    renderHints();
}
function renderHints(){
    const footer=$('#hints');
    const off=hintMode==='off';
    footer.setAttribute('aria-hidden',String(off));
    // Keep the exact line breaks and font metrics, even for custom mappings.
    if(off&&footer.childElementCount)return;
    footer.replaceChildren();
    for(const [keys,actionName] of hintGroups(off?'auto':hintMode,hintMapping,hintSource)){
        const group=el('span',undefined,footer);
        el('kbd',keys,group);
        el('span',actionName,group);
    }
}
async function refreshAppearance(){
    const revision=++appearanceRevision;
    try{
        const d=await api(endpoint('appearance'));
        if(revision===appearanceRevision)applyAppearance(d);
    }catch(e){
        if(revision===appearanceRevision)applyAppearance({theme:document.documentElement.dataset.theme,hints:'auto'});
    }
}
function appearanceMenu(d){
    heading('Appearance');
    row(details,'Theme','Preview with ↑ and ↓, select to save',themes[d.theme],()=>{
        openPrompt('theme','Choose a theme');
        const list=el('div',undefined,prompt,'dialog-list');
        const root=document.documentElement;
        const restore=()=>{root.dataset.theme=d.theme};
        promptCancel=restore;
        let selected;
        for(const [id,title] of Object.entries(themes)){
            const item=row(list,title,'',id===d.theme?'✓':'',()=>{
                restore();closePrompt();
                if(id!==d.theme)action('appearance','theme',{value:id});
            });
            item.onfocus=()=>{root.dataset.theme=id};
            el('span',undefined,item,'swatch').dataset.theme=id;
            if(id===d.theme)selected=item;
        }
        button(dialogActions(),'Cancel',()=>closePrompt(true)).onfocus=restore;
        focus(selected);
    },'appearance-theme');
    row(details,'Control hints','Automatic follows connected remotes',hintModes[d.hints],()=>{
        choose('Control hints',Object.entries(hintModes).map(([id,label])=>({id,label})),
               d.hints,id=>action('appearance','hints',{value:id}));
    },'appearance-hints');
}
function menuSounds(d){
    row(details,'Menu sounds','Move, select and back follow the theme',soundLevels[d.sounds||'normal'],()=>{
        choose('Menu sounds',Object.entries(soundLevels).map(([id,label])=>({id,label})),
               d.sounds||'normal',id=>action('appearance','sounds',{value:id}));
    },'appearance-sounds');
}
refreshAppearance();
