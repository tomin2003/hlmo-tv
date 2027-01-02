// SPDX-License-Identifier: GPL-3.0-or-later
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('config/includes.chroot/opt/hlmo-tv/static/pointer-cursor.js','utf8');
const handlers={},docHandlers={};
let host,timeout,delay,raises=0;
function element(tag){
 const style={setProperty(k,v){this[k]=v}};
 return {tag,style,dataset:{},attributes:{},children:[],setAttribute(k,v){this.attributes[k]=v},removeAttribute(k){delete this.attributes[k]},append(e){this.children.push(e)},attachShadow(){return this.shadow=element('shadow')},
         matches(q){return q===':popover-open'&&this.open},showPopover(){this.open=true;raises++},hidePopover(){this.open=false}};
}
const document={
 hidden:false,documentElement:{append(e){host=e;e.isConnected=true}},
 createElement:element,createElementNS:(ns,tag)=>element(tag),addEventListener(n,f){docHandlers[n]=f}
};
const window={__hlmoSoftwareCursor:true,addEventListener(n,f){handlers[n]=f}};
vm.runInNewContext(source,{window,document,Number,setTimeout(f,t){timeout=f;delay=t;return 1},clearTimeout(){timeout=null}});
const mouse={isTrusted:true,pointerType:'mouse',clientX:80,clientY:45};
assert.equal(host,undefined);
handlers.pointermove({...mouse,isTrusted:false});assert.equal(host,undefined);
handlers.pointermove({...mouse,pointerType:'touch'});assert.equal(host,undefined);
handlers.pointermove(mouse);assert.equal(host.open,true);assert.equal(host.style.transform,'translate(80px,45px) translate(-8.333333%,-8.333333%)');
const graphic=host.shadow.children[0], arrow=graphic.children[1];
assert.equal(arrow.tag,'path');assert.equal(arrow.attributes.fill,'#8cc9ff');
assert.equal(graphic.children[0].attributes.d,arrow.attributes.d);
assert(graphic.style.cssText.includes('transform-origin:8.333333% 8.333333%'));
handlers.pointerdown({...mouse,buttons:1});assert.equal(graphic.style.transform,'scale(.78)');
handlers.pointerup(mouse);assert.equal(graphic.style.transform,'scale(1)');
assert.equal(delay,3000);
assert.equal(raises,1);docHandlers['hlmo:input-modal']();assert.equal(raises,2);
docHandlers.toggle({target:{},newState:'open'});assert.equal(raises,3);
docHandlers.toggle({target:host,newState:'open'});assert.equal(raises,3);assert(host.style.cssText.includes('pointer-events:none!important'));
timeout();assert.equal(host.open,false);assert.equal(host.style.display,'none');
handlers.wheel(mouse);assert.equal(host.open,true);handlers.keydown();assert.equal(host.open,false);
handlers.pointerdown(mouse);assert.equal(host.open,true);docHandlers['hlmo:system-modal']();assert.equal(host.open,false);
handlers.pointerup(mouse);handlers.pointerout({relatedTarget:null});assert.equal(host.open,false);
window.__hlmoInputPowerVisible=()=>true;handlers.pointermove(mouse);assert.equal(host.open,false);
window.__hlmoInputPowerInteractive=()=>true;handlers.pointermove(mouse);assert.equal(host.open,true);
docHandlers['hlmo:system-modal']();window.__hlmoInputPowerInteractive=()=>false;handlers.pointermove(mouse);assert.equal(host.open,false);
window.__hlmoInputPowerVisible=()=>false;window.__hlmoReadInputTheme=()=>'sakura';handlers.pointermove(mouse);assert.equal(host.open,true);assert.equal(arrow.attributes.fill,'#f7a9ca');
document.hidden=true;docHandlers.visibilitychange();assert.equal(host.open,false);
console.log('Pointer visibility, timeout and input switching passed');
