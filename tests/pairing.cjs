// SPDX-License-Identifier: GPL-3.0-or-later
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const root=path.join(__dirname,'../config/includes.chroot/opt/hlmo-tv/static');
const requests=[],buttons={},timers=[];
let state={busy:true,attempt:'current'},notice;
const ui={
    pairingTimer:null,promptKind:'',prompt:{},category:'bluetooth',
    api:async(url,data)=>{if(data)requests.push(data);else return state},
    endpoint:()=>'/reply',setTimeout:cb=>timers.push(cb),
    openPrompt:kind=>{ui.promptKind=kind},closePrompt:cancel=>{
        ui.promptKind='';if(cancel)ui.promptCancel();
    },
    button:(parent,name,cb)=>{buttons[name]=cb},focus:()=>{},dialogActions:()=>({}),
    $:()=>({hidden:false}),load:()=>{},indicators:()=>{},message:m=>{notice=m}
};
vm.createContext(ui);
vm.runInContext(fs.readFileSync(path.join(root,'settings.js'),'utf8'),ui);
(async()=>{
    ui.watchPairing('current');
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(timers.length,1);
    state.prompt={id:1,kind:'confirm',message:'Confirm code'};
    await timers.shift()();
    buttons.Confirm();
    assert.equal(requests[0].id,1);
    assert.equal(requests[0].attempt,'current');
    assert.equal(requests[0].accept,true);
    state.prompt=null;
    await timers.shift()();
    buttons.Cancel();
    assert.equal(requests[1].cancel,true);
    state={busy:false,attempt:'current',error:'Pairing cancelled.'};
    await timers.shift()();
    assert.equal(notice,state.error);
    assert.equal(ui.pairingTimer,null);
    assert.equal(timers.length,0);
    console.log('PASS pairing confirmation, cancel and polling cleanup');
})().catch(err=>{console.error(err);process.exitCode=1});
