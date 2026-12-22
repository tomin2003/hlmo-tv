# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise remote scrolling with the real launcher layout and Display menu."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

STATIC = Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv/static'
CHROME = shutil.which('google-chrome')


@unittest.skipUnless(CHROME, 'requires Google Chrome')
class DisplayScroll(unittest.TestCase):
    def test_read_only_tail(self):
        page = (STATIC/'index.html').read_text()
        page = re.sub(r'<link rel="stylesheet" href="/static/([^"]+)">',
                      lambda m: '<style>'+ (STATIC/m[1]).read_text()+'</style>', page)
        page = re.sub(r'<script src="[^"]+"></script>', '', page)
        scripts = ('\n'.join((STATIC/name).read_text() for name in ('framework.js', 'display.js'))
                   + '\n' + (STATIC/'navigation.js').read_text().split("$$('[data-app]')")[0])
        check = """
        try {
            category='display';
            $('#home').hidden=true;
            $('#settings').hidden=false;
            displayMenu({selected:'auto',mode:'auto',protection:'standard',
                blank:true,backlight:true,minutes:0,timer:{minutes:0,remaining:0},
                outputs:Array.from({length:6},(_,i)=>({id:'HDMI-'+i,name:'HDMI-'+i,
                    connected:i===0,modes:['1920x1080']}))});
            const rows=controls(details), last=rows.at(-1), first=rows[0];
            const assert=(condition,label)=>{if(!condition)throw Error(label)};
            for(const theme of ['classic','aero','aqua','sakura','mistral','midnight','cinema']){
                document.documentElement.dataset.theme=theme;
                details.scrollTop=0;focus(first);
                assert(details.scrollHeight>details.clientHeight,theme+' overflow');
                for(let i=1;i<rows.length;i++){
                    navigate('ArrowDown');
                    assert(document.activeElement===rows[i],theme+' row '+i);
                }
                const before=details.scrollTop;
                assert(before>0,theme+' focus scrolling');
                for(let i=0;i<10;i++)navigate('ArrowDown');
                assert(details.scrollTop>before,theme+' tail scrolling');
                assert(details.scrollHeight-details.clientHeight-details.scrollTop<=1,theme+' bottom');
                assert(document.activeElement===last,theme+' read-only rows not actionable');
                if(last.getBoundingClientRect().bottom<=details.getBoundingClientRect().top){
                    navigate('ArrowUp');
                    assert(document.activeElement===last,theme+' return to last setting');
                }
                for(let i=rows.length-2;i>=0;i--){
                    navigate('ArrowUp');
                    assert(document.activeElement===rows[i],theme+' reverse row '+i);
                }
                assert(details.scrollTop===0,theme+' top');
                navigate('ArrowLeft');
                assert(document.activeElement.dataset.category==='display',theme+' return to category');
            }
            document.body.textContent='PASS';
        } catch(e) { document.body.textContent='FAIL '+e.message; }
        """
        page = page.replace('</body>', '<script>'+scripts+'\n'+check+'</script></body>')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'display.html'
            path.write_text(page)
            result = subprocess.run([CHROME, '--headless', '--disable-gpu',
                                     '--window-size=1280,720', '--user-data-dir='+tmp+'/profile',
                                     '--dump-dom', path.as_uri()],
                                    capture_output=True, text=True, timeout=30, check=True)
            self.assertEqual('PASS', result.stdout.partition('<body>')[2].partition('</body>')[0].strip())
