"""Isolated Gmail readonly access; Google SDK imports are deliberately lazy."""
import json
import os
from pathlib import Path
import re
import stat
from contextlib import contextmanager


def credential_paths(home=None):
    home = Path.home() if home is None else Path(home)
    return (home / '.config/dobby/family-inbox/oauth-client.json',
            home / '.hermes/family-inbox/token.json')


def protected_client_paths(home=None):
    home = Path.home() if home is None else Path(home)
    return tuple(home / p for p in (
        '.config/dobby/document-butler/oauth-client.json',
        '.hermes/document-butler-client.json',
        '.hermes/google_client_secret.json',
        '.hermes/document-butler/token.json',
        '.hermes/google_token.json'))


@contextmanager
def private_parent(path):
    """Open every ancestor without following symlinks; anchor subsequent I/O."""
    path = Path(path).absolute()
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for component in path.parts[1:-1]:
            if component in ('.', '..'):
                raise InboxAuthError('storage: unsafe path')
            child = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    except (OSError, ValueError):
        raise InboxAuthError('storage: inaccessible or unsafe path') from None
    finally:
        os.close(fd)


def read_private_json(path):
    try:
        with private_parent(path) as parent:
            fd = os.open(Path(path).name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            with os.fdopen(fd, 'r') as stream:
                info = os.fstat(stream.fileno())
                if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077
                        or info.st_uid != os.getuid() or info.st_nlink != 1
                        or info.st_size > 65536):
                    raise InboxAuthError('storage: private regular file required')
                payload = json.loads(stream.read(65537))
                if not isinstance(payload, dict):
                    raise InboxAuthError('storage: invalid credential format')
                return payload
    except (OSError, ValueError, TypeError):
        raise InboxAuthError('storage: inaccessible or invalid private file') from None

SCOPES = ('https://www.googleapis.com/auth/gmail.readonly',)


def load_readonly_credentials(token):
    from google.oauth2.credentials import Credentials

    class ReadonlyCredentials(Credentials):
        def refresh(self, request):
            try:
                super().refresh(request)
                validate_credentials(self)
            except Exception:
                self.token = None
                raise InboxAuthError('refresh: failed or unexpected grant') from None

    return ReadonlyCredentials.from_authorized_user_info(token)


def build_gmail_client(expected_account):
    """Read only the isolated token, verify identity; never persist refreshes."""
    expected_account = require_account(expected_account)
    try:
        from inbox_authorize import validate_inbox_client
        client_path, token_path = credential_paths()
        installed = validate_inbox_client(read_private_json(client_path))
        with private_parent(token_path) as parent:
            info = os.fstat(parent)
            if stat.S_IMODE(info.st_mode) != 0o700 or info.st_uid != os.getuid():
                raise InboxAuthError('storage: token directory must be owned mode 0700')
        token = read_private_json(token_path)
        if (not isinstance(token.get('scopes'), list) or set(token['scopes']) != set(SCOPES)
                or ('granted_scopes' in token and set(token['granted_scopes'] or []) != set(SCOPES))
                or token.get('client_id') != installed['client_id']
                or token.get('client_secret') != installed['client_secret']
                or token.get('token_uri') != 'https://oauth2.googleapis.com/token'):
            raise InboxAuthError('token: isolated exact-scope client required')
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        credentials = load_readonly_credentials(token)
        validate_credentials(credentials)
        if not credentials.valid:
            credentials.refresh(Request())
            validate_credentials(credentials)
        service = build('gmail', 'v1', credentials=credentials, cache_discovery=False)
        adapter = GmailReadonly(service, expected_account)
        adapter.account()
        return adapter
    except InboxAuthError:
        raise
    except Exception:
        raise InboxAuthError('client: initialization failed') from None


def bounded_text(value, limit, stage):
    if (not isinstance(value, str) or not 1 <= len(value) <= limit
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise InboxAuthError(stage + ': invalid input or response')
    return value


def validate_message_id(value):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', bounded_text(value, 128, 'message')):
        raise InboxAuthError('message: invalid identifier')
    return value


class GmailReadonly:
    """Only getProfile, messages.list and messages.get; never mail mutations."""

    def __init__(self, service, expected_account):
        self._service = service
        self._expected_account = require_account(expected_account)

    def account(self):
        try:
            result = self._service.users().getProfile(userId='me', fields='emailAddress').execute()
            if result.get('emailAddress') != self._expected_account:
                raise InboxAuthError('account: authenticated identity mismatch')
            return self._expected_account
        except InboxAuthError:
            raise
        except Exception:
            raise InboxAuthError('profile: request failed') from None

    def list_messages(self, query, page_token=None, max_results=50):
        bounded_text(query, 4096, 'query')
        if type(max_results) is not int or not 1 <= max_results <= 500:
            raise InboxAuthError('list: invalid page size')
        kwargs = dict(userId='me', q=query, maxResults=max_results,
                      fields='messages(id),nextPageToken', includeSpamTrash=False)
        if page_token is not None:
            kwargs['pageToken'] = bounded_text(page_token, 4096, 'pagination')
        try:
            result = self._service.users().messages().list(**kwargs).execute()
            messages = result.get('messages', [])
            if not isinstance(messages, list) or len(messages) > max_results:
                raise InboxAuthError('list: invalid response')
            parsed = {'messages': [{'id': validate_message_id(row['id'])} for row in messages]}
            if 'nextPageToken' in result:
                parsed['nextPageToken'] = bounded_text(result['nextPageToken'], 4096, 'pagination')
            return parsed
        except InboxAuthError:
            raise
        except Exception:
            raise InboxAuthError('list: request or response failed') from None

    def get_raw(self, message_id):
        identifier = validate_message_id(message_id)
        try:
            result = self._service.users().messages().get(
                userId='me', id=identifier, format='raw', fields='id,raw,internalDate').execute()
            raw = bounded_text(result['raw'], 70_000_000, 'raw')
            date = result['internalDate']
            if (result['id'] != identifier or not re.fullmatch(r'[A-Za-z0-9_-]+={0,2}', raw)
                    or len(raw.rstrip('=')) % 4 == 1
                    or ('=' in raw and len(raw) % 4 != 0)
                    or not re.fullmatch(r'[0-9]{1,16}', str(date))):
                raise InboxAuthError('raw: invalid response')
            return {'id': identifier, 'raw': raw, 'internalDate': int(date)}
        except InboxAuthError:
            raise
        except Exception:
            raise InboxAuthError('raw: request or response failed') from None


class InboxAuthError(ValueError):
    """Safe stage-only failure; never include provider bodies or identifiers."""


def require_account(account):
    if (not isinstance(account, str)
            or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", account)
            or account.rpartition('@')[2].lower() in {'example.com', 'example.org', 'example.net'}
            or account.lower().endswith(('.invalid', '.example', '.test', '.localhost'))):
        raise InboxAuthError('account: explicit private account required')
    return account


def validate_credentials(credentials):
    requested = credentials.scopes
    granted = credentials.granted_scopes
    if (set(requested or []) != set(SCOPES)
            or (granted is not None and set(granted) != set(SCOPES))
            or not credentials.refresh_token):
        raise InboxAuthError('scopes: exact readonly grant and refresh token required')
