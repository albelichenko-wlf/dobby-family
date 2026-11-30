"""Private runtime configuration: no real identities or live Google calls."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))


class SettingsTests(unittest.TestCase):
    def test_placeholder_or_malformed_account_is_rejected(self):
        from settings import load_settings
        for value in ('', ' ', 'CHANGE_ME', 'your-account', 'user@example.invalid',
                      'USER@EXAMPLE.INVALID', 'user@sub.example.invalid',
                      'user name@example.invalid', 'user@@example.invalid'):
            with self.subTest(value=value), patch.dict(os.environ, {'DOBBY_DOCUMENT_ACCOUNT': value}):
                with self.assertRaisesRegex(ValueError, 'DOBBY_DOCUMENT_ACCOUNT'):
                    load_settings()

    def test_archive_missing_setting_stops_before_any_writes(self):
        import tempfile
        import butler
        from test_butler import MemoryDrive, MemorySheets
        fixture = Path(__file__).resolve().parents[1] / 'fixtures/synthetic-invoice.pdf'
        with tempfile.TemporaryDirectory(dir=fixture.parent.parent) as tmp, patch.dict(os.environ, {}, clear=True):
            state = Path(tmp) / 'state'
            drive, sheets = MemoryDrive(), MemorySheets()
            with self.assertRaisesRegex(ValueError, 'DOBBY_DOCUMENT_ACCOUNT'):
                butler.archive(fixture, {}, drive, sheets, state, synthetic=True)
            self.assertFalse(state.exists())
            self.assertEqual(drive.items, [])
            self.assertEqual(sheets.rows, [])

    def test_authorizer_missing_setting_stops_before_directory_write(self):
        import authorize
        with patch.dict(os.environ, {}, clear=True), \
                patch.object(sys, 'argv', ['authorize.py', '--client-secret', 'not-read.json']), \
                patch.object(sys.stdin, 'isatty', return_value=True), \
                patch.object(sys.stdout, 'isatty', return_value=True), \
                patch.object(Path, 'mkdir', side_effect=ValueError('too late: directory write')) as mkdir:
            with self.assertRaisesRegex(ValueError, 'DOBBY_DOCUMENT_ACCOUNT'):
                authorize.main()
            mkdir.assert_not_called()

    def test_authorizer_uses_injected_account_for_hint_and_verification(self):
        import contextlib
        import io
        import tempfile
        import types
        from unittest.mock import MagicMock
        import authorize
        from settings import Settings
        flow_module = types.ModuleType('google_auth_oauthlib.flow')
        flow_module.InstalledAppFlow = MagicMock()
        flow = flow_module.InstalledAppFlow.from_client_config.return_value
        credentials = flow.run_local_server.return_value
        credentials.granted_scopes = authorize.SCOPES
        credentials.refresh_token = 'synthetic-only'
        credentials.to_json.return_value = 'synthetic-only'
        discovery = types.ModuleType('googleapiclient.discovery')
        discovery.build = MagicMock()
        drive = discovery.build.return_value
        modules = {'google_auth_oauthlib': types.ModuleType('google_auth_oauthlib'),
                   'google_auth_oauthlib.flow': flow_module,
                   'googleapiclient': types.ModuleType('googleapiclient'),
                   'googleapiclient.discovery': discovery}
        for actual in ('butler@example.invalid', 'wrong@example.invalid'):
            with self.subTest(actual=actual), tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as tmp:
                secret = Path(tmp) / 'client.json'
                secret.write_text('{"installed":{"client_id":"synthetic-client"}}')
                drive.about().get().execute.return_value = {'user': {'emailAddress': actual}}
                with patch.dict(os.environ, {'HERMES_HOME': tmp}), patch.dict(sys.modules, modules), \
                        patch('authorize.load_settings', return_value=Settings(account='butler@example.invalid')), \
                        patch.object(sys, 'argv', ['authorize.py', '--client-secret', str(secret)]), \
                        patch.object(sys.stdin, 'isatty', return_value=True), \
                        patch.object(sys.stdout, 'isatty', return_value=True), \
                        patch('authorize.os.umask'), contextlib.redirect_stdout(io.StringIO()):
                    # Redirected stdout is intentionally marked private for this offline test.
                    with patch.object(sys.stdout, 'isatty', return_value=True):
                        if actual == 'wrong@example.invalid':
                            with self.assertRaisesRegex(ValueError, 'Wrong Google account'):
                                authorize.main()
                        else:
                            authorize.main()
                self.assertEqual(flow.run_local_server.call_args.kwargs['login_hint'], 'butler@example.invalid')
                self.assertEqual((Path(tmp) / 'document-butler/token.json').exists(), actual == 'butler@example.invalid')

    def test_missing_account_is_rejected_without_fallback(self):
        self.assertIsNotNone(importlib.util.find_spec('settings'), 'shared settings missing')
        from settings import load_settings
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, 'DOBBY_DOCUMENT_ACCOUNT'):
                load_settings()
