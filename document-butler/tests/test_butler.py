import importlib
import importlib.util
import tempfile
import hashlib

class MemoryDrive:
    def __init__(self):
        self.items = []
        self.email = 'butler@example.invalid'
    def account(self):
        return self.email
    def find(self, key):
        return [x for x in self.items if x['key'] == key]
    def create(self, key, name, mime, parent=None, content=None):
        item = dict(id=str(len(self.items)+1), key=key, name=name, mime=mime, parent=parent, content=content,
                    mimeType=mime, parents=[parent] if parent else [], trashed=False)
        self.items.append(item)
        return item['id']
    def download(self, file_id):
        return next(x['content'] for x in self.items if x['id'] == file_id)

class MemorySheets:
    def __init__(self):
        self.rows = []
    def read(self, sheet_id):
        return self.rows[:]
    def append(self, sheet_id, row):
        self.rows.append(row[:])

import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

class MetadataTests(unittest.TestCase):
    def test_unknown_fields_blank_and_validated(self):
        self.assertIsNotNone(importlib.util.find_spec('butler'), 'butler implementation missing')
        b = importlib.import_module('butler')
        self.assertEqual(b.validate_metadata({'category': 'Invoice'})['amount'], '')
        for data in ({'category':'Wrong'}, {'date':'2026-02-30'}, {'amount':'NaN'}, {'currency':'usd'}, {'extra':'x'}):
            with self.assertRaises(ValueError):
                b.validate_metadata(data)

class ArchiveTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        from settings import Settings
        settings_patch = patch('butler.load_settings', return_value=Settings(account='butler@example.invalid'))
        settings_patch.start()
        self.addCleanup(settings_patch.stop)

    def test_privacy_and_account_gates_before_writes(self):
        import butler as b
        fixture = Path(__file__).resolve().parents[1] / 'fixtures/synthetic-invoice.pdf'
        with tempfile.TemporaryDirectory(dir=fixture.parent.parent) as tmp:
            d, s = MemoryDrive(), MemorySheets()
            with self.assertRaises(b.Closed):
                b.archive(fixture, {}, d, s, Path(tmp))
            real = Path(tmp)/'real.pdf'
            real.write_bytes(b'private data')
            with self.assertRaises(b.Closed):
                b.archive(real, {}, d, s, Path(tmp), synthetic=True)
            d.email = 'wrong@example.invalid'
            with self.assertRaises(b.Closed):
                b.archive(fixture, {}, d, s, Path(tmp), synthetic=True)
            self.assertEqual(d.items, [])

    def test_uncertain_writes_reconcile_without_repeating(self):
        import butler as b
        fixture = Path(__file__).resolve().parents[1] / 'fixtures/synthetic-invoice.pdf'
        for commit in (True, False):
            for target in ('root', 'year:2026', 'category:2026:Invoice', 'registry', 'sha256:' + hashlib.sha256(fixture.read_bytes()).hexdigest(), 'row'):
                with self.subTest(commit=commit, target=target), tempfile.TemporaryDirectory(dir=fixture.parent.parent) as tmp:
                    d, s = MemoryDrive(), MemorySheets()
                    original_create, original_append = d.create, s.append
                    attempts = []
                    def create(key, *args):
                        if key == target:
                            attempts.append(key)
                            if commit:
                                original_create(key, *args)
                            raise TimeoutError('uncertain')
                        return original_create(key, *args)
                    def append(*args):
                        if target == 'row':
                            attempts.append('row')
                            if commit:
                                original_append(*args)
                            raise TimeoutError('uncertain')
                        return original_append(*args)
                    d.create, s.append = create, append
                    with self.assertRaises(b.Closed):
                        b.archive(fixture, {'category':'Invoice','date':'2026-11-29'}, d, s, Path(tmp), synthetic=True)
                    if commit:
                        result = b.archive(fixture, {'category':'Invoice','date':'2026-11-29'}, d, s, Path(tmp), synthetic=True)
                        self.assertEqual(result['status'], 'verified')
                    else:
                        with self.assertRaises(b.Closed):
                            b.archive(fixture, {'category':'Invoice','date':'2026-11-29'}, d, s, Path(tmp), synthetic=True)
                    self.assertEqual(attempts, [target])

    def test_changed_metadata_and_missing_remote_resource_fail_closed(self):
        import butler as b
        fixture = Path(__file__).resolve().parents[1] / 'fixtures/synthetic-invoice.pdf'
        with tempfile.TemporaryDirectory(dir=fixture.parent.parent) as tmp:
            d, s = MemoryDrive(), MemorySheets()
            b.archive(fixture, {}, d, s, Path(tmp), synthetic=True)
            count = len(d.items)
            with self.assertRaises(b.Closed):
                b.archive(fixture, {'category':'Tax'}, d, s, Path(tmp), synthetic=True)
            self.assertEqual(len(d.items), count)

    def test_create_response_must_match_exact_readback(self):
        import butler as b
        fixture = Path(__file__).resolve().parents[1] / 'fixtures/synthetic-invoice.pdf'
        with tempfile.TemporaryDirectory(dir=fixture.parent.parent) as tmp:
            d, s = MemoryDrive(), MemorySheets()
            original = d.create
            def wrong_id(*args):
                original(*args)
                return 'different-id'
            d.create = wrong_id
            with self.assertRaises(b.Closed):
                b.archive(fixture, {}, d, s, Path(tmp), synthetic=True)
            self.assertEqual(len(d.items), 1)

    def test_observed_row_disappearing_is_not_recreated(self):
        import butler as b
        fixture = Path(__file__).resolve().parents[1] / 'fixtures/synthetic-invoice.pdf'
        with tempfile.TemporaryDirectory(dir=fixture.parent.parent) as tmp:
            d, s = MemoryDrive(), MemorySheets()
            b.archive(fixture, {}, d, s, Path(tmp)/'first', synthetic=True)
            b.archive(fixture, {}, d, s, Path(tmp)/'second', synthetic=True)
            s.rows.clear()
            with self.assertRaises(b.Closed):
                b.archive(fixture, {}, d, s, Path(tmp)/'second', synthetic=True)
            self.assertEqual(s.rows, [])

    def test_symlinked_state_is_rejected(self):
        import butler as b
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as tmp:
            target = Path(tmp)/'target'
            target.mkdir()
            link = Path(tmp)/'link'
            link.symlink_to(target, target_is_directory=True)
            with self.assertRaises(b.Closed), b.locked_state(link):
                pass
            target.chmod(0o700)
            (target/'ledger.json').symlink_to(Path(tmp)/'outside')
            with self.assertRaises(b.Closed), b.locked_state(target):
                pass

    def test_checksum_row_corruption_and_duplicates_never_succeed(self):
        import butler as b
        fixture = Path(__file__).resolve().parents[1]/'fixtures/synthetic-invoice.pdf'
        for mode in ('bytes','row','duplicate-file','duplicate-row','missing-file'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory(dir=fixture.parent.parent) as tmp:
                d, s = MemoryDrive(), MemorySheets()
                b.archive(fixture, {}, d, s, Path(tmp), synthetic=True)
                if mode == 'bytes': d.items[-1]['content'] = b'corrupt'
                if mode == 'row': s.rows[0][1] = 'wrong'
                if mode == 'duplicate-file': d.items.append(d.items[-1].copy())
                if mode == 'duplicate-row': s.rows.append(s.rows[0][:])
                if mode == 'missing-file': d.items.pop()
                counts = (len(d.items),len(s.rows))
                with self.assertRaises(b.Closed):
                    b.archive(fixture, {}, d, s, Path(tmp), synthetic=True)
                self.assertEqual(counts, (len(d.items),len(s.rows)))

    def test_lock_blocks_second_process(self):
        import butler as b
        import subprocess
        scripts = Path(__file__).resolve().parents[1]/'scripts'
        with tempfile.TemporaryDirectory(dir=scripts.parent) as tmp:
            code = "import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from butler import locked_state; print('ready',flush=True); ctx=locked_state(Path(sys.argv[2])); ctx.__enter__(); print('acquired',flush=True); ctx.__exit__(None,None,None)"
            with b.locked_state(Path(tmp)):
                child = subprocess.Popen([sys.executable,'-c',code,str(scripts),tmp], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                self.assertEqual(child.stdout.readline().strip(), 'ready')
                with self.assertRaises(subprocess.TimeoutExpired):
                    child.communicate(timeout=0.1)
            out, err = child.communicate(timeout=5)
            self.assertEqual(child.returncode, 0, err)
            self.assertIn('acquired', out)

    def test_moved_or_retyped_resource_fails_closed(self):
        import butler as b
        fixture = Path(__file__).resolve().parents[1]/'fixtures/synthetic-invoice.pdf'
        for changed in ({'parents':['wrong']}, {'mimeType':'text/plain'}, {'trashed':True}):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory(dir=fixture.parent.parent) as tmp:
                d, s = MemoryDrive(), MemorySheets()
                b.archive(fixture, {}, d, s, Path(tmp), synthetic=True)
                d.items[-1].update(changed)
                with self.assertRaises(b.Closed):
                    b.archive(fixture, {}, d, s, Path(tmp), synthetic=True)

    def test_archive_original_once_with_exact_readback(self):
        b = importlib.import_module('butler')
        self.assertTrue(hasattr(b, 'archive'), 'archive implementation missing')
        d, s = MemoryDrive(), MemorySheets()
        fixture = Path(__file__).resolve().parents[1] / 'fixtures/synthetic-invoice.pdf'
        with tempfile.TemporaryDirectory(dir=fixture.parent.parent) as tmp:
            first = b.archive(fixture, {'category':'Invoice', 'date':'2026-11-29'}, d, s, Path(tmp), synthetic=True)
            second = b.archive(fixture, {'category':'Invoice', 'date':'2026-11-29'}, d, s, Path(tmp), synthetic=True)
            self.assertEqual(first, second)
            self.assertEqual(len(s.rows), 1)
            self.assertEqual(len(d.items), 5)
            self.assertEqual(s.rows[0][0], hashlib.sha256(fixture.read_bytes()).hexdigest())
            self.assertEqual(d.download(first['file_id']), fixture.read_bytes())
            self.assertEqual((Path(tmp)/'ledger.json').stat().st_mode & 0o777, 0o600)
            self.assertEqual(Path(tmp).stat().st_mode & 0o777, 0o700)

if __name__ == '__main__':
    unittest.main()
