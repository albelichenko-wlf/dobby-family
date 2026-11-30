"""Manual synthetic photo archival. Vision metadata is supplied, never invented."""
import hashlib
import json
from pathlib import Path
from butler import Closed, locked_state, save_ledger
from settings import load_settings

FIELDS = ('category', 'document_type', 'issuer', 'date', 'summary', 'amount',
          'currency', 'deadline', 'reference')
NAMESPACE = 'photo-v03-test:'
FOLDER = 'application/vnd.google-apps.folder'
SPREADSHEET = 'application/vnd.google-apps.spreadsheet'


def archive_photos(pages, metadata, submission_id, *, explicit_instruction, drive,
                   sheets, state_dir, allowed_hashes=None, synthetic=True):
    """Public entrypoint: supplied hashes may narrow, never expand fixed fixtures."""
    try:
        import re
        manifest = json.loads((Path(__file__).resolve().parents[1] /
                               'fixtures/photos/manifest.json').read_text())
        approved = {item['sha256'] for item in manifest['files']}
        if not approved or any(not re.fullmatch(r'[0-9a-f]{64}', sha) for sha in approved):
            raise Closed('Synthetic allowlist invalid')
        if allowed_hashes is not None:
            requested = set(allowed_hashes)
            if not requested or not requested <= approved:
                raise Closed('Synthetic allowlist cannot be expanded by callers')
            approved = requested
        return _archive_photos(pages, metadata, submission_id,
                               explicit_instruction=explicit_instruction, drive=drive, sheets=sheets,
                               state_dir=state_dir, allowed_hashes=approved, synthetic=synthetic)
    except Closed:
        raise
    except Exception:
        raise Closed('Photo archive failed; retain state for reconciliation') from None


def _digest(content):
    return hashlib.sha256(content).hexdigest()


def validate_metadata(data):
    from butler import validate_metadata as validate_pdf
    if not isinstance(data, dict) or set(data) != set(FIELDS) | {'uncertain_fields'}:
        raise ValueError('Exact photo metadata schema required')
    for field in FIELDS:
        if not isinstance(data[field], str) or len(data[field]) > 2000:
            raise ValueError('Metadata must contain bounded strings')
    validate_pdf({key: value for key, value in data.items() if key in FIELDS and key != 'document_type'})
    uncertain = data['uncertain_fields']
    if (not isinstance(uncertain, list) or any(not isinstance(v, str) or v not in FIELDS for v in uncertain)
            or len(set(uncertain)) != len(uncertain)):
        raise ValueError('Invalid uncertainty fields')
    return {**data, 'uncertain_fields': [field for field in FIELDS if field in uncertain]}


def validate_images(pages, allowed_hashes):
    contents, hashes = [], []
    try:
        import io
        import warnings
        from PIL import Image
        for page in pages:
            path = Path(page)
            if path.stat().st_size > 20 * 1024 * 1024:
                raise Closed('Image exceeds test limit')
            content = path.read_bytes()
            sha = _digest(content)
            if sha not in allowed_hashes:
                raise Closed('Only allowlisted synthetic image bytes are permitted')
            if not (content.startswith(b'\xff\xd8\xff') or content.startswith(b'\x89PNG\r\n\x1a\n')):
                raise Closed('JPEG or PNG magic required')
            with warnings.catch_warnings():
                warnings.simplefilter('error', Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(content)) as image:
                    if image.format not in ('JPEG', 'PNG') or getattr(image, 'n_frames', 1) != 1:
                        raise Closed('Single-frame JPEG or PNG required')
                    image.verify()
                with Image.open(io.BytesIO(content)) as image:
                    image.load()
            contents.append(content)
            hashes.append(sha)
    except Closed:
        raise
    except Exception:
        raise Closed('Image admission or decode failed') from None
    return contents, hashes


def _archive_photos(pages, metadata, submission_id, *, explicit_instruction, drive,
                    sheets, state_dir, allowed_hashes, synthetic=True, production=False):
    """Receipt finalizer/internal seam; public archive_photos remains synthetic-only."""
    if (explicit_instruction is not True or type(production) is not bool
            or (synthetic is not False if production else synthetic is not True)):
        raise Closed('Explicit archive mode required')
    if production and len(pages) != 1:
        raise Closed('Production requires one photo')
    namespace = 'photo-v03-production:' if production else NAMESPACE
    if not isinstance(submission_id, str) or not submission_id.strip() or len(submission_id) > 512:
        raise Closed('Invalid trusted submission identity')
    if not isinstance(pages, (list, tuple)) or not 1 <= len(pages) <= 20:
        raise Closed('An explicitly ordered nonempty page list is required')
    metadata = validate_metadata(metadata)
    contents, hashes = validate_images(pages, allowed_hashes)
    if drive.account() != load_settings().account:
        raise Closed('Account verification failed')
    doc_key = namespace + 'doc:' + _digest(submission_id.encode())
    fingerprint = _digest(json.dumps({'hashes': hashes, 'metadata': metadata}, sort_keys=True).encode())
    with locked_state(state_dir) as directory:
        path = directory / 'ledger.json'
        ledger = json.loads(path.read_text()) if path.exists() else {}
        request = doc_key + ':request'
        if request in ledger and ledger[request] != fingerprint:
            raise Closed('Submission changed; manual reconciliation required')
        ledger[request] = fingerprint
        save_ledger(directory, ledger)

        def resource(key, name, mime, parent=None, content=None):
            found = drive.find(key)
            if len(found) > 1:
                raise Closed('Ambiguous Drive resource')
            if not found:
                if key in ledger:
                    raise Closed('Unresolved Drive write; do not retry')
                ledger[key] = 'pending'
                save_ledger(directory, ledger)
                try:
                    ledger[key] = drive.create(key, name, mime, parent, content)
                    save_ledger(directory, ledger)
                except Exception:
                    raise Closed('Uncertain Drive write; reconcile on next run') from None
                found = drive.find(key)
            if len(found) != 1:
                raise Closed('Drive write not verified')
            item = found[0]
            if (item.get('trashed') or item.get('mimeType') != mime or
                    (parent and item.get('parents') != [parent])):
                raise Closed('Drive resource type or location changed')
            if key in ledger and ledger[key] not in ('pending', item['id']):
                raise Closed('Drive identity changed')
            if not isinstance(item.get('webViewLink'), str) or not item['webViewLink'].startswith('https://'):
                raise Closed('Drive API link missing')
            ledger[key] = item['id']
            save_ledger(directory, ledger)
            return item

        root = resource(namespace + 'root', 'Dobby Family Archive' if production else 'Dobby Document Butler TEST Archive', FOLDER)
        registry = resource(namespace + 'registry', 'Dobby Document Registry' if production else 'Dobby Document Butler TEST Photo Registry', SPREADSHEET, root['id'])
        folder = resource(doc_key, 'Document ' + doc_key.rsplit(':', 1)[-1][:16], FOLDER, root['id'])
        images = []
        for index, (content, sha) in enumerate(zip(contents, hashes), 1):
            png = content.startswith(b'\x89PNG\r\n\x1a\n')
            item = resource(doc_key + ':page:' + str(index),
                            f'page-{index:03d}.' + ('png' if png else 'jpg'),
                            'image/png' if png else 'image/jpeg', folder['id'], content)
            if _digest(drive.download(item['id'])) != sha:
                raise Closed('Archived bytes do not match original')
            images.append(item)
        links = [item['webViewLink'] for item in images]
        row = [doc_key] + [metadata[field] for field in FIELDS] + [
            json.dumps(metadata['uncertain_fields']), json.dumps(links), folder['webViewLink']]
        row_key = doc_key + ':row'
        rows = [r for r in sheets.read(registry['id']) if r and r[0] == doc_key]
        if not rows:
            if row_key in ledger:
                raise Closed('Unresolved registry write; do not retry')
            ledger[row_key] = 'pending'
            save_ledger(directory, ledger)
            try:
                sheets.append(registry['id'], row)
            except Exception:
                raise Closed('Uncertain registry write; reconcile on next run') from None
            rows = [r for r in sheets.read(registry['id']) if r and r[0] == doc_key]
        if rows != [row]:
            raise Closed('Registry row not verified')
        ledger[row_key] = 'verified'
        save_ledger(directory, ledger)
        return dict(status='verified', document_key=doc_key, summary=metadata['summary'],
                    uncertain_fields=metadata['uncertain_fields'], image_links=links,
                    folder_link=folder['webViewLink'], registry_link=registry['webViewLink'],
                    file_ids=[i['id'] for i in images], registry_id=registry['id'])
