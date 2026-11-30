import sys
import unittest
from pathlib import Path
from email.message import EmailMessage
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from inbox_parse import parse_message
from butler import Closed

class OriginalSenderTests(unittest.TestCase):
    def test_uncertain_original_sender_does_not_reject_allowed_forward(self):
        m=EmailMessage();m['From']='parent@example.invalid';m['To']='butler@example.invalid';m['Subject']='Fwd: fictional invoice'
        m.set_content('---------- Forwarded message ---------\nFrom: Unidentifiable original sender\nSubject: Fictional invoice\n\nInvoice EUR 12.34, reference SYNTHETIC.\n')
        result=parse_message(m.as_bytes(),'fictional-message',['parent@example.invalid'])
        self.assertEqual(result['original_sender'],'')
        self.assertEqual(result['provenance'],'inline_original_unknown')
        self.assertTrue(result['candidates'])
    def test_outer_sender_stays_strict(self):
        m=EmailMessage();m['From']='Unidentifiable sender';m['Subject']='Fwd: invoice';m.set_content('test')
        with self.assertRaises(Closed):parse_message(m.as_bytes(),'fictional-message',['parent@example.invalid'])
