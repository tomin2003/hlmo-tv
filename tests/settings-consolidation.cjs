// SPDX-License-Identifier: GPL-3.0-or-later
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const root='config/includes.chroot/opt/hlmo-tv/static/';
const read=name=>fs.readFileSync(root+name+'.js','utf8');
const parts=[],rendered=[],requests=[];
const detail={scrollTop:0,replaceChildren(){parts.length=0},contains(){return false}};
const preference={appearance:{theme:'classic'},time:{format:'24'},apps:{jellyfin:'old'}};
const system={storage:{mode:'Installed'}};
const ctx=vm.createContext({
    details:detail,category:'network',generation:0,busy:false,document:{activeElement:{dataset:{}}},
    $:()=>({hidden:false}),controls:()=>[],focus(){},selectCategory(){},message(){},indicators(){},
    endpoint:(c,a)=>a?c+'/'+a:c,applyAppearance(){},
    api:async path=>{requests.push(path);return {
        preferences:preference,system,'apps/save':{jellyfin:'new'},'storage/initialize':{initialized:'uuid'}
    }[path]},
    appearanceMenu:d=>parts.push(['appearance',d]),timeMenu:d=>parts.push(['time',d]),
    applicationsMenu:d=>parts.push(['apps',d]),systemMenu:d=>parts.push(['system',d]),
    setInterval(){}
});
vm.runInContext(read('settings')+'\n'+read('launcher')+'\n'+read('updates'),ctx);
(async()=>{
    await ctx.load('preferences');
    assert.deepEqual(parts,[['appearance',preference.appearance],['time',preference.time],['apps',preference.apps]]);
    await ctx.action('apps','save',{url:'new'});
    assert.deepEqual(parts,[['appearance',preference.appearance],['time',preference.time],['apps',{jellyfin:'new'}]]);
    assert.equal(requests.filter(p=>p==='preferences').length,1);
    await ctx.load('system');
    await ctx.action('storage','initialize',{identity:'uuid'});
    assert.equal(parts[0][1].storage.initialized,'uuid');
    assert.equal(ctx.packageLabel({available:0}),'0 updatable');
    assert.equal(ctx.packageLabel({available:null}),'Unknown');
    assert.equal(ctx.updatePhase({running:true,phase:'refreshing'}),'Refreshing package lists');
    assert.equal(ctx.updatePhase({running:true,phase:'upgrading'}),'Installing upgrades');
    assert.equal(ctx.updateSummary({upgraded:0,installed_packages:0}),'No packages changed');
    assert.equal(ctx.updateSummary({upgraded:4,installed_packages:1}),'4 upgraded · 1 newly installed');
    assert.equal(ctx.updateSummary({}),'Not verified');
    const nav=fs.readFileSync(root+'index.html','utf8');
    assert(nav.includes('data-category="preferences"'));
    for(const obsolete of ['appearance','apps','time','storage'])assert(!nav.includes('data-category="'+obsolete+'"'));
    console.log('PASS consolidated settings actions and update feedback');
})().catch(e=>{console.error(e);process.exitCode=1});
