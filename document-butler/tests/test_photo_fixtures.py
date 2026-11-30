"""Raster-only synthetic fixtures: integrity, decoding and reproducibility."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PHOTOS = ROOT / "fixtures" / "photos"


class PhotoFixtureTests(unittest.TestCase):
    def test_manifest(self):
        check_manifest_covers_three_decodable_ordered_photos()

    def test_expected_schema_and_absent_fields(self):
        self.assertTrue((PHOTOS / 'expected.json').is_file())
        expected = json.loads((PHOTOS / 'expected.json').read_text())
        self.assertEqual(set(expected), {'single_invoice', 'school_album'})
        fields = {'category', 'document_type', 'issuer', 'date', 'summary',
                  'amount', 'currency', 'deadline', 'reference'}
        for record in expected.values():
            self.assertEqual(set(record), fields | {'uncertain_fields'})
            self.assertTrue(all(isinstance(record[f], str) for f in fields))
            self.assertIn(record['category'], {'Invoice', 'Insurance', 'Tax', 'School', 'Home', 'Other'})
            self.assertIsInstance(record['uncertain_fields'], list)
            self.assertTrue(set(record['uncertain_fields']) <= fields)
        self.assertEqual(expected['single_invoice']['deadline'], '')
        self.assertEqual(expected['school_album']['category'], 'School')
        for field in ('amount', 'currency', 'deadline', 'reference'):
            self.assertEqual(expected['school_album'][field], '')

    def test_generator_reproduces_all_artifacts(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            subprocess.run([sys.executable, str(PHOTOS / 'generate.py'),
                            '--output-dir', directory], check=True)
            for name in ('single_invoice.jpg', 'school_page_1.jpg',
                         'school_page_2.png', 'manifest.json', 'expected.json'):
                target = Path(directory) / name
                self.assertTrue(target.is_file(), name)
                self.assertEqual(target.read_bytes(), (PHOTOS / name).read_bytes(), name)


def check_manifest_covers_three_decodable_ordered_photos():
    assert (PHOTOS / "manifest.json").is_file(), "photo manifest not generated"
    manifest = json.loads((PHOTOS / "manifest.json").read_text())
    assert manifest["groups"] == {
        "single_invoice": ["single_invoice.jpg"],
        "school_album": ["school_page_1.jpg", "school_page_2.png"],
    }
    files = manifest["files"]
    assert len(files) == 3
    assert {entry["file"] for entry in files} == {
        page for pages in manifest["groups"].values() for page in pages
    }
    for entry in files:
        path = PHOTOS / entry["file"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"]
        with Image.open(path) as image:
            image.load()
            assert image.format == ("PNG" if path.suffix == ".png" else "JPEG")
            assert image.size == (1320, 1800)
            assert image.mode == "RGB"
            assert not image.getexif()
