# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a self-contained, offline Theme Studio from the checked-out launcher."""
import argparse
import os
import subprocess
from pathlib import Path
import re,base64,html
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("output",type=Path,help="Destination HTML file")
parser.add_argument("--check",action="store_true",help="Validate generated JavaScript with Node.js")
args=parser.parse_args()
output=args.output.resolve()
os.chdir(Path(__file__).resolve().parents[2]/"config/includes.chroot/opt/hlmo-tv/static")
read=lambda p:Path(p).read_text()
page=read('index.html').split('<script')[0]
page=re.sub(' *<link .*?>','',page)
css=read('palette.css')+read('themes.css')
inline=re.sub(r'url\("([^"]+\.svg)"\)',lambda m:'url("data:image/svg+xml;base64,'+base64.b64encode(Path(m[1]).read_bytes()).decode()+'")',css)
inline=inline.replace("landscape.webp","data:image/webp;base64,"+base64.b64encode(Path("landscape.webp").read_bytes()).decode())
page=page.replace("</head>","<style>"+read("style.css")+inline+"body{font-size:1.65vw}</style></head>")
page=page.replace('alt="Wi-Fi" hidden','alt="Wi-Fi"').replace('alt="Bluetooth" hidden','alt="Bluetooth"').replace('bluetooth.svg','bluetooth-connected.svg').replace('>Volume<','>42%<').replace('id="clock">','id="clock">20:45')
page=re.sub('/static/(icons/[^"]+)',lambda m:'data:image/svg+xml;base64,'+base64.b64encode(Path(m[1]).read_bytes()).decode(),page)
js=read('framework.js').split('async function api')[0]+'const endpoint='+read('framework.js').split('const endpoint=')[1]
js+="""
const demo={theme:'aero',sounds:'normal',hints:'auto',hint_source:'mapped',mapped:{ok:'KEY_OK',home:'KEY_HOMEPAGE',back:'KEY_BACK'}};
const display={selected:'auto',mode:'auto',outputs:[{id:'HDMI-1',name:'HDMI-1',connected:true,modes:['1920x1080','1366x768']}],protection:'off',backlight:false};
const audio={selected:'hdmi',outputs:[{id:'hdmi',label:'HDMI audio'}],available:true,level:42,fixed:false,muted:false,control:'Preview'};
const power={minutes:0,timer:{minutes:0,remaining:0}};
const storage={mode:'Installed',device:'Preview disk',persistent:true,identity:'demo',total:64*1073741824,used:12*1073741824,available:52*1073741824,candidates:[]};
const network={devices:[{type:'ethernet',device:'eth0',state:'connected'},{type:'wifi',device:'wlan0'}],wifi:true,networks:[{ssid:'Example network',security:'WPA2',signal:'85',active:'*'}],saved:[]};
const ssh={enabled:false,addresses:[],username:'hlmotv',port:22};
const remote={devices:[{id:'demo',name:'Example remote'}],mapping:{device:'demo'},mapped:{up:'KEY_UP',ok:'KEY_OK'},actions:['up','down','left','right','ok','back','home'],hold:1500};
const updates={automatic:true,enabled:true,available:0,time:'04:00',running:false};
const pages={
    preferences:{appearance:demo,time:{zone:'Europe/Budapest',ntp:true,format:'24',zones:['Europe/Budapest','Asia/Tokyo','UTC']},apps:{jellyfin:'http://media.example:8096'}},
    'display-page':{display,audio,appearance:demo},
    'network-page':{network,advanced:{ssh,interfaces:[{name:'eth0',mac:'02:00:00:00:00:01'}]}},
    accessories:{remote,bluetooth:{available:true,powered:true,devices:[{name:'Example remote',mac:'02:00:00:00:00:02',connected:true,paired:true}]}},
    'system-page':{system:{version:'Preview',kernel:'Linux',uptime:'up 1 hour',storage,logs:[],media:null},power},
    updates,audio,display,appearance:demo
};
async function api(path,data){
    if(data&&path.startsWith(endpoint('appearance')+'/')){
        demo[path.split('/').pop()]=data.value;parent.syncDemo(demo);return demo;
    }
    if(data)throw Error('Preview only. This control does not change your device.');
    const key=path.split('/').pop();
    if(Object.hasOwn(pages,key))return pages[key];
    return {};
}
function indicators(){}
function powerMenu(){message('Preview only · Power menu')}
"""
js+='\n'.join(read(f+'.js') for f in ('storage','schedule-picker','updates','keyboard-layout','dialogs','launcher','appearance','applications','display','remote','network','bluetooth','time','system','audio','settings'))
nav=read('navigation.js')
js+=nav[:nav.index("$$('[data-app]')")]+nav[nav.index("$('#settings-button').onclick"):nav.index('let indicatorPolling')].replace("load('network')","load('preferences')").replace('category="network"','category="preferences"')
js+="""
$$('[data-app]').forEach(b=>b.onclick=()=>message(b.dataset.app+' · Preview only'));
window.preview=(theme,hints,screen,sounds="normal")=>{
    closePrompt(true);
    Object.assign(demo,{theme,hints,sounds});
    applyAppearance(demo);
    if(screen==='settings')openSettings('preferences');
    else{home();focus($('[data-app="Jellyfin"]'))}
};
window.preview('aero','auto','home');
"""
legacy={name: "data:audio/wav;base64,"+base64.b64encode(Path("sounds",name+".wav").read_bytes()).decode()
        for name in ("move","select","back") if Path("sounds",name+".wav").is_file()}
import json
js+="\nconst demoLegacy="+json.dumps(legacy)+";\n"
js+=read("sounds.js").replace("new Audio('/static/sounds/'+name+'.wav')","new Audio(demoLegacy[name]||'')")+"\nwindow.audition=playUISound;"
if args.check:
    subprocess.run(["node","--check"],input=js,text=True,check=True)
page+='<script>'+js+'</script></body></html>'
outer="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>HLMO TV • Theme studio</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;width:min(96vw,1180px);background:#101116;color:#f8f8ff;font:15px system-ui;padding:20px 0}
nav,label{display:flex;align-items:center;gap:10px;flex-wrap:wrap}nav{justify-content:space-between;margin-bottom:16px}
#listen{justify-content:flex-start;gap:12px;margin:12px 0}
#listen button{cursor:pointer;background:#243955;color:#f2faff;font:inherit;border:1px solid #5786ac;border-radius:8px;padding:8px 18px}
#listen button:hover,#listen button:focus{background:#35628f}
strong{letter-spacing:.08em}select{font:inherit;border:1px solid #525560;border-radius:7px;background:#23252e;color:white;padding:7px}
iframe{width:100%;aspect-ratio:16/9;border:1px solid #51535b;border-radius:12px;display:block}
p,summary{color:#c3c6d3}summary{cursor:pointer;color:#86deff}pre{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.55}
</style><nav><strong>HLMO TV　/　Theme studio</strong>
<label>Theme <select id="theme"><option value="classic">HLMO Classic</option><option value="aqua">Aqua</option><option value="cinema">Cinema</option><option value="sakura">Sakura</option><option value="midnight">Midnight</option><option value="mistral">Mistral</option><option selected value="aero">Frutiger Aero</option></select></label>
<label>Screen <select id="screen"><option value="home">Home</option><option value="settings">Appearance</option></select></label>
<label>Hints <select id="hints"><option value="auto">Automatic</option><option value="remote">Remote</option><option value="keyboard">Keyboard</option><option value="off">Off</option></select></label></nav>
<nav id="listen"><label>Menu sounds <select id="sounds"><option value="normal">Normal</option><option value="quiet">Quiet</option><option value="off">Off</option></select></label>
<button data-cue="move">▶ Move</button><button data-cue="select">▶ Select</button><button data-cue="back">▶ Back</button></nav>
<script>
document.querySelectorAll('[data-cue]').forEach(b=>b.onclick=()=>get('tv').contentWindow.audition(b.dataset.cue));
const get=id=>document.getElementById(id);
function syncDemo(d){get('theme').value=d.theme;get('hints').value=d.hints;get('sounds').value=d.sounds}
document.querySelectorAll('select').forEach(s=>s.onchange=()=>get('tv').contentWindow.preview(get('theme').value,get('hints').value,get('screen').value,get('sounds').value));
</script>"""
if args.check:
    subprocess.run(["node","--check"],input=outer.split("<script>")[1].split("</script>")[0],text=True,check=True)
outer+='<iframe title="Launcher preview" id="tv" srcdoc="'+html.escape(page)+'"></iframe>'
outer+='<p>Click the TV preview and use the arrow keys, Enter and Esc. Try Settings → Preferences or use the controls above. Automatic uses a sample remote. App launches and system controls are simulated. Changes last until reload.</p><details><summary>View themes.css</summary><pre>'+html.escape(css)+'</pre></details></html>'
assert '/static/' not in outer
output.parent.mkdir(parents=True,exist_ok=True)
output.write_text(outer,encoding="utf-8")
print(output)
