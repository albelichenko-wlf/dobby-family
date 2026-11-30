#!/usr/bin/env python3
"""Private interactive authorization. Never run this through agent tool logs."""
import argparse
import getpass
import warnings
import json
import logging
import os
from pathlib import Path
import sys
import re
import secrets
from urllib.parse import parse_qsl, urlsplit
from settings import load_settings


class ManualRedirect:
    """One in-memory authorization attempt; never persist callback material."""

    def __init__(self, flow, state):
        redirect = flow.redirect_uri
        if (not re.fullmatch(r'http://127\.0\.0\.1:[1-9][0-9]{0,4}/', redirect)
                or not 1 <= urlsplit(redirect).port <= 65535):
            raise ValueError('Invalid loopback redirect URI.')
        self.flow = flow
        self.state = state
        self.redirect_uri = redirect
        self.used = False

    def complete(self, callback):
        if self.used:
            raise ValueError('Authorization attempt already consumed; start again.')
        # Burn the attempt before validation/network I/O, including timeouts.
        self.used = True
        if self.flow.redirect_uri != self.redirect_uri:
            raise ValueError('Redirect URI changed.')
        # Compare the raw base, not a normalized URL: no aliases/userinfo/path
        # changes, fragments (even empty), controls or malformed percent escapes.
        if (not isinstance(callback, str) or '#' in callback
                or any(ord(c) <= 32 or ord(c) >= 127 for c in callback)
                or re.search(r'%(?![0-9A-Fa-f]{2})', callback)
                or callback.partition('?')[0] != self.flow.redirect_uri):
            raise ValueError('Invalid authorization callback.')
        pairs = parse_qsl(urlsplit(callback).query, keep_blank_values=True,
                          strict_parsing=True, errors='strict', max_num_fields=32)
        params = dict(pairs)
        if (len(params) != len(pairs) or 'error' in params
                or not params.get('state') or not params.get('code', '').strip()
                or any(not key or any(ord(c) < 32 or ord(c) == 127 for c in key + value)
                       for key, value in pairs)
                or not secrets.compare_digest(params['state'].encode(), self.state.encode())):
            raise ValueError('Invalid authorization callback.')
        self.flow.fetch_token(code=params['code'])
        return self.flow.credentials

SCOPES = ['https://www.googleapis.com/auth/drive.file']


def run_manual_redirect(flow, port, account):
    """Desktop loopback consent without a listener/tunnel; private TTY only."""
    if not all(stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr)):
        raise ValueError('Use a private interactive terminal.')
    logging.disable(logging.CRITICAL)
    flow.redirect_uri = f'http://127.0.0.1:{port}/'
    url, state = flow.authorization_url(
        login_hint=account, prompt='consent', access_type='offline',
        include_granted_scopes='false')
    pending = ManualRedirect(flow, state)
    print(f'Open privately in your browser:\n{url}')
    # getpass otherwise warns then falls back to ECHOING input. Fail first.
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        callback = getpass.getpass('Paste the complete redirected URL (hidden): ')
    # State was checked above the SDK: passing code avoids rewriting the HTTP
    # callback to HTTPS. OAuth2Session uses flow.redirect_uri in the token POST.
    return pending.complete(callback)


def validate_client(payload, hermes_home):
    installed = payload.get('installed', {})
    if not installed.get('client_id'):
        raise ValueError('A separate Desktop OAuth client JSON is required.')
    calendar = hermes_home / 'google_client_secret.json'
    if calendar.exists():
        old = json.loads(calendar.read_text())
        old_id = (old.get('installed') or old.get('web') or {}).get('client_id')
        if installed['client_id'] == old_id:
            raise ValueError('Refusing to reuse the Calendar OAuth client.')


def save_new_private(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client-secret', required=True, type=Path)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--manual-redirect', action='store_true',
                        help='Paste the full loopback redirect at a hidden private-TTY prompt; no tunnel.')
    args = parser.parse_args()
    if (not sys.stdin.isatty() or not sys.stdout.isatty()
            or (args.manual_redirect and not sys.stderr.isatty())):
        parser.error('Use a private interactive terminal, not chat or an agent tool.')
    settings = load_settings()
    logging.disable(logging.CRITICAL)
    os.umask(0o077)
    home = Path(os.environ.get('HERMES_HOME', str(Path.home() / '.hermes'))).resolve()
    target = home / 'document-butler'
    if target.is_symlink():
        raise ValueError('Refusing symlinked credential directory.')
    target.mkdir(mode=0o700, exist_ok=True)
    if target.stat().st_mode & 0o077:
        raise ValueError('Credential directory must have mode 0700.')
    token = target / 'token.json'
    if token.exists() or token.is_symlink():
        raise ValueError('Butler token already exists; refusing to overwrite it.')
    payload = json.loads(args.client_secret.expanduser().read_text())
    validate_client(payload, home)
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    flow = InstalledAppFlow.from_client_config(payload, SCOPES, autogenerate_code_verifier=True)
    if args.manual_redirect:
        credentials = run_manual_redirect(flow, args.port, settings.account)
    else:
        credentials = flow.run_local_server(
            host='127.0.0.1', port=args.port, open_browser=False,
            authorization_prompt_message='Open privately in your browser:\n{url}',
            success_message='Authorization received. Return to your private terminal.',
            timeout_seconds=300, login_hint=settings.account, prompt='consent',
            access_type='offline', include_granted_scopes='false')
    granted = credentials.granted_scopes or credentials.scopes
    if set(granted or []) != set(SCOPES) or not credentials.refresh_token:
        raise ValueError('Unexpected scopes or missing refresh token; nothing saved.')
    drive = build('drive', 'v3', credentials=credentials, cache_discovery=False)
    user = drive.about().get(fields='user(emailAddress)').execute()
    if user.get('user', {}).get('emailAddress', '') != settings.account:
        raise ValueError('Wrong Google account; nothing saved.')
    save_new_private(token, credentials.to_json())
    print('Butler account verified; isolated token saved. Calendar untouched.')


if __name__ == '__main__':
    try:
        main()
    except Exception:
        print('Authorization failed; credentials and callback details withheld. Check the separate client, account, enabled APIs and local tunnel.', file=sys.stderr)
        sys.exit(1)
