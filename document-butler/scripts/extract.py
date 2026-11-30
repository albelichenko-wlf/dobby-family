"""Local text extraction for the single approved synthetic PDF, not OCR."""
import hashlib
from pathlib import Path
from butler import Closed, validate_metadata

SYNTHETIC_SHA256 = '7eb3976aa8d8bff6646b39c46dbbc5eebffa8cd0a431d0f402621083195989f7'


def extract_synthetic(path):
    content = Path(path).read_bytes()
    if hashlib.sha256(content).hexdigest() != SYNTHETIC_SHA256:
        raise Closed('Real document extraction is disabled by privacy gate')
    import io
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(content))
    text = '\n'.join(page.extract_text() or '' for page in reader.pages)
    if not text.strip() or 'SYNTHETIC PILOT - NOT A REAL INVOICE' not in text:
        raise Closed('No verified synthetic text; extraction stopped')
    data = {}
    for line in text.splitlines():
        key, separator, value = line.partition(':')
        if separator and key in ('issuer', 'date', 'amount', 'currency', 'reference'):
            if key in data:
                raise Closed('Ambiguous extracted field')
            data[key] = value.strip()
    # Classification and submitter are explicit workflow annotations, not extracted facts.
    data['category'] = 'Invoice'
    data['submitter'] = 'synthetic-pilot'
    return validate_metadata(data)
