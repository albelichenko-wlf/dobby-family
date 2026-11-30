import importlib.util
import pathlib
import tempfile
import unittest
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'scripts'))

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'authorize.py'

class AuthorizationSafetyTests(unittest.TestCase):
    def test_auth_helper_is_isolated_and_rejects_calendar_client(self):
        self.assertTrue(SCRIPT.exists(), 'separate authorization helper not implemented')
        spec = importlib.util.spec_from_file_location('butler_authorize', SCRIPT)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(mod.SCOPES, ['https://www.googleapis.com/auth/drive.file'])
        with tempfile.TemporaryDirectory(dir=SCRIPT.parents[1]) as tmp:
            home = pathlib.Path(tmp)
            (home / 'google_client_secret.json').write_text('{"installed":{"client_id":"calendar-client"}}')
            with self.assertRaises(ValueError):
                mod.validate_client({'installed': {'client_id': 'calendar-client'}}, home)
            mod.validate_client({'installed': {'client_id': 'separate-client'}}, home)

    def test_private_write_never_overwrites_or_follows_symlinks(self):
        spec = importlib.util.spec_from_file_location('butler_authorize', SCRIPT)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory(dir=SCRIPT.parents[1]) as tmp:
            target = pathlib.Path(tmp) / 'token.json'
            mod.save_new_private(target, 'synthetic-only')
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                mod.save_new_private(target, 'replacement')
            self.assertEqual(target.read_text(), 'synthetic-only')
            link = pathlib.Path(tmp) / 'link.json'
            link.symlink_to(target)
            with self.assertRaises(OSError):
                mod.save_new_private(link, 'replacement')

    def test_noninteractive_auth_stops_before_reading_credentials(self):
        import subprocess
        import sys
        result = subprocess.run([sys.executable, str(SCRIPT), '--client-secret', '/nonexistent/private.json'], input='', capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('private interactive terminal', result.stderr)
        self.assertNotIn('Traceback', result.stderr)

if __name__ == '__main__':
    unittest.main()
