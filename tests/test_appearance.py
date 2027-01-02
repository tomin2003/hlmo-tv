# SPDX-License-Identifier: GPL-3.0-or-later
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'))
import config_store
import appearance
from appearance import preferences, launcher_html, THEMES


class AppearanceTests(unittest.TestCase):
    def test_initial_theme_precedes_styles(self):
        static = Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv/static'
        template = (static/'index.html').read_text()
        for theme in THEMES:
            html = launcher_html(template, {'theme':theme})
            self.assertIn(f'data-theme="{theme}"', html.split('<head>')[0])
            self.assertIn('/static/palette.css', html)
        self.assertIn('data-theme="mistral"', launcher_html(template, {'theme':'showa'}))
        self.assertEqual(launcher_html(template, {'theme':'"><script>'}), template)

    def test_defaults_and_persistence(self):
        self.assertEqual(preferences({"theme":"showa"})["theme"], "mistral")
        self.assertEqual(preferences({'theme':'../other','hints':None}),
                         dict(hint_source='keyboard',sounds='normal',theme='classic', hints='auto', mapped={}))
        with tempfile.TemporaryDirectory() as state, patch.object(config_store,'STATE',Path(state)):
            config_store.save(theme='aero', jellyfin='example')
            config_store.save(hints='off',sounds='quiet')
            saved=config_store.read()
            self.assertEqual(saved['jellyfin'],'example')
            self.assertEqual(preferences(saved),dict(hint_source='keyboard',sounds='quiet',theme='aero', hints='off', mapped={}))

    def test_input_theme_feedback_is_validated_and_public(self):
        with tempfile.TemporaryDirectory() as state:
            path = Path(state)/'input-theme'
            with patch.object(appearance, 'INPUT_THEME', path):
                appearance.publish_input_theme({'theme':'sakura', 'jellyfin':'private'})
                self.assertEqual(path.read_text(), 'sakura')
                self.assertEqual(path.with_name('input-sounds').read_text(), 'normal')
                appearance.publish_input_theme({'theme':'sakura','sounds':'quiet'})
                self.assertEqual(path.with_name('input-sounds').read_text(), 'quiet')
                appearance.publish_input_theme({'theme':'sakura','sounds':'off'})
                self.assertEqual(path.with_name('input-sounds').read_text(), 'off')
                self.assertEqual(path.stat().st_mode & 0o777, 0o644)
                appearance.publish_input_theme({'theme':'showa'})
                self.assertEqual(path.read_text(), 'mistral')
                appearance.publish_input_theme({'theme':'malicious'})
                self.assertEqual(path.read_text(), 'classic')

    def test_translate_only_saved_actions(self):
        remote=SimpleNamespace(KEYS={'up':103,'ok':28,'home':172},
                               ecodes=SimpleNamespace(KEY={352:'KEY_OK',103:'KEY_UP'}))
        mapping={'device':'private','keys':{'352':28,'103':103,'777':172,'bad':103,'2':999}}
        with patch.dict(sys.modules,remote=remote):
            self.assertEqual(preferences({'remote':mapping}),
                             dict(hint_source='keyboard',sounds='normal',theme='classic',hints='auto',mapped={'up':'KEY_UP','ok':'KEY_OK','home':''}))
            mapping.clear()
            self.assertEqual(preferences({'remote':mapping})['mapped'],{})
