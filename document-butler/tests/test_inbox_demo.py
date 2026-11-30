import unittest,sys,subprocess,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from inbox_parse import parse_message
ROOT=Path(__file__).resolve().parents[1]
class DemoTests(unittest.TestCase):
    def test_fictional_fixtures_and_expected_metadata_independent(self):
        self.assertTrue((ROOT/'fixtures/emails/pdf-forward.eml').is_file())
        expected=json.loads((ROOT/'fixtures/emails/expected.json').read_text())
        for name in ('pdf-forward','body-forward'):
            parsed=parse_message((ROOT/f'fixtures/emails/{name}.eml').read_bytes(),name,['parent@example.invalid'])
            self.assertEqual(len(parsed['candidates']),2 if name=='pdf-forward' else 1)
            self.assertIn('metadata',expected[name])
        parsed=parse_message((ROOT/'fixtures/emails/pdf-forward.eml').read_bytes(),'pdf',['parent@example.invalid'])
        self.assertEqual(parsed['candidates'][0]['content'],(ROOT/'fixtures/synthetic-invoice.pdf').read_bytes())
        body=parse_message((ROOT/'fixtures/emails/body-forward.eml').read_bytes(),'body',['parent@example.invalid'])
        self.assertIn('45.60',body['body'])
        self.assertEqual(expected['body-forward']['metadata']['amount'],'45.60')
        self.assertEqual(expected['body-forward']['metadata']['currency'],'EUR')
        self.assertEqual(expected['body-forward']['metadata']['reference'],'BODY-INV-004')
    def test_synthetic_executable_demo(self):
        result=subprocess.run([sys.executable,str(ROOT/'scripts/inbox_demo.py')],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        output=json.loads(result.stdout)
        self.assertEqual(output['status'],'verified_offline')
        self.assertEqual(output['primary_rows'],2)
        self.assertEqual(output['replay_new_writes'],0)
        self.assertFalse(output['actual_ai_extraction'])
