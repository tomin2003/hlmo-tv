// SPDX-License-Identifier: GPL-3.0-or-later
function systemMenu(d){
    heading('About');
    row(details,'HLMO TV','Software version','v'+d.version);
    row(details,'Linux kernel','',d.kernel);
    row(details,'Uptime','',d.uptime.replace(/^up /,''));
    row(details,'Persistence','Boot configuration',d.persistence);
    row(details,'Network interfaces','MAC addresses','›',()=>{
        openPrompt('interfaces','Network interfaces');
        const list=el('div',undefined,prompt,'dialog-list');
        for(const n of d.interfaces)row(list,n.name,n.mac,'').tabIndex=0;
        focus(button(dialogActions(),'Close',()=>closePrompt()));
    },'interfaces');
    sshMenu(d.ssh);
    heading('Diagnostics');
    if(d.media){
        row(details,'Graphics devices',d.media.devices.join(' · ') || 'No DRM render node detected','');
        const profiles=Object.entries(d.media.profiles);
        row(details,'Hardware video decoding',
            profiles.length ? profiles.map(([profile,decoder])=>profile+' ('+decoder+')').join(', ') : 'Browser software fallback',
            d.media.complete ? '' : 'Probe incomplete');
        const hfr=Object.entries(d.media.hfr||{});
        row(details,'Hardware high-frame-rate test',
            hfr.length ? hfr.map(([profile,cap])=>profile+' · '+cap.width+'×'+cap.height+' @ '+cap.framerate+' fps').join(', ') : 'No verified HFR profile','');
    }
    row(details,'Recent warnings',d.logs.length?d.logs.length+' recent entries':'No recent service warnings','›',()=>{
        openPrompt('logs','Recent service warnings');
        const list=el('div',undefined,prompt,'dialog-list');
        if(!d.logs.length)empty('No warnings from HLMO TV, NetworkManager or Bluetooth this boot.',list);
        for(const log of d.logs){const r=el('div',log,list,'log-row');r.tabIndex=0;}
        const actions=dialogActions();const done=button(actions,'Close',()=>closePrompt());
        focus(controls(list)[0]||done);
    },'logs');
    row(details,'Refresh system information','','↻',()=>load('system',true),'refresh-system');
}
