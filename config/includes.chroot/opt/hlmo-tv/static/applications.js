// SPDX-License-Identifier: GPL-3.0-or-later
function applicationsMenu(d){
    heading('Media applications');
    row(details,'Jellyfin server',d.jellyfin,'›',()=>jellyfinAddressDialog(d.jellyfin,url=>action('apps','save',{url})),'jellyfin-url');
    row(details,'Test Jellyfin connection','Verify that the server responds','›',async()=>{
        message('Testing server…',true);
        try{const r=await api(endpoint('apps','test'),{});message(r.result)}
        catch(e){showFailure(e.message)}
    },'jellyfin-test');
    empty('Enter an IP address, hostname or full HTTP/HTTPS URL. Bare IPv4 addresses use Jellyfin’s default port 8096.');
}
function jellyfinAddressDialog(initial,save){
    let parsed;
    try{parsed=new URL(initial)}catch(e){}
    const host=parsed?.hostname||'';
    const isIPv4=/^\d+\.\d+\.\d+\.\d+$/.test(host);
    choose('Jellyfin server address',[
        {id:'ipv4',label:'IPv4 address',subtitle:'Enter using the remote'},
        {id:'domain',label:'Hostname or URL',subtitle:'Use the on-screen keyboard'}
    ],isIPv4?'ipv4':'domain',mode=>{
        if(mode==='ipv4')ipv4AddressPicker(isIPv4?parsed:null,save);
        else ask('Jellyfin server address',false,save,null,initial||'');
    });
}
function ipv4AddressPicker(existing,save){
    const values=existing?existing.hostname.split('.').map(Number):[192,168,1,0];
    let selected=0,port=existing?(existing.port|| (existing.protocol==='https:'?'443':'80')):'8096';
    let scheme=existing?.protocol==='https:'?'https':'http';
    const path=existing?.pathname||'';
    openPrompt('ipv4','IPv4 server address');
    const octets=el('div',undefined,prompt,'ipv4-octets');
    const fields=values.map((v,i)=>{
        const b=button(octets,'',()=>{selected=i;paint()});
        b.dataset.octet=i;
        b.onfocus=()=>{selected=i;paint()};
        return b;
    });
    const weights=el('div',undefined,prompt,'ipv4-weights');
    const bits=[128,64,32,16,8,4,2,1];
    const toggles=bits.map(bit=>button(weights,String(bit),()=>{values[selected]^=bit;paint()}));
    const options=el('div',undefined,prompt,'dialog-actions');
    const protocol=button(options,'',()=>{scheme=scheme==='http'?'https':'http';paint()});
    const portButton=button(options,'',()=>editPort());
    const preview=el('p','',prompt,'sub');
    preview.setAttribute('aria-live','polite');
    const actions=dialogActions();
    button(actions,'Cancel',()=>closePrompt());
    button(actions,'Save',()=>{closePrompt();save(address())});
    function address(){return scheme+'://'+values.join('.')+(port?':'+port:'')+path}
    function paint(){
        fields.forEach((b,i)=>{b.textContent=String(values[i]);b.setAttribute('aria-label','Octet '+(i+1)+': '+values[i]);b.setAttribute('aria-pressed',String(i===selected))});
        toggles.forEach((b,i)=>{const on=Boolean(values[selected]&bits[i]);b.setAttribute('aria-pressed',String(on));b.setAttribute('aria-label','Toggle '+bits[i]+', '+(on?'on':'off'))});
        protocol.textContent='Protocol · '+scheme.toUpperCase();
        portButton.textContent='Port · '+(port||'Default');
        preview.textContent=address();
    }
    function editPort(){
        // A numeric keypad avoids the full text keyboard for port entry.
        const panel=el('div',undefined,prompt,'ipv4-port');
        const previous=port;
        let draft=port;
        const display=el('p',draft||'Default',panel);
        const keypad=el('div',undefined,panel,'ipv4-weights');
        const refresh=()=>{display.textContent=draft||'Default'};
        for(const n of '1234567890')button(keypad,n,()=>{if(draft.length<5){draft+=n;refresh()}});
        button(keypad,'Clear',()=>{draft='';refresh()});
        button(keypad,'Delete',()=>{draft=draft.slice(0,-1);refresh()});
        const footer=el('div',undefined,panel,'dialog-actions');
        const original=Array.from(prompt.children).filter(x=>x!==panel);
        original.forEach(x=>x.hidden=true);
        function finish(value){port=value;panel.remove();original.forEach(x=>x.hidden=false);paint();focus(portButton)}
        button(footer,'Cancel',()=>finish(previous));
        button(footer,'OK',()=>{if(draft&&(!/^\d+$/.test(draft)||Number(draft)<1||Number(draft)>65535)){display.textContent='Enter a port from 1 to 65535';return}finish(draft)});
        focus(keypad.firstElementChild);
    }
    paint();focus(fields[0]);
}
function sshMenu(d){
    const hosts=d.addresses.map(ip=>d.username+'@'+ip).join(' · ');
    const auth=d.password_login?'Password or public key':d.key_installed?'Public key':'Key required';
    row(details,'SSH access',d.enabled?(hosts||'Waiting for IP address')+' · port '+d.port+' · '+auth:'Configure remote login',d.enabled?'On':'Off',()=>{
        openPrompt('ssh','SSH settings',true);
        const toggle=button(prompt,d.enabled?'Turn SSH off':'Turn SSH on',()=>{closePrompt();action('system','ssh',{on:!d.enabled})});
        el('p','Account: '+d.username+' · '+auth,prompt,'sub');
        button(prompt,d.password_login?'Change password':'Enable password login',()=>{
            ask('New password for '+d.username,true,first=>{
                ask('Confirm new password',true,second=>{
                    if(first!==second){showFailure('The passwords did not match.');return}
                    action('system','password',{on:true,password:first})
                })
            })
        });
        if(d.password_login)button(prompt,'Use public keys only',()=>{closePrompt();action('system','password',{on:false})});
        button(prompt,'Close',()=>closePrompt());focus(toggle);
    },'ssh-toggle');
}
