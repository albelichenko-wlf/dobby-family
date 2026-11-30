"""Receipt-only Telegram photo finalization; never invokes native vision.

Only run as a foreground terminal command in the admitted Telegram turn.
"""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integration.pilot_intake import (HEX, authorized, checked, encode, load_config,
                                     ordered, production_pages, read_bytes, read_json, runtime_home, write_new)
from photo_archive import _archive_photos, validate_metadata, validate_images

FAILURE = {'status': 'blocked', 'reply': 'Сохранение не подтверждено. Не повторяйте облачные записи вручную; требуется проверка пилота.'}


@contextmanager
def account_env(account):
    previous = os.environ.get('DOBBY_DOCUMENT_ACCOUNT')
    os.environ['DOBBY_DOCUMENT_ACCOUNT'] = account
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop('DOBBY_DOCUMENT_ACCOUNT', None)
        else:
            os.environ['DOBBY_DOCUMENT_ACCOUNT'] = previous


def photo_clients():
    from google_clients import build_clients, GooglePhotoSheets
    drive, sheets = build_clients()
    return drive, GooglePhotoSheets(sheets.service)


def finalize(request, metadata=None, *, runtime=None, client_factory=None, session_env=None):
    """Offline seams are keyword-only; the CLI cannot override runtime or session identity."""
    try:
        if not isinstance(request, str) or not HEX.fullmatch(request):
            raise ValueError('Invalid receipt id')
        runtime = Path(runtime) if runtime is not None else runtime_home()
        config = load_config(runtime)
        if config.get('enabled') is not True:
            raise ValueError('Disabled')
        if Path(config['repository_root']).resolve() != Path(__file__).resolve().parents[1]:
            raise ValueError('Repository mismatch')
        checked(runtime/'requests', directory=True)
        folder = checked(runtime/'requests'/request, directory=True)
        receipt = read_json(folder/'request.json')
        admission = read_json(folder/'admission.json')
        identity = receipt['identity']
        if (receipt.get('version') != 1 or receipt.get('explicit_instruction') is not True
                or receipt.get('request_id') != request or receipt.get('account') != config['account']
                or hashlib.sha256(encode(identity)).hexdigest() != request
                or hashlib.sha256(encode(receipt)).hexdigest() != admission['request_sha256']
                or not authorized(identity['platform'], identity['chat_id'], identity['sender_id'], config)):
            raise ValueError('Receipt mismatch')
        env = os.environ if session_env is None else session_env
        expected = {'HERMES_SESSION_PLATFORM': 'telegram', 'HERMES_SESSION_CHAT_ID': identity['chat_id'],
                    'HERMES_SESSION_ACTOR_ID': identity['sender_id'], 'HERMES_SESSION_KEY': admission['session_key'],
                    'HERMES_SESSION_MESSAGE_ID': admission['message_id']}
        if not all(value and env.get(key) == value for key, value in expected.items()):
            raise ValueError('Wrong originating session')
        if (admission['platform'] != identity['platform'] or admission['chat_id'] != identity['chat_id']
                or admission['sender_id'] != identity['sender_id']):
            raise ValueError('Admission mismatch')
        production = receipt.get('mode') == 'production'
        if receipt.get('mode', 'synthetic') not in ('synthetic', 'production'):
            raise ValueError('Invalid mode')
        if production and (config['real_documents_enabled'] is not True or identity['kind'] != 'message'):
            raise ValueError('Production disabled or album')
        admitted = read_json(runtime/'admitted.json')['images']
        paths = []
        for page in receipt['pages']:
            name = page['file']
            if name != f"page-{page['page_index']:03d}." + ('png' if page['mime'] == 'image/png' else 'jpg'):
                raise ValueError('Invalid copied path')
            paths.append(folder/name)
        contents = [read_bytes(path) for path in paths]
        pages = production_pages(contents) if production else ordered(contents, admitted)
        for entry, (index, sha, _, item) in zip(receipt['pages'], pages):
            if entry != {'sha256': sha, **item, 'file': f'page-{index:03d}.' + ('png' if item['mime'] == 'image/png' else 'jpg')}:
                raise ValueError('Admission changed')
        validate_images(paths, {p[1] for p in pages})
        lock = folder/'finalize.lock'
        if lock.exists() or lock.is_symlink():
            checked(lock)
        fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'r+b') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            saved_path = folder/'metadata.json'
            supplied = None
            if metadata is not None:
                checked(Path(metadata).parent, directory=True)
                supplied = validate_metadata(read_json(metadata))
            if saved_path.exists() or saved_path.is_symlink():
                saved = validate_metadata(read_json(saved_path))
                if supplied is not None and supplied != saved:
                    raise ValueError('Metadata frozen')
            else:
                if supplied is None:
                    raise ValueError('Vision metadata required')
                saved = supplied
                write_new(saved_path, encode(saved))
            state = runtime.parent/('state-photo-production' if production else 'state-photo-test')
            if state.exists() or state.is_symlink():
                checked(state, directory=True)
                for item in state.iterdir():
                    checked(item)
            with account_env(config['account']):
                from settings import load_settings
                load_settings()
                drive, sheets = (client_factory or photo_clients)()
                result = _archive_photos(paths, saved, 'telegram-pilot:' + request,
                                         explicit_instruction=True, drive=drive, sheets=sheets,
                                         state_dir=state, allowed_hashes={p[1] for p in pages},
                                         synthetic=not production, production=production,
                                         inbox_v04=config.get('inbox_v04_enabled') is True)
            if result.get('status') != 'verified':
                raise ValueError('Cloud readback incomplete')
            details = '; '.join(f'{field}: {value}' for field, value in saved.items()
                                if field != 'uncertain_fields' and value)
            uncertainty = ', '.join(saved['uncertain_fields']) or 'нет'
            reply = ('Сохранено и проверено. ' + details + '\nНеуверенные поля: ' + uncertainty
                     + '\nПапка: ' + result['folder_link'] + '\nФото: ' + ', '.join(result['image_links'])
                     + '\nТаблица: ' + result['registry_link'])
            verified = {**result, 'metadata': saved, 'reply': reply}
            if production:
                result_path = folder/'verified-result.json'
                if result_path.exists() or result_path.is_symlink():
                    if read_json(result_path) != verified:
                        raise ValueError('Verified result changed')
                else:
                    write_new(result_path, encode(verified))
                return {'status': 'verified', 'result_path': str(result_path)}
            return verified
    except Exception:
        return dict(FAILURE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request', required=True)
    parser.add_argument('--metadata', type=Path)
    args = parser.parse_args()
    result = finalize(args.request, args.metadata)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['status'] == 'verified' else 1


if __name__ == '__main__':
    raise SystemExit(main())
