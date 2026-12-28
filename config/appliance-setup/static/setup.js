/* SPDX-License-Identifier: GPL-3.0-or-later */
'use strict';
const stage = document.querySelector('#stage');
const back = document.querySelector('#back');
const next = document.querySelector('#next');
const hint = document.querySelector('#hint');
const stepLabel = document.querySelector('#step-label');
const token = document.querySelector('meta[name=setup-token]').content;
let page='welcome', country=null, zone=null, drive=null, ticket=null, details=false, poll=null, generation=0, busy=false;
let countries=[];
const el=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e};
function section(title,description){
    stage.replaceChildren();
    const layout=el('div','panel'), intro=el('div','intro'), content=el('div');
    intro.append(el('h1','',title),el('p','',description));layout.append(intro,content);stage.append(layout);
    return {intro,content};
}
function button(text,action,cls='secondary'){
    const b=el('button',cls,text);b.type='button';b.addEventListener('click',action);return b;
}
function row(title,subtitle,action,icon){
    const b=button('',action,'row'), info=el('span','info'); info.append(el('span','title',title));
    if(subtitle)info.append(el('small','',subtitle));
    b.append(info);
    if(icon){const img=el('img');img.src='/static/icons/'+icon+'.svg';img.alt='';b.append(img);}
    return b;
}
async function api(path,data){
    const options=data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Setup-Token':token},body:JSON.stringify(data)};
    const response=await fetch('/api/'+path,options);
    let result={};try{result=await response.json()}catch(e){}
    if(!response.ok)throw Error(result.error||'Setup could not complete this operation.');
    return result;
}
function controls({previous=null,forward=null,text='Continue',disabled=false,label='System setup'}={}){
    back.hidden=!previous; back.onclick=previous; next.hidden=!forward;next.onclick=forward;next.textContent=text;next.disabled=disabled;
    hint.textContent='Use arrow keys, Enter or mouse';stepLabel.textContent=label;
}
function focusFirst(){requestAnimationFrame(()=>{const first=stage.querySelector('button:not(:disabled), input:not(:disabled), select:not(:disabled)');if(first)first.focus();else if(!next.hidden&&!next.disabled)next.focus();});}
function go(name){generation++; page=name;clearTimeout(poll);busy=false;render();}
function statusLine(content){const e=el('p','status');e.setAttribute('role','status');content.append(e);return e}
async function run(status,fn){
    if(busy)return;busy=true;const epoch=generation;
    try{await fn();}catch(e){if(epoch===generation){status.className='error';status.textContent=e.message;}}
    finally{if(epoch===generation)busy=false;}
}
function welcome(){
    stage.replaceChildren();
    const layout=el('div','intro');layout.append(el('h1','hero','Welcome to HLMO TV'),el('p','','Set up your TV device in a few simple steps. You will need an internet connection and a drive for installation.'));stage.append(layout);
    controls({forward:()=>go('network'),text:'Get started'});focusFirst();
}
async function networkPage(){
    const epoch=generation;
    const {content}=section('Connect to the internet','Connect an Ethernet cable or select a Wi-Fi network. Setup will download the system in the background.');
    const line=statusLine(content);
    const list=el('div','list'), actions=el('div','buttons'), refresh=button('Scan Wi-Fi',()=>refreshNetworks(true)), form=el('div');
    actions.append(refresh);content.append(actions,list,form);
    controls({previous:()=>go('welcome'),forward:()=>run(line,async()=>{
        line.className='status';line.textContent='Checking the Debian archive…';await api('check-network',{});if(epoch===generation)go('country');
    }),label:'Network'});
    function drawNetwork(data){
        list.replaceChildren();form.replaceChildren();
        const connected=data.devices.filter(d=>['ethernet','wifi'].includes(d.type)&&d.state==='connected');
        line.className='status';line.textContent=connected.length?'Connected · '+connected.map(d=>d.connection||d.device).join(', '):'Choose a network or connect Ethernet.';
        for(const ap of data.networks){
            const signal=Number(ap.signal)||0;
            const icon=signal>75?'wifi-3':signal>45?'wifi-2':'wifi-1';
            list.append(row(ap.ssid,(ap.active==='*'?'Connected · ':'')+(ap.security.trim().replace(/^-+$/,'')||'Open'),()=>chooseNetwork(ap),icon));
        }
        if(!data.networks.length)list.append(el('p','muted','No Wi-Fi networks found. Ethernet can be used if connected.'));
    }
    function chooseNetwork(ap){
        form.replaceChildren();
        const title=el('h2','',ap.ssid);form.append(title);
        const security=ap.security.trim();
        const password=el('input');password.type='password';password.autocomplete='off';password.placeholder='Wi-Fi password';
        if(security&&security!=='--'&&security!=='-'){
            const label=el('label','field','Password');label.append(password);form.append(label);
        }
        const connect=button('Connect',()=>run(line,async()=>{
            line.className='status';line.textContent='Connecting…';connect.disabled=true;
            const value=password.value;password.value='';
            try{const data=await api('connect',{bssid:ap.bssid,password:value});if(epoch===generation)drawNetwork(data);}
            finally{connect.disabled=false;}
        }),'primary');
        form.append(connect);
        password.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();connect.click();}});
        (password.isConnected?password:connect).focus();
        form.scrollIntoView({block:'nearest'});
    }
    async function refreshNetworks(scan){
        await run(line,async()=>{
            line.className='status';line.textContent=scan?'Scanning for Wi-Fi…':'Checking network…';
            const data=await api(scan?'scan':'network',scan?{}:undefined);
            if(epoch===generation)drawNetwork(data);
        });
    }
    await refreshNetworks(true);if(epoch===generation)focusFirst();
}
async function countryPage(){
    const epoch=generation;
    const {content}=section('Where are you?','Choose your country or region. We will automatically set the local time.');
    const search=el('input');search.type='search';search.placeholder='Search countries';search.setAttribute('aria-label','Search countries');
    const list=el('div','list'),status=statusLine(content);content.append(search,list);
    controls({previous:()=>go('network'),label:'Region'});
    function draw(){
        list.replaceChildren();const q=search.value.trim().toLocaleLowerCase();
        for(const item of countries.filter(c=>c.name.toLocaleLowerCase().includes(q))){
            list.append(row(item.name,item.zones.length===1?item.zones[0].replaceAll('_',' '):'',()=>{
                country=item;zone=item.zones.length===1?item.zones[0]:null;go(zone?'drive':'zone');
            }));
        }
        if(!list.children.length)list.append(el('p','muted','No matching countries.'));
    }
    search.addEventListener('input',draw);
    await run(status,async()=>{if(!countries.length)countries=await api('regions');if(epoch===generation){draw();search.focus();}});
}
function zonePage(){
    const {content}=section('Choose your time zone',country.name+' has more than one time zone.');
    const list=el('div','list');for(const item of country.zones)list.append(row(item.replaceAll('_',' '),'',()=>{zone=item;go('drive');}));content.append(list);
    controls({previous:()=>go('country'),label:'Region'});focusFirst();
}
const capacity=d=>d.size>=1e12?(d.size/1e12).toFixed(2)+' TB':(d.size/1e9).toFixed(1)+' GB';
async function drivePage(){
    const epoch=generation;
    drive=null;ticket=null;
    const {content}=section('Choose an installation drive','HLMO TV will use the entire selected drive. Drives in use and drives smaller than 16 GiB are excluded.');
    const status=statusLine(content),list=el('div','list');content.append(list);
    const warning=el('p','warning','The selected drive will be erased only after you confirm on the next screen.');content.append(warning);
    controls({previous:()=>go(country.zones.length>1?'zone':'country'),forward:()=>run(status,async()=>{
        if(!drive)return;
        const result=await api('review',{path:drive.path,sequence:drive.sequence,zone});
        if(epoch===generation){drive=result.drive;ticket=result.ticket;go('review');}
    }),disabled:true,label:'Storage',text:'Review drive'});
    await run(status,async()=>{
        const disks=await api('drives');if(epoch!==generation)return;
        for(const disk of disks){
            const b=row(disk.label,capacity(disk)+' · '+disk.path+(disk.serial?' · '+disk.serial:''),()=>{
                drive=disk;for(const child of list.children)child.classList.toggle('chosen',child===b);next.disabled=false;
            });list.append(b);
        }
        if(!disks.length){status.textContent='No eligible drives found.';content.append(button('Scan again',()=>go('drive')));}
        focusFirst();
    });
}
function reviewPage(){
    const {content}=section('Ready to install','Check the installation drive and region. The drive will be permanently erased.');
    const box=el('div','summary');
    box.append(el('h2','',drive.label),el('p','',capacity(drive)+' · '+drive.path),el('h2','','Region'),el('p','',country.name+' · '+zone.replaceAll('_',' ')));
    const check=el('input');check.type='checkbox';const label=el('label','check');label.append(check,el('span','','I understand that all data on this drive will be erased.'));
    content.append(box,el('p','warning','Make sure you have backed up any important files.'),label);
    const status=statusLine(content);
    controls({previous:()=>go('drive'),forward:()=>run(status,async()=>{
        next.disabled=true;back.disabled=true;try{await api('install',{ticket,erase:check.checked});go('progress');}finally{back.disabled=false;next.disabled=!check.checked;}
    }),disabled:true,label:'Review',text:'Erase and install'});
    check.addEventListener('change',()=>next.disabled=!check.checked);check.focus();
}
async function progressPage(){
    const epoch=generation, {intro,content}=section('Installing HLMO TV','Keep your device connected to power and the internet.');
    const phase=el('h2','phase','Checking requirements'), bar=el('progress');bar.max=6;
    const note=el('p','muted','');const detail=button('Show details',()=>{details=!details;log.hidden=!details;detail.textContent=details?'Hide details':'Show details';});
    const log=el('pre','log');log.hidden=!details;
    content.append(phase,bar,note,detail,log);
    controls({label:'Installation'});hint.textContent='Installation is running in the background';
    async function refresh(){
        try{
            const p=await api('progress');if(epoch!==generation)return;
            phase.textContent=p.phase;
            if(p.step>0){bar.max=p.total;bar.value=Math.max(0,p.step-1);}else bar.removeAttribute('value');
            note.textContent=p.step?'Step '+p.step+' of '+p.total+(p.activity?' · '+p.activity:''):'Checking installation requirements';
            log.textContent=p.log.join('\n');if(details)log.scrollTop=log.scrollHeight;
            if(p.state==='complete'){
                intro.firstChild.textContent='You’re all set';intro.lastChild.textContent='Installation is complete. Restart, then remove the installation media as the device starts up.';
                phase.textContent='Installation complete';bar.value=bar.max;note.textContent='Your Bluetooth remote can be set up on first boot.';
                controls({label:'Complete',forward:()=>api('reboot',{}).catch(e=>note.textContent=e.message),text:'Restart'});focusFirst();return;
            }
            if(p.state==='failed'){
                intro.firstChild.textContent='Installation failed';intro.lastChild.textContent=p.wrote?'The selected drive may have been modified. Restart the installer to try again.':'No disk writes were started. Restart the installer to try again.';
                phase.className='error';phase.textContent=p.error;note.textContent='See technical details below.';bar.hidden=true;details=true;log.hidden=false;detail.textContent='Hide details';controls({label:'Installation failed',forward:p.wrote?null:()=>api('reset',{}).then(()=>go('network')).catch(e=>note.textContent=e.message),text:'Try again'});return;
            }
        }catch(e){if(epoch===generation)note.textContent='Waiting for setup service…';}
        if(epoch===generation)poll=setTimeout(refresh,1000);
    }
    await refresh();
}
function render(){
    ({welcome,network:networkPage,country:countryPage,zone:zonePage,drive:drivePage,review:reviewPage,progress:progressPage}[page])();
}
document.addEventListener('keydown',e=>{
    if(e.key==='Escape'&&!back.hidden&&!back.disabled){e.preventDefault();back.click();return;}
    if(!['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.key))return;
    if(document.activeElement.matches('input:not([type=checkbox]),select')&&['ArrowLeft','ArrowRight'].includes(e.key))return;
    const items=[...document.querySelectorAll('button:not([disabled]),input:not([disabled]),select:not([disabled])')].filter(n=>n.getClientRects().length);
    if(!items.length)return;const idx=items.indexOf(document.activeElement);const delta=['ArrowUp','ArrowLeft'].includes(e.key)?-1:1;
    e.preventDefault();items[Math.max(0,Math.min(items.length-1,idx+delta))].focus();
});
api('progress').then(p=>go(p.state==='ready'?'welcome':'progress')).catch(()=>go('welcome'));
