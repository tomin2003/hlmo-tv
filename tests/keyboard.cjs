// Exercise the actual external keyboard handlers with a minimal DOM event fixture.
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const base=path.join(__dirname,'../config/includes.chroot/opt/hlmo-tv/static');
class Element{
 constructor(tag){this.tag=tag;this.children=[];this.style={};this.dataset={};this.isConnected=true;}
 append(node){this.children.push(node);node.parent=this}
 replaceChildren(){this.children=[]}
 attachShadow(){return new Element('shadow')}
 remove(){this.isConnected=false;if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this)}
 querySelector(tag){return this.children.find(x=>x.tag===tag)}
 setAttribute(name,value){this[name]=value}
 removeAttribute(name){delete this[name]}
}
class Field extends Element{constructor(){super('input');this.type='password'}}
const events={},edits=[],field=new Field();
const document={activeElement:field,body:new Element('body'),createElement:t=>new Element(t),execCommand:(...a)=>edits.push(a)};
const context={keyboardCSS:'',location:new URL('https://media.example/'),document,HTMLInputElement:Field,HTMLTextAreaElement:class{},window:{addEventListener:(k,fn)=>events[k]=fn}};
const code=['keyboard-layout.js','external-keyboard.js'].map(x=>fs.readFileSync(path.join(base,x),'utf8')).join('\n');
vm.runInNewContext(code,context);
const press=key=>{let prevented=false;events.keydown({key,preventDefault:()=>prevented=true,stopImmediatePropagation(){}});return prevented};
events.focusin({target:field});
assert.equal(document.body.children.length,1);
press('ArrowDown');press('Enter');assert.deepEqual(edits.pop(),['insertText',false,'q']);
press('ArrowRight');press('Enter');assert.deepEqual(edits.pop(),['insertText',false,'w']);
assert(press('Escape'));assert.equal(document.body.children.length,0);
assert(!press('Enter'));assert(press('F8'));press('Backspace');assert.deepEqual(edits.pop(),['delete']);
for(let i=0;i<5;i++)press('ArrowDown');
press('ArrowRight');press('ArrowRight');press('Enter');assert.deepEqual(edits.pop(),['delete']);
console.log('Password field, D-pad movement, editor commands, dismissal and manual activation passed (DOM fixture).');
