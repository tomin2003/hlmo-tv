# SPDX-License-Identifier: GPL-3.0-or-later
"""Check actual computed styles in the GitHub runner's Chrome."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

STATIC = Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv/static'
CHROME = shutil.which('google-chrome')


@unittest.skipUnless(CHROME, 'requires Google Chrome')
class ThemeControls(unittest.TestCase):
    def test_picker_status_and_overlay(self):
        palette = (STATIC/'palette.css').read_text()
        css = palette + (STATIC/'style.css').read_text() + (STATIC/'themes.css').read_text()
        overlay = (STATIC/'power-overlay.js').read_text()
        page = """<!doctype html><style>""" + css + """</style>
        <nav id="categories"><button aria-current="true"><svg class="category-icon" viewBox="0 0 24 24" stroke="currentColor"><path d="M2 12h20"/></svg>Network</button></nav><div id="details"><div class="row">Ethernet</div>
        <button class="row">Wi-Fi</button><button class="row" disabled>Update</button></div>
        <div id="prompt"><div class="ipv4-weights"><button aria-pressed="true">128</button>
        <button aria-pressed="false">32</button></div></div>
        <footer id="hints"><span><kbd>OK</kbd>Select</span></footer>
        <script>
        window.addEventListener('error', event=>{
            document.body.textContent='FAIL '+event.message;
        });
        const powerPalette=""" + json.dumps(palette) + """;
        const attach = Element.prototype.attachShadow;
        let shadow, raw, poll;
        Element.prototype.attachShadow=function(options){return shadow=attach.call(this,options)};
        window.__hlmoReadPower=()=>raw;
        window.__hlmoPowerPainted=()=>{};
        window.setInterval=fn=>{poll=fn};
        """ + overlay + """
        function verify(){
        const [status,idle,disabled,on,off]=document.querySelectorAll('.row,button[aria-pressed]');
        const style=node=>getComputedStyle(node);
        const fill=node=>style(node).backgroundColor+style(node).backgroundImage;
        for(const theme of ['classic','aqua','cinema','midnight','mistral','sakura','aero']){
            document.documentElement.dataset.theme=theme;
            raw=JSON.stringify({theme,choices:['standby','cancel'],index:0,confirm:null,revision:1});
            poll();
            const [selected,other]=shadow.querySelectorAll('.option');
            function check(label, actual, expected){
                if(actual!==expected)throw Error(theme+' '+label+' got '+actual+' expected '+expected);
            }
            check('status fill',fill(status),fill(idle));
            check('disabled fill',fill(disabled),fill(idle));
            check('status radius',style(status).borderRadius,style(idle).borderRadius);
            check('disabled radius',style(disabled).borderRadius,style(idle).borderRadius);
            check('picker contrast',fill(on)!==fill(off),true);
            check('power selection',fill(selected),fill(on));
            check('power idle',fill(other),fill(off));
            check('power text',style(selected).color,style(on).color);
            if(theme==='aero'){
                const hints=document.querySelector('#hints');
                check('hint reflection',style(hints).backgroundImage,style(idle).backgroundImage);
                for(const node of [idle,on]){
                    const image=style(node).backgroundImage;
                    check('horizontal reflection',image.startsWith('linear-gradient(rgb'),true);
                    check('midpoint highlight',image.includes('46%')||image.includes('48%'),true);
                }
            }
            // Close the top-layer power popup before focusing the picker.
            raw='';poll();
            off.focus();
            check('picker focus',document.activeElement===off,true);
            check('focused picker contrast',fill(off)!==fill(on),true);
            check('focus outline',style(off).outlineStyle!=='none',true);
            off.blur();
            const category=document.querySelector('#categories button'), glyph=category.querySelector('svg');
            check('selected icon color',style(glyph).color,style(category).color);
            category.focus();
            check('focused icon color',style(glyph).color,style(category).color);
            category.blur();
        }
        document.body.textContent='PASS';
        }
        window.addEventListener('load',verify);
        </script>"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'controls.html'
            path.write_text(page)
            result = subprocess.run([CHROME, '--headless', '--disable-gpu',
                                     '--user-data-dir='+tmp+'/profile', '--dump-dom', path.as_uri()],
                                    capture_output=True, text=True, timeout=30, check=True)
            body = result.stdout.partition('<body>')[2].partition('</body>')[0]
            self.assertEqual('PASS', body[:800], result.stderr[-500:] if not body else None)
