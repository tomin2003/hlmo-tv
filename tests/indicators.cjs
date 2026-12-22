// Test the actual header rendering and single-flight guard without a browser dependency.
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const root=path.join(__dirname,'../config/includes.chroot/opt/hlmo-tv/static');
const source=fs.readFileSync(path.join(root,'navigation.js'),'utf8');
const code=source.slice(source.indexOf('let indicatorPolling='),source.indexOf('let volumePolling='));
const nodes=Object.fromEntries(['wifi-icon','bt-icon','ethernet-icon','clock'].map(id=>[id,{
    classList:{toggle(name,value){this[name]=value}}
}]));
let requests=0,resolve,reject;
let hintSource;
const context={updateHintSource:value=>{hintSource=value},$:id=>nodes[id.slice(1)],endpoint:c=>'/api/settings/'+c,api:route=>{
    assert.equal(route,'/api/settings/indicators');
    requests++;
    return new Promise((ok,fail)=>{resolve=ok;reject=fail});
}};
vm.createContext(context);
vm.runInContext(code,context);
const tick=()=>vm.runInContext('indicators()',context);
const wifi=nodes['wifi-icon'],bt=nodes['bt-icon'];
async function next(state){
    const pending=tick();
    resolve({wifi_available:true,bt_available:true,clock:'12:34',...state});
    await pending;
}
function icon(node,name){
    assert.equal(node.src,'/static/icons/'+name+'.svg');
    assert(fs.existsSync(path.join(root,'icons',name+'.svg')));
}
(async()=>{
    const first=tick();await tick();assert.equal(requests,1);
    resolve({wifi_available:true,wifi:false,wifi_enabled:false,bt_available:true,bluetooth:false,bt_connected:false,clock:'10:11',hint_source:'remote'});
    await first;assert.equal(hintSource,'remote');icon(wifi,'wifi-off');icon(bt,'bluetooth-off');
    await next({wifi_enabled:true,wifi:false,bluetooth:true,bt_connected:false,bt_busy:true});
    icon(wifi,'wifi-idle');icon(bt,'bluetooth-idle');assert(bt.classList['radio-busy']);
    for(const [strength,name] of [[0,'wifi-1'],[44,'wifi-1'],[45,'wifi-2'],[74,'wifi-2'],[75,'wifi-3'],[100,'wifi-3'],[null,'wifi-unknown']]){
        await next({wifi:true,wifi_signal:strength,ethernet:true,bluetooth:true,bt_connected:true});
        icon(wifi,name);icon(bt,'bluetooth-connected');
        assert.equal(nodes['ethernet-icon'].hidden,false);assert.equal(bt.classList['radio-busy'],false);
    }
    await next({wifi_available:false,bt_available:false,ethernet:false});
    assert(wifi.hidden&&bt.hidden&&nodes['ethernet-icon'].hidden);
    assert.equal(nodes.clock.textContent,'12:34');
    const pending=tick();reject(Error('temporary unavailable'));await pending;
    await next({wifi_enabled:true,wifi:false,bluetooth:true,bt_connected:null});
    assert.equal(bt.title,'Bluetooth connection status unavailable');
    assert.equal(wifi.title,'Wi-Fi disconnected');
    console.log('PASS header Wi-Fi levels, disabled/disconnected states, Bluetooth link/discovery, independent clock and one outstanding request');
})().catch(err=>{console.error(err);process.exitCode=1});
