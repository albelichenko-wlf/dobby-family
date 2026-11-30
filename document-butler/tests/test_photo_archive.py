"""Offline photo archive contract; generated synthetic images only."""
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from test_butler import MemoryDrive, MemorySheets
from settings import Settings

FIELDS = ('category','document_type','issuer','date','summary','amount','currency','deadline','reference')

class PhotoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.pages = []
        for index, fmt in enumerate(('JPEG','PNG')):
            path = self.home / ('page' + str(index) + ('.jpg' if fmt == 'JPEG' else '.png'))
            Image.new('RGB', (20, 30), ('white','blue')[index]).save(path, format=fmt)
            self.pages.append(path)
        self.allowed = {hashlib.sha256(p.read_bytes()).hexdigest() for p in self.pages}
        self.metadata = dict.fromkeys(FIELDS, '')
        self.metadata.update(category='Invoice', document_type='Invoice', summary='Synthetic test',
                             uncertain_fields=['issuer','date','amount','currency','deadline','reference'])
        self.drive, self.sheets = MemoryDrive(), MemorySheets()
        original = self.drive.create
        def create(*args):
            result = original(*args)
            self.drive.items[-1]['webViewLink'] = 'https://example.invalid/resource/' + result
            return result
        self.drive.create = create

    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('photo_archive'), 'photo archive missing')
        return importlib.import_module('photo_archive')

    def archive(self, **kwargs):
        p = self.module()
        args = dict(pages=self.pages, metadata=self.metadata, submission_id='synthetic-submission-1',
                    explicit_instruction=True, drive=self.drive, sheets=self.sheets,
                    state_dir=self.home/'state', allowed_hashes=self.allowed, synthetic=True)
        args.update(kwargs)
        with patch.object(p, 'load_settings', return_value=Settings(account='butler@example.invalid')):
            return p._archive_photos(**args)

    def test_ordered_album_one_row_original_bytes_and_duplicate_zero_writes(self):
        result = self.archive()
        self.assertEqual(result['status'], 'verified')
        self.assertEqual(result['summary'], self.metadata['summary'])
        self.assertEqual(len(self.sheets.rows), 1)
        self.assertEqual(len(self.drive.items), 5)
        files = [i for i in self.drive.items if i['content'] is not None]
        self.assertEqual([i['content'] for i in files], [p.read_bytes() for p in self.pages])
        self.assertEqual([i['mimeType'] for i in files], ['image/jpeg','image/png'])
        self.assertEqual(json.loads(self.sheets.rows[0][-2]), result['image_links'])
        self.assertEqual(self.sheets.rows[0][-1], result['folder_link'])
        self.assertTrue(all(i['key'].startswith('photo-v03-test:') for i in self.drive.items))
        self.drive.create = MagicMock(side_effect=AssertionError('duplicate write'))
        self.sheets.append = MagicMock(side_effect=AssertionError('duplicate row'))
        self.assertEqual(result, self.archive())
        self.drive.create.assert_not_called()
        self.sheets.append.assert_not_called()

    def test_gates_and_metadata_validation_precede_writes(self):
        p = self.module()
        bad_metadata = [dict(self.metadata, invented='no'), dict(self.metadata, date='2026-02-30'),
                        dict(self.metadata, amount='NaN'), dict(self.metadata, uncertain_fields=['bogus']),
                        dict(self.metadata, uncertain_fields=['issuer','issuer']),
                        dict(self.metadata, currency='usd')]
        attempts = [dict(explicit_instruction=False), dict(explicit_instruction='yes'),
                    dict(synthetic=False), dict(allowed_hashes=set()), dict(pages=[]),
                    dict(submission_id=''), dict(pages=set(self.pages))]
        attempts += [dict(metadata=m) for m in bad_metadata]
        for args in attempts:
            with self.subTest(args=list(args)), self.assertRaises((p.Closed, ValueError)):
                self.archive(**args)
        self.assertEqual(self.drive.items, [])
        self.assertEqual(self.sheets.rows, [])
        bad = self.home / 'not.jpg'
        bad.write_bytes(b'not a JPEG')
        with self.assertRaises(p.Closed):
            self.archive(pages=[bad], allowed_hashes={hashlib.sha256(bad.read_bytes()).hexdigest()})
        self.assertEqual(self.drive.items, [])

    def test_single_jpeg_and_png(self):
        for index, page in enumerate(self.pages):
            result = self.archive(pages=[page], submission_id='single-' + str(index))
            self.assertEqual(len(result['file_ids']), 1)
            self.assertEqual(self.drive.download(result['file_ids'][0]), page.read_bytes())
        self.assertEqual(len(self.sheets.rows), 2)

    def test_public_entrypoint_restricts_injected_allowlist(self):
        p = self.module()
        self.assertTrue(hasattr(p, 'archive_photos'), 'safe public entrypoint missing')
        with self.assertRaises(p.Closed):
            p.archive_photos(self.pages, self.metadata, 'id', explicit_instruction=True,
                             drive=self.drive, sheets=self.sheets, state_dir=self.home/'state',
                             allowed_hashes=self.allowed)
        self.assertEqual(self.drive.items, [])
        root = Path(__file__).resolve().parents[1] / 'fixtures/photos'
        manifest = json.loads((root/'manifest.json').read_text())
        with patch.object(p, 'load_settings', return_value=Settings(account='butler@example.invalid')):
            result = p.archive_photos([root/manifest['files'][0]['file']], self.metadata, 'fixture',
                                     explicit_instruction=True, drive=self.drive, sheets=self.sheets,
                                     state_dir=self.home/'state')
        self.assertEqual(result['status'], 'verified')

    def test_photo_adapters_use_full_row_and_api_links(self):
        import google_clients as g
        self.assertTrue(hasattr(g, 'GooglePhotoSheets'), 'photo sheet adapter missing')
        service = MagicMock()
        adapter = g.GooglePhotoSheets(service)
        row = ['doc', 'Invoice'] + [''] * 11
        service.spreadsheets().get().execute.return_value = {'sheets': [{'properties': {'index': 0, 'title': 'Sheet1'}}]}
        service.spreadsheets().values().get().execute.return_value = {'values': []}
        adapter.append('sheet', row)
        service.spreadsheets().values().append.assert_not_called()
        self.assertEqual(service.spreadsheets().values().update.call_args.kwargs['range'], "'Sheet1'!A1:M1")
        self.assertEqual(service.spreadsheets().values().update.call_args.kwargs['valueInputOption'], 'RAW')
        service.spreadsheets().values().get().execute.return_value = {'values': [['doc', 'Invoice']]}
        self.assertEqual(adapter.read('sheet'), [row])
        service.files().list().execute.return_value = {'files':[{'id':'file'}]}
        service.files().get().execute.return_value = {'id':'file', 'webViewLink':'https://example.invalid/file'}
        g.GoogleDrive(service).find('photo-v03-test:root')
        self.assertIn('webViewLink', service.files().get.call_args.kwargs['fields'])

    def test_prefixed_upload_property_is_actual_sha(self):
        import google_clients as g
        service = MagicMock()
        g.GoogleDrive(service).create('photo-v03-test:doc:abc:page:1', 'page.jpg', 'image/jpeg', 'folder', b'original')
        self.assertEqual(service.files().create.call_args.kwargs['body']['appProperties']['sha256'],
                         hashlib.sha256(b'original').hexdigest())

    def test_known_absent_fields_stay_blank_without_claiming_uncertainty(self):
        result = self.archive(metadata=dict(self.metadata, uncertain_fields=[]))
        self.assertEqual(result['uncertain_fields'], [])
        self.assertEqual(self.sheets.rows[0][3], '')

    def test_public_errors_suppress_provider_content(self):
        p = self.module()
        root = Path(__file__).resolve().parents[1] / 'fixtures/photos'
        manifest = json.loads((root/'manifest.json').read_text())
        self.drive.account = MagicMock(side_effect=ValueError('SECRET PROVIDER BODY'))
        with self.assertRaises(p.Closed) as caught:
            p.archive_photos([root/manifest['files'][0]['file']], self.metadata, 'fixture',
                             explicit_instruction=True, drive=self.drive, sheets=self.sheets,
                             state_dir=self.home/'state')
        self.assertNotIn('SECRET', str(caught.exception))

    def test_partial_upload_and_append_reconcile_without_blind_retry(self):
        p = self.module()
        for target in ('page', 'row'):
            for committed in (True, False):
                with self.subTest(target=target, committed=committed):
                    self.setUp()
                    create, append = self.drive.create, self.sheets.append
                    attempts = []
                    def faulty_create(key, *args):
                        if target == 'page' and key.endswith(':page:2'):
                            attempts.append(key)
                            if committed:
                                create(key, *args)
                            raise TimeoutError('private body')
                        return create(key, *args)
                    def faulty_append(*args):
                        attempts.append('row')
                        if committed:
                            append(*args)
                        raise TimeoutError('private body')
                    self.drive.create = faulty_create
                    if target == 'row':
                        self.sheets.append = faulty_append
                    with self.assertRaises(p.Closed):
                        self.archive()
                    before = len(self.drive.items)
                    if committed:
                        self.assertEqual(self.archive()['status'], 'verified')
                    else:
                        with self.assertRaises(p.Closed):
                            self.archive()
                    self.assertEqual(len(attempts), 1)
                    self.assertEqual(len(self.drive.items), before)

    def test_conflicts_and_corruption_fail_closed(self):
        p = self.module()
        for mode in ('metadata', 'order', 'bytes', 'row', 'duplicate', 'missing'):
            with self.subTest(mode=mode):
                self.setUp()
                self.archive()
                changes = {}
                if mode == 'metadata': changes['metadata'] = dict(self.metadata, summary='changed')
                if mode == 'order': changes['pages'] = self.pages[::-1]
                if mode == 'bytes': self.drive.items[-1]['content'] = b'corrupt'
                if mode == 'row': self.sheets.rows[0][1] = 'Tax'
                if mode == 'duplicate': self.sheets.rows.append(self.sheets.rows[0][:])
                if mode == 'missing': self.sheets.rows.clear()
                self.drive.create = MagicMock(side_effect=AssertionError('unexpected write'))
                self.sheets.append = MagicMock(side_effect=AssertionError('unexpected append'))
                with self.assertRaises(p.Closed):
                    self.archive(**changes)
                self.drive.create.assert_not_called()
                self.sheets.append.assert_not_called()

if __name__ == '__main__':
    unittest.main()
