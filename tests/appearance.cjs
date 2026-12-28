// SPDX-License-Identifier: GPL-3.0-or-later
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const footer={children:[],setAttribute(name,value){this[name]=value},replaceChildren(){this.children=[]},get childElementCount(){return this.children.length}};
const rows=[], root={dataset:{}};
const ctx=vm.createContext({document:{documentElement:root},$:()=>footer,
    api:()=>new Promise(()=>{}),endpoint:()=>'',details:{},prompt:{},heading(){},
    row(parent,title,sub,value,onclick){const r={title,onclick};rows.push(r);return r},
    el(tag,text,parent){const item={text,children:[],dataset:{}};parent.children?.push(item);return item},
    openPrompt(){},dialogActions(){},button:()=>({}),focus:item=>item.onfocus()});
vm.runInContext(fs.readFileSync('config/includes.chroot/opt/hlmo-tv/static/appearance.js','utf8'),ctx);
const keys=()=>footer.children.map(g=>g.children[0].text);
const mapped={up:'KEY_W',ok:'KEY_SELECT',back:'KEY_BACK',home:'KEY_F3'};
ctx.applyAppearance({theme:'aqua',hints:'auto',mapped,hint_source:'mapped'});
assert.deepEqual(keys(),['W ↓ ← →','Select','↩','F3']);
ctx.updateHintSource('keyboard');
assert.deepEqual(keys(),['↑ ↓ ← →','Enter','Esc','F12']);
ctx.updateHintSource('remote');
assert.deepEqual(keys(),['↑ ↓ ← →','OK','↩','⌂']);
ctx.updateHintSource('mapped');
assert.deepEqual(keys(),['W ↓ ← →','Select','↩','F3']);
for(const hints of ['keyboard','auto']){
    ctx.applyAppearance({hints,mapped,hint_source:'keyboard'});
    if(hints==='keyboard')ctx.updateHintSource('remote');
    assert.deepEqual(keys(),['↑ ↓ ← →','Enter','Esc','F12']);
}
ctx.applyAppearance({hints:'off'});
ctx.updateHintSource('remote');
assert.equal(footer['aria-hidden'],'true');
assert.deepEqual(keys(),['↑ ↓ ← →','Enter','Esc','F12']);
ctx.applyAppearance({theme:'aqua',hints:'remote',mapped:{home:''}});
ctx.updateHintSource('keyboard');
assert.equal(footer['aria-hidden'],'false');
assert.deepEqual(keys(),['↑ ↓ ← →','OK','↩','⌂']);
ctx.appearanceMenu({theme:'aqua',hints:'remote'});
assert.equal(rows.length,2);
rows[0].onclick();
assert.equal(rows.length,9);
assert.ok(rows.some(r=>r.title==='Mistral'));
rows.find(r=>r.title==='Sakura').onfocus();
ctx.updateHintSource('remote');
assert.equal(root.dataset.theme,'sakura');
ctx.promptCancel();
assert.equal(root.dataset.theme,'aqua');
console.log('PASS mapped, keyboard, remote and hidden hints and theme preview rollback');
ctx.applyAppearance({theme:'cinema',sounds:'quiet'});
assert.equal(root.dataset.sounds,'quiet');
ctx.applyAppearance({theme:'aqua',sounds:'off'});
assert.equal(root.dataset.sounds,'off');

// The initial document already has the saved palette when the API is offline.
root.dataset.theme='sakura';
ctx.api=async()=>{throw new Error('offline')};
ctx.refreshAppearance().then(()=>assert.equal(root.dataset.theme,'sakura'));
