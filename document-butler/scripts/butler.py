"""Manual-only document archive; no calendar integration."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
from contextlib import contextmanager
import re
from settings import load_settings

FIELDS = ('category', 'issuer', 'date', 'amount', 'currency', 'deadline', 'reference', 'summary', 'submitter')
CATEGORIES = ('Invoice', 'Insurance', 'Tax', 'School', 'Home', 'Other')
SCOPE = 'https://www.googleapis.com/auth/drive.file'


def validate_metadata(data):
    if not isinstance(data, dict) or set(data) - set(FIELDS):
        raise ValueError('Invalid metadata fields')
    result = {key: data.get(key, '') for key in FIELDS}
    for key, value in result.items():
        if not isinstance(value, str) or len(value) > 2000:
            raise ValueError('Metadata must contain bounded strings')
    if result['category'] and result['category'] not in CATEGORIES:
        raise ValueError('Invalid category')
    for key in ('date', 'deadline'):
        if result[key]:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', result[key]):
                raise ValueError('Invalid date')
            datetime.date.fromisoformat(result[key])
    if result['amount'] and not re.fullmatch(r'-?\d+(?:\.\d{1,2})?', result['amount']):
        raise ValueError('Invalid amount')
    if result['currency'] and not re.fullmatch(r'[A-Z]{3}', result['currency']):
        raise ValueError('Invalid currency')
    return result


class Closed(RuntimeError):
    """Safe stop: manual reconciliation may be required."""


@contextmanager
def locked_state(directory):
    directory = Path(directory)
    if directory.is_symlink() or (directory / 'ledger.json').is_symlink():
        raise Closed('Symlinked state refused')
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    fd = os.open(directory / 'archive.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'a') as lock:
        os.fchmod(lock.fileno(), 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield directory


def save_ledger(directory, ledger):
    path = directory / 'ledger.json'
    fd = os.open(directory / 'ledger.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as handle:
        os.fchmod(handle.fileno(), 0o600)
        json.dump(ledger, handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(directory / 'ledger.tmp', path)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def archive(path, metadata, drive, sheets, state_dir, *, synthetic=False, test_mode=False):
    if not synthetic:
        raise Closed('Privacy gate closed: real documents disabled')
    settings = load_settings()
    metadata = validate_metadata(metadata)
    content = Path(path).read_bytes()
    sha = hashlib.sha256(content).hexdigest()
    if sha != '7eb3976aa8d8bff6646b39c46dbbc5eebffa8cd0a431d0f402621083195989f7':
        raise Closed('Only the bundled synthetic fixture is permitted')
    if drive.account() != settings.account:
        raise Closed('Account verification failed')
    with locked_state(state_dir) as directory:
        ledger_path = directory / 'ledger.json'
        ledger = json.loads(ledger_path.read_text()) if ledger_path.exists() else {}
        request_key = 'request:' + sha
        fingerprint = hashlib.sha256(json.dumps(metadata, sort_keys=True).encode()).hexdigest()
        if request_key in ledger and ledger[request_key] != fingerprint:
            raise Closed('Metadata changed; manual reconciliation required')
        ledger[request_key] = fingerprint
        save_ledger(directory, ledger)

        def resource(key, name, mime, parent=None, data=None):
            if test_mode:
                key = 'test:' + key
            found = drive.find(key)
            if len(found) > 1:
                raise Closed('Ambiguous Drive resource')
            if not found:
                if key in ledger:
                    raise Closed('Unresolved Drive write; do not retry')
                ledger[key] = 'pending'
                save_ledger(directory, ledger)
                try:
                    ledger[key] = drive.create(key, name, mime, parent, data)
                    save_ledger(directory, ledger)
                except Exception:
                    raise Closed('Uncertain Drive write; reconcile on next run') from None
                found = drive.find(key)
            if len(found) != 1:
                raise Closed('Drive write not verified')
            item = found[0]
            if item.get('trashed') or item.get('mimeType') != mime or (parent and item.get('parents') != [parent]):
                raise Closed('Drive resource type or location changed')
            if key in ledger and ledger[key] not in ('pending', item['id']):
                raise Closed('Drive identity changed; manual reconciliation required')
            ledger[key] = found[0]['id']
            save_ledger(directory, ledger)
            return found[0]['id']

        folder_mime = 'application/vnd.google-apps.folder'
        root = resource('root', 'Dobby Document Butler TEST Archive' if test_mode else 'Dobby Family Archive', folder_mime)
        year = metadata['date'][:4] or 'Unknown'
        category = metadata['category'] or 'Other'
        year_id = resource('year:' + year, year, folder_mime, root)
        category_id = resource('category:' + year + ':' + category, category, folder_mime, year_id)
        registry = resource('registry', 'Dobby Document Butler TEST Registry' if test_mode else 'Dobby Document Registry', 'application/vnd.google-apps.spreadsheet', root)
        file_id = resource('sha256:' + sha, Path(path).name, 'application/pdf', category_id, content)
        if hashlib.sha256(drive.download(file_id)).hexdigest() != sha:
            raise Closed('Archived bytes do not match original')
        row = [sha, file_id] + [metadata[key] for key in FIELDS]
        rows = [r for r in sheets.read(registry) if r and r[0] == sha]
        if not rows:
            if 'row:' + sha in ledger:
                raise Closed('Unresolved registry write; do not retry')
            ledger['row:' + sha] = 'pending'
            save_ledger(directory, ledger)
            try:
                sheets.append(registry, row)
            except Exception:
                raise Closed('Uncertain registry write; reconcile on next run') from None
            rows = [r for r in sheets.read(registry) if r and r[0] == sha]
        if rows != [row]:
            raise Closed('Registry row not verified')
        ledger['row:' + sha] = 'verified'
        ledger[sha] = 'complete'
        save_ledger(directory, ledger)
        return {'sha256': sha, 'file_id': file_id, 'registry_id': registry, 'status': 'verified'}
