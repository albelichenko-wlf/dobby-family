"""Fictional, offline Family Inbox contracts."""
import sys, json, tempfile, unittest, importlib.util
from pathlib import Path
from email.message import EmailMessage
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
ROOT = Path(__file__).resolve().parents[1]


def message(body='Invoice from Fictional School', attachments=()):
    inner = EmailMessage(); inner['From'] = 'school@example.invalid'; inner['Subject'] = 'Invoice'
    inner.set_content(body)
    for data, mime, name in attachments:
        inner.add_attachment(data, maintype=mime.split('/')[0], subtype=mime.split('/')[1], filename=name)
    outer = EmailMessage(); outer['From'] = 'parent@example.invalid'; outer['Subject'] = 'Fwd: invoice'
    outer.set_content('Manually forwarded document'); outer.add_attachment(inner)
    return outer.as_bytes()


class ParseTests(unittest.TestCase):
    def parse(self, raw, **kw):
        self.assertIsNotNone(importlib.util.find_spec('inbox_parse'), 'MIME intake missing')
        from inbox_parse import parse_message
        return parse_message(raw, 'message1', ['parent@example.invalid'], **kw)

    def test_pdf_forward_preserves_exact_bytes_and_stable_candidate(self):
        pdf = (ROOT/'fixtures/synthetic-invoice.pdf').read_bytes()
        raw = message(attachments=[(pdf, 'application/pdf', '../../invoice.pdf')])
        parsed = self.parse(raw)
        self.assertEqual(parsed['raw'], raw)
        self.assertEqual(parsed['forwarder'], 'parent@example.invalid')
        self.assertEqual(parsed['original_sender'], 'school@example.invalid')
        self.assertEqual(parsed['candidates'][0]['content'], pdf)
        self.assertEqual(parsed['candidates'][0]['name'], 'invoice.pdf')
        self.assertEqual(parsed['candidates'][0]['id'], self.parse(raw)['candidates'][0]['id'])
        self.assertIn('Invoice', parsed['body'])

    def test_inline_html_and_body_only(self):
        outer = EmailMessage(); outer['From']='parent@example.invalid'
        outer.set_content('<html><script>evil()</script><p>---------- Forwarded message ---------</p><p>From: school@example.invalid</p><p>Subject: Invoice</p><p>Invoice total EUR 18</p><img src="https://example.invalid/track"></html>', subtype='html')
        result=self.parse(outer.as_bytes())
        self.assertEqual(result['candidates'][0]['mime'], 'text/plain')
        self.assertNotIn('evil', result['body'])
        self.assertNotIn('https://', result['body'])
        self.assertEqual(result['provenance'], 'inline_unverified')

    def test_validation_and_no_silent_unsupported_loss(self):
        from butler import Closed
        for raw in [message().replace(b'parent@example.invalid', b'Parent <attacker@example.invalid>'),
                    message().replace(b'From: parent@example.invalid', b'From: parent@example.invalid\nSender: attacker@example.invalid'),
                    message().replace(b'From: parent@example.invalid', b'From: parent@example.invalid\nFrom: parent@example.invalid'),
                    message(attachments=[(b'bad','application/pdf','x.pdf')]),
                    message(attachments=[(b'zip','application/zip','x.zip')]),
                    b'From: parent@example.invalid\nContent-Type: multipart/mixed; boundary=abc\n\nmissing']:
            with self.subTest(raw=raw[:30]), self.assertRaises(Closed): self.parse(raw)
        with self.assertRaises(Closed): self.parse(message(), max_raw=10)
        ad=EmailMessage(); ad['From']='parent@example.invalid'; ad.set_content('Sale today')
        with self.assertRaises(Closed): self.parse(ad.as_bytes())

    def test_multiple_nested_and_image(self):
        image=(ROOT/'fixtures/photos/single_invoice.jpg').read_bytes()
        raw=message(attachments=[(image,'image/jpeg','photo.jpg'),((ROOT/'fixtures/synthetic-invoice.pdf').read_bytes(),'application/pdf','a.pdf')])
        nested=EmailMessage(); nested['From']='parent@example.invalid'; nested.set_content('Forward'); nested.add_attachment(__import__('email').message_from_bytes(raw, policy=__import__('email').policy.default))
        result=self.parse(nested.as_bytes())
        self.assertEqual(len(result['candidates']),3)
        self.assertEqual(len({c['id'] for c in result['candidates']}),3)
        self.assertEqual(json.loads(result['original_sender']),['parent@example.invalid','school@example.invalid'])

    def test_body_is_candidate_even_with_logo_or_pdf(self):
        for data,mime,name in [((ROOT/'fixtures/photos/single_invoice.jpg').read_bytes(),'image/jpeg','logo.jpg'),((ROOT/'fixtures/synthetic-invoice.pdf').read_bytes(),'application/pdf','other.pdf')]:
            result=self.parse(message(body='Fictional body invoice EUR 45.60 reference BODY-INV-004',attachments=[(data,mime,name)]))
            self.assertEqual(len(result['candidates']),2)
            self.assertEqual(result['candidates'][-1]['mime'],'text/plain')

    def test_encrypted_pdf_rejected(self):
        import io
        from pypdf import PdfReader, PdfWriter
        from butler import Closed
        writer=PdfWriter(); writer.append_pages_from_reader(PdfReader(ROOT/'fixtures/synthetic-invoice.pdf')); writer.encrypt('fictional')
        stream=io.BytesIO(); writer.write(stream)
        with self.assertRaises(Closed): self.parse(message(attachments=[(stream.getvalue(),'application/pdf','locked.pdf')]))
