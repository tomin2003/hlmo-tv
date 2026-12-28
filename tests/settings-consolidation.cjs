// SPDX-License-Identifier: GPL-3.0-or-later
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const root='config/includes.chroot/opt/hlmo-tv/static/';
const read=name=>fs.readFileSync(root+name+'.js','utf8');
const parts=[],requests=[];
const detail={scrollTop:0,replaceChildren(){parts.length=0},contains(b){return parts.includes(b)}};
const preference={appearance:{theme:'classic'},time:{format:'24'},apps:{jellyfin:'old'}};
const system={storage:{mode:'Installed'}},power={minutes:0,timer:{minutes:0}};
const remote={devices:[],mapping:{}},bluetooth={available:true};
const display={mode:'auto'},advanced={ssh:{enabled:false},interfaces:[]},network={wifi:false};
const doc={activeElement:{dataset:{}}};
const stub=(name)=>d=>parts.push({name,data:d});
const ctx=vm.createContext({
    details:detail,category:'network',generation:0,busy:false,document:doc,
    $:()=>({hidden:false,dataset:{}}),controls:()=>[],focus:b=>{if(b)doc.activeElement=b},selectCategory(){},message(){},indicators(){},
    endpoint:(c,a)=>a?c+'/'+a:c,applyAppearance(){},refreshAppearance(){},
    api:async path=>{requests.push(path);return {
        preferences:preference,'system-page':{system,power},'display-page':{display,audio:{outputs:[]},appearance:preference.appearance},
        accessories:{remote,bluetooth},'network-page':{network,advanced},'apps/save':{jellyfin:'new'},
        'storage/initialize':{initialized:'uuid'},'storage/reset':{reset_pending:true},'power-settings/idle':{minutes:30,timer:{minutes:0}},
        'appearance/sounds':{theme:'classic',sounds:'quiet'},'remote/hold':{...remote,hold:2000},'ssh/toggle':{enabled:true}
    }[path]},
    appearanceMenu:stub('appearance'),timeMenu:stub('time'),applicationsMenu:stub('apps'),
    systemMenu:stub('system'),standbyMenu:stub('power'),storageMenu:stub('storage'),resetMenu:stub('resets'),
    diagnosticsMenu:stub('diagnostics'),displayMenu:stub('display'),menuSounds:stub('sounds'),audioControls(){},
    remoteMenu:stub('remote'),bluetoothMenu:stub('bluetooth'),networkMenu:stub('network'),advancedNetworkLink(){},advancedNetworkMenu:stub('advanced'),
    heading(){},empty(){},row:(parent,title,subtitle,value,callback,key)=>{
        const b={title,callback,dataset:{focus:key},classList:{add(){}}};parts.push(b);return b
    },
    setInterval(){}
});
vm.runInContext(read('settings')+'\n'+read('launcher')+'\n'+read('updates'),ctx);
const find=name=>parts.find(p=>p.name===name)?.data;
(async()=>{
    await ctx.load('preferences');
    assert.equal(find('apps').jellyfin,'old');
    await ctx.action('apps','save',{url:'new'});
    assert.equal(find('apps').jellyfin,'new');
    assert.equal(requests.filter(p=>p==='preferences').length,1);
    await ctx.load('system');
    await ctx.action('storage','initialize',{identity:'uuid'});
    assert.equal(find('storage').initialized,'uuid');
    await ctx.action('power-settings','idle',{key:'minutes',value:30});
    assert.equal(find('power').minutes,30);
    ctx.showSettingsSection('resets','system-resets');
    assert(find('resets'));
    await ctx.action('storage','reset',{kind:'settings'});
    assert.equal(find('resets').reset_pending,true);
    assert(ctx.leaveSettingsSection());
    assert(find('storage'));
    await ctx.load('remote');
    assert.equal(ctx.category,'accessories');
    assert(find('remote'));
    await ctx.action('remote','hold',{ms:2000});
    assert.equal(find('remote').hold,2000);
    ctx.leaveSettingsSection();
    assert(find('bluetooth'));
    await ctx.load('display');
    await ctx.action('appearance','sounds',{value:'quiet'});
    assert.equal(find('sounds').sounds,'quiet');
    assert(!find('power'));
    await ctx.load('network');
    ctx.showSettingsSection('advanced','network-advanced');
    await ctx.action('ssh','toggle',{on:true});
    assert.equal(find('advanced').ssh.enabled,true);
    ctx.leaveSettingsSection();
    assert(find('network'));
    assert.equal(ctx.packageLabel({available:0}),'0 updatable');
    assert.equal(ctx.packageLabel({available:null}),'Unknown');
    assert.equal(ctx.updatePhase({running:true,phase:'refreshing'}),'Refreshing package lists');
    assert.equal(ctx.updatePhase({running:true,phase:'upgrading'}),'Installing upgrades');
    assert.equal(ctx.updateSummary({upgraded:0,installed_packages:0}),'No packages changed');
    assert.equal(ctx.updateSummary({upgraded:4,installed_packages:1}),'4 upgraded · 1 newly installed');
    assert.equal(ctx.updateSummary({}),'Not verified');
    const nav=fs.readFileSync(root+'index.html','utf8');
    assert.deepEqual([...nav.matchAll(/data-category="([^"]+)"/g)].map(m=>m[1]),['network','accessories','display','preferences','updates','system']);
    assert.equal((nav.match(/class="category-icon"/g)||[]).length,6);
    assert.match(fs.readFileSync(root+'style.css','utf8'),/category-icon[^}]*color:inherit/);
    // First boot automatically requests discovery, no button press required.
    doc.documentElement={dataset:{}};
    const setupButtons=[],timers=[];
    let opened=null, completed=0, failed=false, nextPhase='scanning';
    ctx.prompt={classList:{add(){}},querySelector:()=>null};
    ctx.openPrompt=(kind,title)=>{opened=kind};
    ctx.el=()=>({setAttribute(){}});
    ctx.dialogActions=()=>({});
    ctx.button=(parent,label,fn)=>{const b={label,fn};setupButtons.push(b);return b};
    ctx.openSettings=name=>{opened=name};
    ctx.home=()=>{completed++};
    ctx.showFailure=()=>{failed=true};
    ctx.setTimeout=fn=>{timers.push(fn)};
    const api=ctx.api;
    ctx.api=async(path,data)=>{
        if(path==='first-boot/start'||path==='first-boot'){
            requests.push(path);
            return {pending:nextPhase!=='paired',phase:nextPhase,name:'Remote'};
        }
        if(path==='first-boot/stop')return {pending:true};
        if(path==='first-boot/complete'){
            assert.equal(data.confirmed,true);
            if(failed===false){failed=true;throw Error('Busy')}
            return {pending:false};
        }
        return api(path,data);
    };
    ctx.startFirstBoot();
    assert.equal(opened,null);
    doc.documentElement.dataset.firstBoot='pending';
    ctx.startFirstBoot();
    await new Promise(setImmediate);
    assert.equal(opened,'first-boot');
    assert.equal(requests.at(-1),'first-boot/start');
    assert.deepEqual(setupButtons.map(b=>b.label),['Try again','Manual setup','Skip for now']);
    nextPhase='paired';
    await timers.shift()();
    timers.shift()(); // Auto-continue without clicking a button.
    assert.equal(completed,1);
    assert.equal(doc.documentElement.dataset.firstBoot,undefined);
    // Manual fallback and explicit skip still work.
    doc.documentElement.dataset.firstBoot='pending';
    nextPhase='manual';
    setupButtons.length=0;
    ctx.startFirstBoot();
    await new Promise(setImmediate);
    await setupButtons[1].fn();
    assert.equal(opened,'accessories');
    await ctx.load('accessories');
    assert(parts.some(p=>p.dataset?.focus==='setup-done'));
    await setupButtons[2].fn();
    assert.equal(doc.documentElement.dataset.firstBoot,'pending');
    assert.equal(completed,1);
    await setupButtons[2].fn();
    assert.equal(doc.documentElement.dataset.firstBoot,undefined);
    assert.equal(completed,2);
    console.log('PASS automatic first boot, manual fallback, failure and persistent skip');
    console.log('PASS six categories, theme icons, nested pages and cross-category actions');
})().catch(e=>{console.error(e);process.exitCode=1});
