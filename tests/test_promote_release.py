# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
from datetime import date
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('promotion',ROOT/'tools/promote-release.py')
promotion=importlib.util.module_from_spec(spec)
spec.loader.exec_module(promotion)


class Promotion(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.version=self.root/promotion.VERSION
        self.version.parent.mkdir(parents=True)
        self.changelog=self.root/promotion.CHANGELOG
        self.notes='\n- Candidate changes.\n\n# v0.22.0 (2026-12-23)\n\n- Previous release.\n'
        self.write('0.23.0-rc.2')

    def write(self, version, heading=None):
        self.version.write_text(version+'\n')
        self.changelog.write_text('# v'+(heading or version)+' (2026-12-28)\n'+self.notes)

    def test_candidate_becomes_stable_preserving_notes(self):
        self.assertEqual(promotion.plan(self.root),('v0.23.0','candidate'))
        self.assertEqual(promotion.promote(self.root,date(2026,12,29)),'v0.23.0')
        self.assertEqual(self.version.read_text(),'0.23.0\n')
        self.assertEqual(self.changelog.read_text(),'# v0.23.0 (2026-12-29)\n'+self.notes)
        self.assertEqual(promotion.plan(self.root),('',''))

    def test_matching_stable_pr_transition(self):
        self.write('0.23.0')
        self.assertEqual(promotion.plan(self.root,'0.23.0-rc.2'),('v0.23.0','stable'))
        self.assertEqual(promotion.plan(self.root,'0.22.0-rc.2'),('',''))
        self.assertEqual(promotion.plan(self.root,'0.23.0'),('',''))
        self.assertEqual(promotion.plan(self.root,allow_stable=True),('v0.23.0','stable'))

    def test_already_stable_never_rewritten(self):
        self.write('0.23.0')
        before=self.changelog.read_bytes()
        with self.assertRaisesRegex(ValueError,'Only a release candidate'):
            promotion.promote(self.root)
        self.assertEqual(self.changelog.read_bytes(),before)

    def test_mismatch_refused_without_edits(self):
        self.write('0.23.0-rc.1','0.22.0-rc.1')
        before=self.changelog.read_bytes()
        with self.assertRaisesRegex(ValueError,'must match'):
            promotion.promote(self.root)
        self.assertEqual(self.changelog.read_bytes(),before)
        self.assertEqual(self.version.read_text(),'0.23.0-rc.1\n')

    def test_malformed_version_rejected(self):
        for version in ('0.23.0-rc.0','0.23.0-rc.foo','v0.23.0','0.23','0.023.0-rc.1'):
            self.write(version)
            with self.assertRaisesRegex(ValueError,'Unsupported release'):
                promotion.plan(self.root)
