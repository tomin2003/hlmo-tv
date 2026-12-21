# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure the standalone preview with Chrome on the GitHub runner."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

CHROME = shutil.which('google-chrome')
STUDIO = Path(__file__).resolve().parents[1] / 'docs/theme-studio/index.html'


@unittest.skipUnless(CHROME, 'requires Google Chrome')
class HintLayout(unittest.TestCase):
    def test_toggle(self):
        check = """
        <script>
        window.addEventListener('load', () => {
            const tv = document.querySelector('#tv').contentWindow;
            const rect = selector => tv.document.querySelector(selector).getBoundingClientRect();
            const footer = tv.document.querySelector('#hints');
            for (const {value:theme} of document.querySelector('#theme').options) {
                for (const [screen, selector] of [['home','#apps'], ['settings','#settings']]) {
                    const measure = mode => {
                        tv.preview(theme, mode, screen);
                        const {top, height} = rect(selector);
                        return [top, height, rect('#hints').height].join('/');
                    };
                    const before = measure('auto');
                    const after = measure('off');
                    if (before !== after || !rect(selector).height || !rect('#hints').height ||
                        tv.getComputedStyle(footer).visibility !== 'hidden' ||
                        measure('auto') !== before || tv.getComputedStyle(footer).visibility !== 'visible') {
                        document.body.textContent = [theme,screen,before,after].join(' ');
                        return;
                    }
                }
            }
            document.body.textContent = 'PASS';
        });
        </script>
        """
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / 'preview.html'
            page.write_text(STUDIO.read_text().replace('</html>', check + '</html>'))
            result = subprocess.run([CHROME, '--headless', '--disable-gpu',
                                     '--user-data-dir=' + tmp + '/profile', '--dump-dom', page.as_uri()],
                                    capture_output=True, text=True, timeout=30, check=True)
            self.assertIn('<body>PASS</body>', result.stdout[-300:])
