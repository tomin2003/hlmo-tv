// SPDX-License-Identifier: GPL-3.0-or-later
function applicationsMenu(d){
    heading('Media applications');
    row(details,'Jellyfin server',d.jellyfin,'›',()=>ask('Jellyfin server address',false,url=>action('apps','save',{url}),null,d.jellyfin),'jellyfin-url');
    row(details,'Test Jellyfin connection','Verify that the server responds','›',async()=>{
        message('Testing server…',true);
        try{const r=await api(endpoint('apps','test'),{});message(r.result)}
        catch(e){showFailure(e.message)}
    },'jellyfin-test');
    empty('Enter an IP address, hostname or full HTTP/HTTPS URL. A bare address uses Jellyfin’s default port 8096.');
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
