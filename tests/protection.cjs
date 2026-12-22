// SPDX-License-Identifier: GPL-3.0-or-later
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const script=name=>fs.readFileSync(__dirname+'/../config/includes.chroot/opt/hlmo-tv/static/'+name+'.js','utf8');
const themes=vm.runInNewContext(script('appearance').split('const hintModes')[0]+'\nObject.keys(themes)');
for(const theme of [...themes,'future']){
    const events={},timers={},reports=[],focus={},video={paused:true,readyState:4};
    const style={removeProperty(name){delete this[name]}};
    let veil,state={level:0,preset:'oled'};
    const root={dataset:{theme},append(node){veil=node}};
    const doc={body:{style},documentElement:root,activeElement:focus,
        querySelectorAll:()=>[video],addEventListener:(key,fn)=>events[key]=fn,
        createElement:()=>({remove(){veil=null},style:{setProperty(k,v){this[k]=v}},
            setAttribute(){},showPopover(){},removeAttribute(){}})};
    const win={addEventListener:doc.addEventListener,__hlmoReadIdle:()=>JSON.stringify(state),
        __hlmoPlayback:v=>reports.push(v)};
    win.top=win;
    const context={window:win,document:doc,location:{origin:'http://127.0.0.1:8080'},
        devicePixelRatio:2,innerWidth:1920,innerHeight:1080,setInterval:(fn,ms)=>timers[ms]=fn};
    vm.runInNewContext(script('protection'),context);
    assert.match(style.transform,/translate\(1.5px,0px\)/);
    const offsets=new Set();
    for(let i=0;i<8;i++){timers[60000]();offsets.add(style.transform)}
    assert.equal(offsets.size,8);
    const press=repeat=>{
        let consumed=0;
        events.keydown({repeat,preventDefault(){consumed++},stopImmediatePropagation(){consumed++}});
        return consumed;
    };
    state.level=1;timers[150]();assert.equal(veil.style.opacity,'0.3');
    state.level=2;timers[150]();assert.equal(veil.style.opacity,'0.65');
    state.level=3;timers[150]();assert.equal(veil.style.opacity,'1');
    assert.equal(press(false),2);assert.equal(veil,null);
    state.level=0;timers[150]();assert.equal(press(true),2);
    assert.equal(press(false),0);
    state.level=4;timers[150]();
    video.paused=false;events.playing();
    assert.equal(veil,null);assert.equal(reports.at(-1),true);
    assert.equal(style.transform,undefined);
    state.level=0;timers[150]();
    video.paused=true;events.pause();assert.equal(reports.at(-1),false);
    assert.ok(style.transform);
    state={level:0,preset:'off',guard:true};timers[150]();
    assert.equal(press(false),2);assert.equal(style.transform,undefined);
    assert.equal(doc.activeElement,focus);assert.equal(root.dataset.theme,theme);
}
console.log('PASS protection across '+themes.length+' themes, orbit, dimming, wake, playback and resume guard');

{
    const rows=new Map();
    let saved;
    const context={details:{},heading(){},empty(){},load(){},
        row:(_,title,description,label,select)=>rows.set(title,{label,select}),
        choose:(title,options,current,save)=>{
            assert.equal(current,'deep');
            assert.equal(options.map(o=>o.id).join(','),'s2idle,deep');
            save('s2idle');
        },
        action:(category,action,{key,value})=>{saved=[category,action,key,value]}};
    vm.runInNewContext(script('display'),context);
    const data={protection:'off',remotes:[],sleep_modes:['s2idle','deep'],sleep_mode:'deep'};
    context.protectionMenu(data);
    assert.match(rows.get('Sleep mode').label,/deep/);
    rows.get('Sleep mode').select();
    assert.deepEqual(saved,['display','idle','sleep_mode','s2idle']);
    rows.clear();
    context.protectionMenu({...data,sleep_modes:['deep'],modes:'[S3/deep]'});
    assert.equal(rows.has('Sleep mode'),false);
    assert.equal(rows.get('Sleep modes').select,undefined);
}
