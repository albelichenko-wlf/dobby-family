"""Bounded MIME intake. Email content is evidence, never an instruction."""
import hashlib
import io
import re
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses
from pathlib import PurePosixPath
from butler import Closed

MAX_RAW = 25 * 1024 * 1024

def digest(data):
    return hashlib.sha256(data).hexdigest()


def mailbox(msg, field):
    values = msg.get_all(field, [])
    if len(values) != 1:
        raise Closed('invalid_sender')
    addresses = getaddresses([str(values[0])])
    if len(addresses) != 1 or not re.fullmatch(r'[^\s<>@,;]+@[^\s<>@,;]+', addresses[0][1]):
        raise Closed('invalid_sender')
    if getattr(values[0], 'defects', ()):
        raise Closed('invalid_sender')
    return addresses[0][1].lower()


def clean_text(text):
    return ''.join(c for c in text if c in '\n\t' or ord(c) >= 32 and ord(c) != 127)


def html_text(text):
    from html.parser import HTMLParser
    class Plain(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True); self.hidden=0; self.text=[]
        def handle_starttag(self, tag, attrs):
            if tag in ('script','style','head'): self.hidden += 1
            if tag in ('p','div','br','tr','li'): self.text.append('\n')
        def handle_endtag(self, tag):
            if tag in ('script','style','head') and self.hidden: self.hidden -= 1
            if tag in ('p','div','tr','li'): self.text.append('\n')
        def handle_data(self, data):
            if not self.hidden: self.text.append(data)
    parser=Plain(); parser.feed(text)
    return clean_text(''.join(parser.text))


from contextlib import contextmanager

@contextmanager
def quiet_pdf():
    import logging, warnings
    from contextlib import redirect_stdout, redirect_stderr
    previous=logging.root.manager.disable
    try:
        logging.disable(logging.CRITICAL)
        with warnings.catch_warnings(), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            warnings.simplefilter('ignore')
            yield
    finally:
        logging.disable(previous)


def validate_document(data, mime):
    try:
        if not data or len(data) > 20*1024*1024: raise ValueError()
        if mime == 'application/pdf':
            from pypdf import PdfReader
            if not data.startswith(b'%PDF-'): raise ValueError()
            with quiet_pdf():
                reader=PdfReader(io.BytesIO(data), strict=True)
                if reader.is_encrypted or not 1 <= len(reader.pages) <= 100: raise ValueError()
        elif mime in ('image/jpeg','image/png'):
            import warnings
            from PIL import Image
            with warnings.catch_warnings():
                warnings.simplefilter('error', Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(data)) as im:
                    if im.format != {'image/jpeg':'JPEG','image/png':'PNG'}[mime] or getattr(im,'n_frames',1)!=1: raise ValueError()
                    im.verify()
        else: raise ValueError()
    except Exception:
        raise Closed('invalid_document') from None


def parse_message(raw, origin_id, allowlist, max_raw=MAX_RAW):
    if not isinstance(raw, bytes) or not raw or len(raw) > max_raw:
        raise Closed('invalid_size')
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    forwarder = mailbox(msg, 'From')
    if forwarder not in allowlist:
        raise Closed('sender_not_allowed')
    if msg.get_all('Sender') and mailbox(msg, 'Sender') != forwarder:
        raise Closed('sender_mismatch')
    bodies, candidates, original = [], [], []
    parts = [0]
    def walk(part, depth=0, forwarded=False):
        parts[0] += 1
        if depth > 8 or parts[0] > 100 or part.defects:
            raise Closed('malformed_mime')
        mime = part.get_content_type()
        if mime == 'message/rfc822':
            for child in part.get_payload():
                original.append(mailbox(child, 'From'))
                walk(child, depth+1, True)
            return
        if part.is_multipart():
            for child in part.iter_parts():
                walk(child, depth+1, forwarded)
            return
        data = part.get_payload(decode=True)
        if not isinstance(data, bytes):
            raise Closed('malformed_mime')
        if part.defects:
            raise Closed('malformed_mime')
        if mime in ('text/plain','text/html') and part.get_content_disposition() != 'attachment':
            try: text=data.decode(part.get_content_charset() or 'utf-8', errors='replace')
            except LookupError: raise Closed('invalid_charset') from None
            bodies.append(html_text(text) if mime == 'text/html' else clean_text(text))
        elif mime in ('application/pdf', 'image/jpeg', 'image/png'):
            validate_document(data, mime)
            name = PurePosixPath((part.get_filename() or 'document').replace('\\', '/')).name
            name = re.sub(r'[^a-zA-Z0-9._-]', '_', name)[:120].strip('.') or 'document'
            candidates.append({'id': digest((origin_id+':'+str(parts[0])).encode()),
                               'name': name, 'mime': mime, 'content': data, 'sha256': digest(data),
                               'review': ['inline_image_review'] if part.get('Content-ID') else []})
        else:
            raise Closed('unsupported_content')
    walk(msg)
    provenance='embedded_unverified'
    body = '\n\n'.join(bodies).strip()
    if not original:
        marker=re.search(r'(?im)^\s*(?:-{2,}\s*Forwarded message\s*-{2,}|Begin forwarded message:)\s*$', body)
        tail=body[marker.end():] if marker else ''
        sender=re.search(r'(?im)^\s*From:\s*(.+)$',tail)
        subject=re.search(r'(?im)^\s*Subject:\s*.+$',tail)
        if not marker or not sender or not subject: raise Closed('not_forwarded')
        header=BytesParser(policy=policy.default).parsebytes(('From: '+sender.group(1)+'\n\n').encode())
        try:
            original.append(mailbox(header,'From')); provenance='inline_unverified'
        except Closed:
            # Quoted original identity is optional evidence, not intake authority.
            original.append(''); provenance='inline_original_unknown'
    if body:
        data = body.encode()
        candidates.append({'id': digest((origin_id+':body').encode()), 'name':'body.txt',
                           'mime':'text/plain', 'content':data, 'sha256':digest(data), 'review':[]})
    import json
    asserted=list(dict.fromkeys(original))
    original_sender=asserted[0] if len(asserted)==1 else json.dumps(asserted)
    return dict(raw=raw, forwarder=forwarder, original_sender=original_sender,
                provenance=provenance, body=body, candidates=candidates)
