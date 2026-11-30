"""Real Google SDK request construction with offline HttpMockSequence, not live verification."""
import importlib.util
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))

class SDKTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec('googleapiclient'), 'isolated Google SDK required')
    def test_real_sdk_requests_with_offline_http(self):
        from googleapiclient.discovery import build
        from googleapiclient.http import HttpMockSequence
        from google_clients import GoogleDrive, GoogleSheets
        import json
        http = HttpMockSequence([
            ({'status':'200'}, json.dumps({'user':{'emailAddress':'butler@example.invalid'}})),
            ({'status':'200'}, '{"id":"file"}'),
            ({'status':'200'}, b'original'),
            ({'status':'200'}, '{"files":[{"id":"file"}]}'),
            ({'status':'200'}, '{"id":"file"}'),
        ])
        drive = GoogleDrive(build('drive','v3',http=http,static_discovery=True,cache_discovery=False))
        self.assertEqual(drive.account(), 'butler@example.invalid')
        self.assertEqual(drive.create('sha256:abc','synthetic.pdf','application/pdf','parent',b'original'), 'file')
        self.assertEqual(drive.download('file'), b'original')
        self.assertEqual(drive.find('sha256:abc'), [{'id':'file'}])
        http = HttpMockSequence([({'status':'200'}, '{}'), ({'status':'200'}, '{"values":[["sha","file"]]}')])
        sheets = GoogleSheets(build('sheets','v4',http=http,static_discovery=True,cache_discovery=False))
        sheets.append('sheet',['sha','file']+['']*9)
        self.assertEqual(sheets.read('sheet'), [['sha','file']+['']*9])

if __name__ == '__main__':
    unittest.main()
