import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))

class PilotTests(unittest.TestCase):
    def test_requires_explicit_pilot_and_upload_confirmation(self):
        self.assertIsNotNone(importlib.util.find_spec('pilot'), 'pilot CLI missing')
        from pilot import main
        factory = Mock()
        for args in ([], ['--upload'], ['--synthetic-pilot','--upload']):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main(args, client_factory=factory)
        factory.assert_not_called()

    @unittest.skipUnless(importlib.util.find_spec('pypdf'), 'isolated pypdf required')
    def test_offline_extraction_and_injected_upload(self):
        self.assertIsNotNone(importlib.util.find_spec('pilot'), 'pilot CLI missing')
        from pilot import main
        from settings import Settings
        from test_butler import MemoryDrive, MemorySheets
        factory = Mock(return_value=(MemoryDrive(),MemorySheets()))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main(['--synthetic-pilot'], client_factory=factory), 0)
        self.assertEqual(json.loads(output.getvalue())['status'], 'local-only')
        factory.assert_not_called()
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as tmp, patch.dict(os.environ, {'HERMES_HOME':tmp}), patch('butler.load_settings', return_value=Settings(account='butler@example.invalid')):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['--synthetic-pilot','--upload','--confirm-upload'], client_factory=factory), 0)
        self.assertEqual(len(factory.return_value[1].rows), 1)

if __name__ == '__main__':
    unittest.main()
