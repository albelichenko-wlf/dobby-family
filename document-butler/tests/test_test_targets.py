"""Dedicated cloud test resources never adopt normal archive identities."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from test_butler import MemoryDrive, MemorySheets
from settings import Settings
import butler

class TestTargets(unittest.TestCase):
    def test_test_targets_have_isolated_names_keys_and_no_repeat_writes(self):
        fixture = Path(__file__).resolve().parents[1] / 'fixtures/synthetic-invoice.pdf'
        drive, sheets = MemoryDrive(), MemorySheets()
        # Existing normal resources must not be adopted.
        drive.create('root', 'Dobby Family Archive', 'application/vnd.google-apps.folder')
        drive.create('registry', 'Dobby Document Registry', 'application/vnd.google-apps.spreadsheet')
        with tempfile.TemporaryDirectory(dir=fixture.parent.parent) as tmp, patch('butler.load_settings', return_value=Settings('butler@example.invalid')):
            first = butler.archive(fixture, {}, drive, sheets, Path(tmp), synthetic=True, test_mode=True)
            before = len(drive.items)
            second = butler.archive(fixture, {}, drive, sheets, Path(tmp), synthetic=True, test_mode=True)
            self.assertEqual(first, second)
            self.assertEqual(len(drive.items), before)
            self.assertEqual(len(sheets.rows), 1)
            self.assertEqual(drive.find('test:root')[0]['name'], 'Dobby Document Butler TEST Archive')
            self.assertEqual(drive.find('test:registry')[0]['name'], 'Dobby Document Butler TEST Registry')
            self.assertTrue(all(x['key'].startswith('test:') for x in drive.items[2:]))
            self.assertNotEqual(first['registry_id'], drive.find('registry')[0]['id'])
