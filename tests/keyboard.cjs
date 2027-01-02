// Exercise the actual external input handlers with a minimal DOM event fixture.
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const base=path.join(__dirname,'../config/includes.chroot/opt/hlmo-tv/static');
class Element{
 constructor(tag){this.tag=tag;this.children=[];this.style={};this.dataset={};this.isConnected=true;}
 append(...nodes){for(const node of nodes){this.children.push(node);node.parent=this}}
 replaceChildren(){this.children=[]}
 attachShadow(){return this.shadow=new Element('shadow')}
 remove(){this.isConnected=false;if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this)}
 setAttribute(name,value){this[name]=value}
 getAttribute(name){return this[name]||null}
 removeAttribute(name){delete this[name]}
 addEventListener(){}
 matches(q){return q===':disabled'&&this.disabled}
 closest(){return null}
 getClientRects(){return this.isConnected&&!this.hidden?[{}]:[]}
 scrollIntoView(){}
 focus(){document.activeElement=this}
}
class Field extends Element{constructor(){super('input');this.type='password'}}
class Select extends Element{
 constructor(options){super('select');this.options=options.map((o,i)=>({...o,index:i,closest:()=>null}));this.size=0;this.selectedIndex=0;this.events=[]}
 dispatchEvent(e){this.events.push(e.type)}
}
const events={},docEvents={},edits=[],cues=[],field=new Field();
const document={activeElement:field,body:new Element('body'),createElement:t=>new Element(t),execCommand:(...a)=>edits.push(a),
 addEventListener:(k,fn)=>docEvents[k]=fn};
let power='',observer,poll;
const context={playExternalSound:name=>cues.push(name),keyboardCSS:'',inputPalette:fs.readFileSync(path.join(base,'palette.css'),'utf8'),
 location:new URL('https://media.example/'),document,HTMLInputElement:Field,HTMLTextAreaElement:class{},
 HTMLSelectElement:Select,HTMLLabelElement:class{},Event:class{constructor(type){this.type=type}},
 MutationObserver:class{constructor(fn){observer=fn}observe(){}disconnect(){}},
 setInterval:fn=>{poll=fn;return 1},clearInterval(){},
 window:{__hlmoReadInputTheme:()=> 'sakura',__hlmoInputPowerVisible:()=>power,addEventListener:(k,fn)=>events[k]=fn}};
const code=['keyboard-layout.js','external-keyboard.js'].map(x=>fs.readFileSync(path.join(base,x),'utf8')).join('\n');
vm.runInNewContext(code,context);
const ev=(target,extras={})=>({target,composedPath:()=>[target],preventDefault(){this.prevented=true},stopImmediatePropagation(){},...extras});
const press=(key,extras={})=>{const e=ev(document.activeElement,{key,isTrusted:true,...extras});events.keydown(e);
 if(!extras.repeat)events.keyup(ev(document.activeElement,{key,isTrusted:true}));
 return !!e.prevented};
const modal=()=>document.body.children[0];
// Already-focused input is discovered even without a focusin event.
assert.equal(document.body.children.length,1);
assert.equal(modal().shadow.children[1].dataset.theme,'sakura');
assert.match(modal().shadow.children[0].textContent,/background:var\(--selected\)/);
press('ArrowDown');press('Enter');assert.deepEqual(edits.pop(),['insertText',false,'q']);
assert.deepEqual(cues,['move','select']);
press('ArrowRight');press('Enter');assert.deepEqual(edits.pop(),['insertText',false,'w']);
assert(press('Escape'));assert.equal(document.body.children.length,0);
assert.deepEqual(cues.slice(-3),['move','select','back']);
poll();assert(!modal(),'Back must not immediately reopen the keyboard');
assert(!press('Enter',{isTrusted:false}),'synthetic submit must reach the app');
assert(press('Enter'));assert(modal(),'OK reopens the still-focused input');
press('Escape');poll();assert(!modal());
const inputClick=ev(field,{button:0});events.click(inputClick);assert(modal(),'click reopens focused field');
press('Escape');assert(press('F8'));press('Backspace');assert.deepEqual(edits.pop(),['delete']);
for(let i=0;i<5;i++)press('ArrowDown');
press('ArrowRight');press('ArrowRight');press('Enter');assert.deepEqual(edits.pop(),['delete']);
press('Escape');
// Jellyfin can focus a field before its SPA transition exposes it.
const search=new Field();search.type='search';search.hidden=true;search.focus();
events.focusin(ev(search));assert(!modal());search.hidden=false;poll();assert(modal());
press('Escape');poll();assert(!modal());
search.hidden=true;poll();search.hidden=false;poll();assert(modal(),'reused visible search field');
const select=new Select([{label:'Original',selected:true},{label:'Disabled',disabled:true},{label:'Hidden',hidden:true},{label:'New'}]);
select.focus();events.focusin(ev(select));
assert(!modal());
for(const key of ['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'])assert(!press(key),'closed select must pass D-pad to app');
assert(!modal());
assert(press('Enter'));assert.equal(modal().dataset.hlmoInput,'select');
assert.equal(modal().shadow.children[1].dataset.theme,'sakura');
assert(press('ArrowDown'));assert(press('n'));assert.equal(select.selectedIndex,0);
const beforeEdge=cues.length;assert(press('ArrowDown'));assert.equal(cues.length,beforeEdge);
assert(press('Enter'));assert.equal(select.selectedIndex,3);
assert.deepEqual(select.events,['input','change']);assert(!modal());
const next=new Select([{label:'Next field',selected:true},{label:'Next option'}]);
assert(!press('ArrowDown'));next.focus();events.focusin(ev(next));
assert(press('Enter'));assert.equal(modal().shadow.children[1].children[0].children[1].children[0].children[0].textContent,'Next field');
assert(!modal().shadow.children[1].children[0].children.some(c=>c.className==='hint'));
press('Escape');select.focus();events.focusin(ev(select));
press('Enter');press('Escape');assert.equal(select.selectedIndex,3);assert(!modal());
const pointer=ev(select,{button:0});events.pointerdown(pointer);assert(pointer.prevented);assert(!modal());
const mouse=ev(select,{button:0});events.mousedown(mouse);assert(mouse.prevented);assert(!modal());
const click=ev(select,{button:0});events.click(click);assert(click.prevented);assert(modal());
observer();assert(!modal());
press('Enter');docEvents['hlmo:system-modal']();assert(!modal());
power='{}';assert(press('Enter'));assert(!modal());power='';
press('Enter');events.pagehide();assert(!modal());events.pageshow();
// Even if an app or engine misses focusout, don't keep a stale menu.
press('Enter');next.focus();poll();assert(!modal());
select.focus();select.multiple=true;assert(!press('Enter'));assert(!modal());
console.log('Password keyboard, themed select, native event interception, selection, cancel and lifecycle passed (DOM fixture).');
