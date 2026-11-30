#!/usr/bin/env python3
"""Private-terminal Inbox authorization. Never run consent in agent tools or chat."""
import argparse
import logging
import os
from pathlib import Path
import stat
import sys

# Reuse proven strict callback/state/hidden-TTY validation, never its main,
# SCOPES, token routing or mutable globals.
from authorize import ManualRedirect, run_manual_redirect
from inbox_gmail import (InboxAuthError, private_parent, read_private_json,
                         protected_client_paths, credential_paths, SCOPES,
                         require_account, validate_credentials, GmailReadonly)


def authorize_inbox(expected_account, port=8765):
    expected_account = require_account(expected_account)
    if (not all(s.isatty() for s in (sys.stdin, sys.stdout, sys.stderr))
            or type(port) is not int or not 1 <= port <= 65535):
        raise InboxAuthError('authorization: private TTY and valid loopback port required')
    previous_logging = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        client_path, token_path = credential_paths()
        payload = read_private_json(client_path)
        validate_inbox_client(payload)
        prepare_token_target(token_path)
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
        flow = InstalledAppFlow.from_client_config(payload, list(SCOPES), autogenerate_code_verifier=True)
        credentials = run_manual_redirect(flow, port, expected_account)
        validate_credentials(credentials)
        service = build('gmail', 'v1', credentials=credentials, cache_discovery=False)
        GmailReadonly(service, expected_account).account()
        save_token(token_path, credentials.to_json())
    except InboxAuthError:
        raise
    except Exception:
        raise InboxAuthError('authorization: failed; private details withheld') from None
    finally:
        logging.disable(previous_logging)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        'Set DOBBY_INBOX_ACCOUNT using a hidden read in your private terminal. '
        'Inbox client: ~/.config/dobby/family-inbox/oauth-client.json; '
        'protected client IDs are compared read-only. '
        '~/.hermes/family-inbox/token.json is exclusively created. '
        'Never paste callbacks, tokens or credentials into chat. See INBOX_AUTHORIZATION.md.'))
    parser.add_argument('--manual-redirect', action='store_true', required=True,
                        help='Required: hidden complete loopback callback prompt; no listener or tunnel.')
    parser.add_argument('--port', type=int, default=8765, help='Loopback redirect port (default: 8765).')
    args = parser.parse_args(argv)
    try:
        authorize_inbox(os.environ.get('DOBBY_INBOX_ACCOUNT'), args.port)
    except InboxAuthError as error:
        print(str(error), file=sys.stderr)
        return 1
    print('Inbox account verified; isolated readonly token saved.')
    return 0


def validate_inbox_client(payload, home=None):
    installed = payload.get('installed')
    if (not isinstance(installed, dict) or 'web' in payload
            or not isinstance(installed.get('client_id'), str) or not installed['client_id']
            or not isinstance(installed.get('client_secret'), str) or not installed['client_secret']
            or installed.get('auth_uri') not in (
                'https://accounts.google.com/o/oauth2/auth',
                'https://accounts.google.com/o/oauth2/v2/auth')
            or installed.get('token_uri') != 'https://oauth2.googleapis.com/token'):
        raise InboxAuthError('client: separate Google Desktop client required')
    for path in protected_client_paths(home):
        if path.exists() or path.is_symlink():
            old = read_private_json(path)
            old_id = (old.get('installed') or old.get('web') or old).get('client_id')
            if not old_id or old_id == installed['client_id']:
                raise InboxAuthError('client: protected client separation failed')
    return installed


def prepare_token_target(path):
    path = Path(path)
    # Create only the isolated leaf; its private parent must already exist.
    with private_parent(path.parent) as ancestor:
        try:
            os.mkdir(path.parent.name, 0o700, dir_fd=ancestor)
        except FileExistsError:
            pass
    with private_parent(path) as parent:
        info = os.fstat(parent)
        if stat.S_IMODE(info.st_mode) != 0o700 or info.st_uid != os.getuid():
            raise InboxAuthError('storage: token directory must be owned mode 0700')
        try:
            os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            return
        raise InboxAuthError('storage: token already exists; refusing overwrite')


def save_token(path, text):
    prepare_token_target(path)
    try:
        with private_parent(path) as parent:
            info = os.fstat(parent)
            if stat.S_IMODE(info.st_mode) != 0o700 or info.st_uid != os.getuid():
                raise InboxAuthError('storage: token directory must be owned mode 0700')
            fd = os.open(Path(path).name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=parent)
            with os.fdopen(fd, 'w') as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(text)
                stream.flush()
                os.fsync(stream.fileno())
    except OSError:
        raise InboxAuthError('storage: exclusive token save failed') from None


if __name__ == '__main__':
    sys.exit(main())
