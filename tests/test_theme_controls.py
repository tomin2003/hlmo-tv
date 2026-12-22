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
        <div id="details"><div class="row">Ethernet</div>
        <button class="row">Wi-Fi</button><button class="row" disabled>Update</button></div>
        <div id="prompt"><div class="ipv4-weights"><button aria-pressed="true">128</button>
        <button aria-pressed="false">32</button></div></div>
        <script>
        const powerPalette=""" + json.dumps(palette) + """;
        const attach = Element.prototype.attachShadow;
        let shadow, raw, poll;
        Element.prototype.attachShadow=function(options){return shadow=attach.call(this,options)};
        window.__hlmoReadPower=()=>raw;
        window.__hlmoPowerPainted=()=>{};
        window.setInterval=fn=>{poll=fn};
        """ + overlay + """
        const [status,idle,disabled,on,off]=document.querySelectorAll('.row,button[aria-pressed]');
        const style=node=>getComputedStyle(node);
        const fill=node=>style(node).backgroundColor+style(node).backgroundImage;
        for(const theme of ['classic','aqua','cinema','midnight','mistral','sakura','aero']){
            document.documentElement.dataset.theme=theme;
            raw=JSON.stringify({theme,choices:['suspend','cancel'],index:0,confirm:null,revision:1});
            poll();
            const [selected,other]=shadow.querySelectorAll('.option');
            if(fill(status)!==fill(idle)||fill(disabled)!==fill(idle)||
                style(status).borderRadius!==style(idle).borderRadius||
                fill(on)===fill(off)||fill(selected)!==fill(on)||fill(other)!==fill(off)||
                style(selected).color!==style(on).color)throw Error(theme);
            off.focus();
            if(fill(off)===fill(on)||style(off).outlineStyle==='none')throw Error('focus '+theme);
            off.blur();
            raw='';poll();
        }
        document.body.textContent='PASS';
        </script>"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'controls.html'
            path.write_text(page)
            result = subprocess.run([CHROME, '--headless', '--disable-gpu',
                                     '--user-data-dir='+tmp+'/profile', '--dump-dom', path.as_uri()],
                                    capture_output=True, text=True, timeout=30, check=True)
            self.assertIn('<body>PASS</body>', result.stdout[-300:], result.stderr[-500:])
