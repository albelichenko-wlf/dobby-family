import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))

class GoogleTests(unittest.TestCase):
    def test_builds_only_drive_and_sheets_with_isolated_credentials(self):
        import google_clients as g
        self.assertTrue(hasattr(g,'build_clients'), 'SDK builder missing')
        from unittest.mock import patch
        import types
        credentials = types.ModuleType('google.oauth2.credentials')
        credentials.Credentials = MagicMock()
        discovery = types.ModuleType('googleapiclient.discovery')
        discovery.build = MagicMock()
        modules = {'google':types.ModuleType('google'), 'google.oauth2':types.ModuleType('google.oauth2'),
                   'google.oauth2.credentials':credentials, 'googleapiclient':types.ModuleType('googleapiclient'),
                   'googleapiclient.discovery':discovery}
        with patch.dict(sys.modules, modules), patch.object(g,'load_token_data',return_value={'isolated':True}):
            drive, sheets = g.build_clients()
        self.assertIsInstance(drive, g.GoogleDrive)
        self.assertIsInstance(sheets, g.GoogleSheets)
        self.assertEqual([call.args[:2] for call in discovery.build.call_args_list], [('drive','v3'), ('sheets','v4')])
        credentials.Credentials.from_authorized_user_info.assert_called_once_with({'isolated':True}, scopes=[g.SCOPE])

    def test_only_private_isolated_exact_scope_token_is_accepted(self):
        import google_clients as g
        self.assertTrue(hasattr(g,'load_token_data'), 'credential guard missing')
        import tempfile, os, json
        from unittest.mock import patch
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=root) as tmp, patch.dict(os.environ, {'HERMES_HOME':tmp}):
            home = Path(tmp)
            (home/'google_token.json').write_text('{}')
            with self.assertRaises(FileNotFoundError):
                g.load_token_data()
            folder = home/'document-butler'
            folder.mkdir(mode=0o700)
            token = folder/'token.json'
            payload = {'scopes':['https://www.googleapis.com/auth/drive.file'], 'refresh_token':'fake'}
            token.write_text(json.dumps(payload)); token.chmod(0o600)
            self.assertEqual(g.load_token_data(), payload)
            token.chmod(0o644)
            with self.assertRaises(g.Closed):
                g.load_token_data()
            token.chmod(0o600)
            payload['scopes'].append('https://www.googleapis.com/auth/calendar')
            token.write_text(json.dumps(payload))
            with self.assertRaises(g.Closed):
                g.load_token_data()

    def test_sheets_raw_and_trimmed_readback(self):
        import google_clients as g
        self.assertTrue(hasattr(g,'GoogleSheets'), 'Sheets adapter missing')
        service = MagicMock()
        s = g.GoogleSheets(service)
        row = ['sha','file','=FORMULA'] + [''] * 8
        s.append('registry', row)
        args = service.spreadsheets().values().append.call_args.kwargs
        self.assertEqual(args['valueInputOption'], 'RAW')
        self.assertEqual(args['insertDataOption'], 'INSERT_ROWS')
        self.assertEqual(args['body'], {'majorDimension':'ROWS', 'values':[row]})
        service.spreadsheets().values().get().execute.return_value = {'values':[['sha','file','=FORMULA']]}
        self.assertEqual(s.read('registry'), [row])

    def test_original_bytes_upload_and_download(self):
        from google_clients import GoogleDrive
        from unittest.mock import patch
        import types
        service = MagicMock()
        d = GoogleDrive(service)
        http = types.ModuleType('googleapiclient.http')
        http.MediaIoBaseUpload = MagicMock(return_value='media')
        with patch.dict(sys.modules, {'googleapiclient':types.ModuleType('googleapiclient'), 'googleapiclient.http':http}):
            d.create('sha256:abc','file.pdf','application/pdf','folder', b'original')
        self.assertEqual(service.files().create.call_args.kwargs.get('media_body'), 'media')
        self.assertEqual(http.MediaIoBaseUpload.call_args.args[0].getvalue(), b'original')
        body = service.files().create.call_args.kwargs['body']
        self.assertEqual(body['appProperties']['sha256'], __import__('hashlib').sha256(b'original').hexdigest())
        service.files().get_media().execute.return_value = b'original'
        self.assertEqual(d.download('file'), b'original')

    def test_drive_account_and_paginated_app_keys(self):
        self.assertIsNotNone(importlib.util.find_spec('google_clients'), 'Google adapter missing')
        from google_clients import GoogleDrive
        service = MagicMock()
        service.about().get().execute.return_value = {'user':{'emailAddress':'butler@example.invalid'}}
        service.files().list().execute.side_effect = [{'files':[{'id':'one'}], 'nextPageToken':'next'}, {'files':[{'id':'two'}]}]
        service.files().get().execute.side_effect = [{'id':'one'}, {'id':'two'}]
        d = GoogleDrive(service)
        self.assertEqual(d.account(), 'butler@example.invalid')
        self.assertEqual([r['id'] for r in d.find('root')], ['one','two'])
        calls = service.files().list.call_args_list
        self.assertIn("appProperties has { key='butlerKey' and value='root' }", calls[-2].kwargs['q'])
        self.assertEqual(calls[-1].kwargs['pageToken'], 'next')
        service.files().create().execute.return_value = {'id':'created'}
        self.assertEqual(d.create('root','Dobby Family Archive','application/vnd.google-apps.folder'), 'created')
        body = service.files().create.call_args.kwargs['body']
        self.assertEqual(body['appProperties'], {'butlerKey':'root','butlerApp':'family-document-butler-v1'})
        service.files().create().execute.assert_called_with(num_retries=0)

if __name__ == '__main__':
    unittest.main()
