import importlib.util
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))

class ExtractionTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec('pypdf'), 'isolated pypdf required')
    def test_extract_actual_synthetic_pdf(self):
        self.assertIsNotNone(importlib.util.find_spec('extract'), 'extraction implementation missing')
        from extract import extract_synthetic
        fixture = Path(__file__).resolve().parents[1]/'fixtures/synthetic-invoice.pdf'
        result = extract_synthetic(fixture)
        self.assertEqual(result['issuer'], 'Example Test Vendor')
        self.assertEqual(result['date'], '2026-11-29')
        self.assertEqual(result['amount'], '12.34')
        self.assertEqual(result['currency'], 'USD')
        self.assertEqual(result['reference'], 'SYNTHETIC-001')
        self.assertEqual(result['deadline'], '')

if __name__ == '__main__':
    unittest.main()
