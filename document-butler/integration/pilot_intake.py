"""Gated Telegram photo receipts. Standard library only; never calls cloud APIs."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat

REJECT = 'DOBBY_PILOT_REJECT_V1'
REPLY = 'Не сохранил: фото не допущено или комплект неполный. Для реальных документов разрешено только одно JPEG/PNG фото. Облачных записей не было.'
HEX = re.compile(r'[0-9a-f]{64}')


def runtime_home():
    return Path(os.environ.get('HERMES_HOME', str(Path.home()/'.hermes'))) / 'document-butler/telegram-pilot'


def checked(path, private=True, directory=False):
    path = Path(path).absolute()
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ValueError('Symlink refused')
    info = path.stat()
    if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise ValueError('Wrong file type')
    if private and (info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise ValueError('Private ownership and permissions required')
    return path


def read_bytes(path, private=True):
    path = checked(path, private)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        if os.fstat(stream.fileno()).st_size > 20 * 1024 * 1024:
            raise ValueError('Oversize')
        return stream.read()


def read_json(path):
    return json.loads(read_bytes(path))


def write_new(path, content):
    checked(Path(path).parent, directory=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())


def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()


def numeric(value, group=False):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError('Numeric ID required')
    text = str(value)
    if not re.fullmatch(r'-[1-9][0-9]*' if group else r'[1-9][0-9]*', text):
        raise ValueError('Numeric ID required')
    return text


def load_config(runtime):
    checked(runtime, directory=True)
    config = read_json(Path(runtime)/'config.json')
    numeric(config['group_id'], True)
    if not isinstance(config['allowed_user_ids'], list) or not config['allowed_user_ids']:
        raise ValueError('Allowlist required')
    for user in config['allowed_user_ids']:
        numeric(user)
    if not isinstance(config['account'], str) or not config['account']:
        raise ValueError('Account required')
    if not Path(config['repository_root']).is_absolute():
        raise ValueError('Absolute repository required')
    config.setdefault('real_documents_enabled', False)
    return config


def authorized(platform, group, sender, config):
    return (getattr(platform, 'value', platform) == 'telegram'
            and numeric(group, True) == numeric(config['group_id'], True)
            and numeric(sender) in [numeric(x) for x in config['allowed_user_ids']])


def addressed(text, config):
    names = ['добби', 'dobby']
    username = config.get('bot_username', '').lstrip('@')
    if username and re.fullmatch(r'[A-Za-z0-9_]+', username):
        names.append('@' + username)
    return bool(re.match(r'^\s*(?:' + '|'.join(re.escape(x) for x in names) +
                         r')[\s,:!]+(?:сохрани|сохранить|заархивируй|save|archive)\b', text, re.I))


def ordered(contents, admitted):
    pages = []
    for content in contents:
        sha = hashlib.sha256(content).hexdigest()
        item = admitted[sha]
        mime = 'image/png' if content.startswith(b'\x89PNG\r\n\x1a\n') else 'image/jpeg' if content.startswith(b'\xff\xd8\xff') else None
        if mime is None or item['mime'] != mime:
            raise ValueError('Image type mismatch')
        pages.append((item['page_index'], sha, content, item))
    groups = {p[3]['group'] for p in pages}
    if len(groups) != 1 or not groups <= {'single_invoice', 'school_album'}:
        raise ValueError('Mixed groups')
    count = 1 if groups == {'single_invoice'} else 2
    if (len(pages) != count or len({p[1] for p in pages}) != count
            or sorted(p[0] for p in pages) != list(range(1, count+1))
            or any(type(p[0]) is not int or type(p[3]['page_count']) is not int or p[3]['page_count'] != count for p in pages)):
        raise ValueError('Incomplete or duplicate pages')
    return sorted(pages)


def production_pages(contents):
    if len(contents) != 1:
        raise ValueError('Production requires one photo')
    content = contents[0]
    mime = 'image/png' if content.startswith(b'\x89PNG\r\n\x1a\n') else 'image/jpeg' if content.startswith(b'\xff\xd8\xff') else None
    if mime is None or len(content) > 20 * 1024 * 1024:
        raise ValueError('Bounded JPEG/PNG required')
    return [(1, hashlib.sha256(content).hexdigest(), content,
             dict(group='real_single', page_index=1, page_count=1, mime=mime))]


def intake(event, runtime=None):
    runtime = Path(runtime) if runtime is not None else runtime_home()
    try:
        config = load_config(runtime)
        source = event.source
        sender = getattr(event, 'user_id', None)
        sender = source.user_id if sender is None else sender
        if (config.get('enabled') is not True or getattr(event, 'internal', False)
                or not authorized(source.platform, source.chat_id, sender, config)
                or not addressed(event.text, config) or not event.media_urls):
            return None
    except Exception:
        return None
    try:
        admitted = read_json(runtime/'admitted.json')['images']
        contents = [read_bytes(path, private=False) for path in event.media_urls]
        raw = getattr(event, 'raw_message', None)
        album = getattr(raw, 'media_group_id', None)
        known = all(hashlib.sha256(content).hexdigest() in admitted for content in contents)
        mode = 'synthetic' if known else 'production'
        if mode == 'production':
            # Telegram labels .jpg photos image/jpg; normalize this JPEG alias.
            if getattr(event, 'media_types', []) == ['image/jpg']:
                event.media_types = ['image/jpeg']
            if (config['real_documents_enabled'] is not True or album
                    or getattr(event, 'media_types', []) not in (['image/jpeg'], ['image/png'])):
                raise ValueError('Production photo transport required')
            pages = production_pages(contents)
            if event.media_types != [pages[0][3]['mime']]:
                raise ValueError('Transport type mismatch')
        else:
            pages = ordered(contents, admitted)
        identity = {'platform': 'telegram', 'chat_id': numeric(source.chat_id, True),
                    'sender_id': numeric(sender), 'thread_id': str(getattr(source, 'thread_id', None) or ''),
                    'kind': 'album' if album else 'message',
                    'id': str(album or event.message_id)}
        if identity['id'] in ('', 'None') or len(identity['id']) > 256:
            raise ValueError('Missing identity')
        request_id = hashlib.sha256(encode(identity)).hexdigest()
        requests = runtime/'requests'
        requests.mkdir(mode=0o700, exist_ok=True)
        checked(requests, directory=True)
        folder = requests/request_id
        folder.mkdir(mode=0o700, exist_ok=True)
        checked(folder, directory=True)
        receipt = {'version': 1, 'mode': mode, 'request_id': request_id, 'identity': identity,
                   'account': config['account'], 'explicit_instruction': True,
                   'pages': [{'sha256': sha, **item, 'file': f'page-{index:03d}.' + ('png' if item['mime'] == 'image/png' else 'jpg')}
                             for index, sha, content, item in pages]}
        receipt_file = folder/'request.json'
        if receipt_file.exists() or receipt_file.is_symlink():
            if read_json(receipt_file) != receipt:
                raise ValueError('Changed receipt')
        else:
            for page, (_, _, content, _) in zip(receipt['pages'], pages):
                write_new(folder/page['file'], content)
            write_new(receipt_file, encode(receipt))
        paths = [str(folder/p['file']) for p in receipt['pages']]
        if [hashlib.sha256(read_bytes(p)).hexdigest() for p in paths] != [p['sha256'] for p in receipt['pages']]:
            raise ValueError('Changed copied bytes')
        event.media_urls = paths
        event.media_types = [p['mime'] for p in receipt['pages']]
        event.auto_skill = 'family-document-butler'
        result = {'action': 'rewrite', 'text': 'PILOT_REQUEST=' + request_id + '\n'
                + 'PILOT_WORKFLOW=' + str(Path(config['repository_root'])/'PILOT_SKILL.md') + '\n'
                + ('Реальный документ (production). ' if mode == 'production' else 'Синтетический Telegram-пилот. ') + 'Сначала вызови skill_view(name="family-document-butler") даже в существующей сессии; прочитай PILOT_SKILL.md из доверенного репозитория. '
                'Прочитай оригинальные страницы текущего сообщения нативным зрением. Не используй ожидаемые JSON или выдуманные поля. '
                'Сохрани извлечённые метаданные приватно (0600), затем запусти scripts/telegram_photo_finalize.py '
                '--request ' + request_id + ' --metadata <private-json-path>. Только status=verified разрешает сообщить об успехе. '
                'Никаких Calendar, почты, общих Drive-инструментов или иных облачных записей.'}
        staged = {'message_id': str(event.message_id), 'text_sha256': hashlib.sha256(result['text'].encode()).hexdigest()}
        staging = folder/'staged.json'
        if staging.exists():
            if read_json(staging) != staged:
                raise ValueError('Changed transport')
        else:
            write_new(staging, encode(staged))
        return result
    except Exception:
        event.media_urls = []
        event.media_types = []
        return {'action': 'rewrite', 'text': REJECT}


def post_admission(platform, source, message_id, text, session_key='', runtime=None, **kwargs):
    if text != REJECT and not text.startswith('PILOT_REQUEST='):
        return None
    runtime = Path(runtime) if runtime is not None else runtime_home()
    failure = {'action': 'handled', 'reply': REPLY}
    try:
        config = load_config(runtime)
        actor = source.get('actor') or {}
        if (config.get('enabled') is not True or getattr(platform, 'value', platform) != 'telegram'
                or numeric(source.get('chat_id'), True) != numeric(config['group_id'], True)):
            return None
        if text == REJECT:
            return failure
        request_id = text.split()[0].removeprefix('PILOT_REQUEST=')
        if not HEX.fullmatch(request_id) or not session_key:
            return failure
        folder = runtime/'requests'/request_id
        checked(folder, directory=True)
        receipt = read_json(folder/'request.json')
        staged = read_json(folder/'staged.json')
        sender = receipt['identity']['sender_id']
        if (not authorized(platform, source.get('chat_id'), sender, config)
                or receipt['identity']['chat_id'] != str(source['chat_id'])
                or receipt['identity'].get('thread_id', '') != str(source.get('thread_id') or '')
                or staged != {'message_id': str(message_id), 'text_sha256': hashlib.sha256(text.encode()).hexdigest()}):
            return failure
        admission = {'session_key': session_key, 'platform': 'telegram', 'chat_id': str(source['chat_id']),
                     'sender_id': str(sender), 'message_id': str(message_id), 'source_actor': actor,
                     'request_sha256': hashlib.sha256(encode(receipt)).hexdigest(), **staged}
        path = folder/'admission.json'
        if path.exists():
            if read_json(path) != admission:
                return failure
        else:
            write_new(path, encode(admission))
        return None
    except Exception:
        return failure
