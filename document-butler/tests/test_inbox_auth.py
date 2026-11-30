"""Offline isolated Gmail authorization tests; only synthetic credentials."""
import importlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))


class InboxAuthTests(unittest.TestCase):
    def test_exact_scopes_and_explicit_account(self):
        self.assertIsNotNone(importlib.util.find_spec('inbox_gmail'), 'Inbox adapter missing')
        import inbox_gmail as g
        self.assertEqual(g.require_account('owner@gmail.com'), 'owner@gmail.com')
        for account in (None, '', 'x', 'a@example.com', 'a@gmail.com\n'):
            with self.assertRaises(g.InboxAuthError):
                g.require_account(account)
        good = SimpleNamespace(scopes=list(g.SCOPES), granted_scopes=None, refresh_token='synthetic')
        g.validate_credentials(good)
        for requested, granted in (([], None), (list(g.SCOPES)+['extra'], None), (g.SCOPES, []), (g.SCOPES, ['extra']), (g.SCOPES, list(g.SCOPES)+['extra'])):
            with self.assertRaises(g.InboxAuthError):
                g.validate_credentials(SimpleNamespace(scopes=requested, granted_scopes=granted, refresh_token='synthetic'))

    def test_independent_client_and_private_storage(self):
        self.assertIsNotNone(importlib.util.find_spec('inbox_authorize'), 'Inbox authorizer missing')
        import inbox_authorize as a
        import inbox_gmail as g
        payload = {'installed': {'client_id': 'inbox', 'client_secret': 'synthetic',
                   'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
                   'token_uri': 'https://oauth2.googleapis.com/token',
                   'redirect_uris': ['http://localhost']}}
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            refs = g.protected_client_paths(home)
            self.assertIn(home / '.config/dobby/document-butler/oauth-client.json', refs)
            self.assertIn(home / '.hermes/google_client_secret.json', refs)
            a.validate_inbox_client(payload, home)
            refs[0].parent.mkdir(parents=True, exist_ok=True)
            refs[0].write_text(json.dumps({'installed': {'client_id': 'inbox'}}))
            refs[0].chmod(0o600)
            with self.assertRaises(g.InboxAuthError):
                a.validate_inbox_client(payload, home)
            refs[0].write_text(json.dumps({'installed': {'client_id': 'butler'}}))
            a.validate_inbox_client(payload, home)
            for change in ({'auth_uri': 'https://evil.invalid'}, {'token_uri': 'https://evil.invalid'}, {'client_id': ''}):
                with self.assertRaises(g.InboxAuthError):
                    a.validate_inbox_client({'installed': dict(payload['installed'], **change)}, home)
            token = home / '.hermes/family-inbox/token.json'
            token.parent.parent.mkdir(mode=0o700)
            a.prepare_token_target(token)
            self.assertEqual(token.parent.stat().st_mode & 0o777, 0o700)
            a.save_token(token, '{"synthetic":true}')
            self.assertEqual(token.stat().st_mode & 0o777, 0o600)
            self.assertEqual(g.read_private_json(token), {'synthetic': True})
            with self.assertRaises(g.InboxAuthError):
                a.prepare_token_target(token)
            with self.assertRaises(g.InboxAuthError):
                a.save_token(token, 'overwrite')
            token.unlink()
            token.symlink_to(refs[0])
            with self.assertRaises(g.InboxAuthError):
                g.read_private_json(token)
            with self.assertRaises(g.InboxAuthError):
                a.prepare_token_target(token)
            alias = home / 'alias'
            alias.symlink_to(token.parent, target_is_directory=True)
            with self.assertRaises(g.InboxAuthError):
                g.read_private_json(alias / 'token.json')

    def test_readonly_adapter_pagination_raw_and_safe_errors(self):
        import inbox_gmail as g
        self.assertTrue(hasattr(g, 'GmailReadonly'), 'Readonly adapter missing')
        service = Mock()
        users = service.users.return_value
        users.getProfile.return_value.execute.return_value = {'emailAddress': 'owner@gmail.com'}
        api = g.GmailReadonly(service, 'owner@gmail.com')
        self.assertEqual(api.account(), 'owner@gmail.com')
        users.getProfile.assert_called_with(userId='me', fields='emailAddress')
        users.messages.return_value.list.return_value.execute.side_effect = [
            {'messages': [{'id': 'abc', 'threadId': 'ignored'}], 'nextPageToken': 'next'}, {}]
        self.assertEqual(api.list_messages('has:attachment'), {'messages': [{'id': 'abc'}], 'nextPageToken': 'next'})
        self.assertEqual(api.list_messages('has:attachment', 'next'), {'messages': []})
        users.messages.return_value.list.assert_called_with(userId='me', q='has:attachment', pageToken='next', maxResults=50, fields='messages(id),nextPageToken', includeSpamTrash=False)
        users.messages.return_value.get.return_value.execute.return_value = {'id': 'abc', 'raw': 'aGVsbG8', 'internalDate': '123'}
        self.assertEqual(api.get_raw('abc'), {'id': 'abc', 'raw': 'aGVsbG8', 'internalDate': 123})
        users.messages.return_value.get.assert_called_with(userId='me', id='abc', format='raw', fields='id,raw,internalDate')
        for value in ('../evil', '', 'x'*129):
            with self.assertRaises(g.InboxAuthError): api.get_raw(value)
        for query in ('', 'x'*4097, 'bad\nquery'):
            with self.assertRaises(g.InboxAuthError): api.list_messages(query)
        for size in (0, 501, True):
            with self.assertRaises(g.InboxAuthError): api.list_messages('a', max_results=size)
        users.getProfile.return_value.execute.return_value = {'emailAddress': 'other@gmail.com'}
        with self.assertRaises(g.InboxAuthError): api.account()
        users.messages.return_value.get.return_value.execute.side_effect = RuntimeError('SECRET provider body')
        with self.assertRaises(g.InboxAuthError) as caught: api.get_raw('abc')
        self.assertNotIn('SECRET', str(caught.exception))
        self.assertTrue(caught.exception.__suppress_context__)

    def test_authorize_private_flow_pkce_account_before_save(self):
        import inbox_authorize as a
        import inbox_gmail as g
        import authorize as original
        self.assertTrue(hasattr(a, 'authorize_inbox'), 'Private authorization missing')
        self.assertIs(a.run_manual_redirect, original.run_manual_redirect)
        self.assertEqual(original.SCOPES, ['https://www.googleapis.com/auth/drive.file'])
        credentials = SimpleNamespace(scopes=g.SCOPES, granted_scopes=g.SCOPES,
                                      refresh_token='fake', to_json=lambda: '{}')
        payload = {'installed': {'client_id': 'inbox', 'client_secret': 'fake',
                   'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
                   'token_uri': 'https://oauth2.googleapis.com/token'}}
        with patch.object(a, 'read_private_json', return_value=payload), \
             patch.object(a, 'validate_inbox_client'), patch.object(a, 'prepare_token_target'), \
             patch.object(a, 'save_token') as save, patch.object(a, 'run_manual_redirect', return_value=credentials), \
             patch('google_auth_oauthlib.flow.InstalledAppFlow.from_client_config') as factory, \
             patch('googleapiclient.discovery.build') as build, \
             patch.object(a.sys.stdin, 'isatty', return_value=True), \
             patch.object(a.sys.stdout, 'isatty', return_value=True), \
             patch.object(a.sys.stderr, 'isatty', return_value=True):
            build.return_value.users.return_value.getProfile.return_value.execute.return_value = {'emailAddress': 'wrong@gmail.com'}
            with self.assertRaises(g.InboxAuthError): a.authorize_inbox('owner@gmail.com')
            save.assert_not_called()
            build.return_value.users.return_value.getProfile.return_value.execute.return_value = {'emailAddress': 'owner@gmail.com'}
            a.authorize_inbox('owner@gmail.com')
            factory.assert_called_with(payload, list(g.SCOPES), autogenerate_code_verifier=True)
            save.assert_called_once_with(g.credential_paths()[1], '{}')
            build.assert_called_with('gmail', 'v1', credentials=credentials, cache_discovery=False)
        with self.assertRaises(g.InboxAuthError): a.authorize_inbox('owner@gmail.com')

    def test_builder_isolated_token_no_writes(self):
        import inbox_gmail as g
        self.assertTrue(hasattr(g, 'build_gmail_client'), 'Builder missing')
        payload = {'installed': {'client_id': 'inbox', 'client_secret': 'fake',
                   'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
                   'token_uri': 'https://oauth2.googleapis.com/token'}}
        token = {'client_id': 'inbox', 'client_secret': 'fake', 'token': 'fake',
                 'refresh_token': 'fake', 'scopes': list(g.SCOPES), 'token_uri': 'https://oauth2.googleapis.com/token'}
        credentials = SimpleNamespace(scopes=g.SCOPES, granted_scopes=None, refresh_token='fake', valid=True)
        with tempfile.TemporaryDirectory() as tmp, patch.object(g.Path, 'home', return_value=Path(tmp)):
            client_path, token_path = g.credential_paths()
            for path, data in ((client_path, payload), (token_path, token)):
                path.parent.mkdir(parents=True, mode=0o700)
                path.write_text(json.dumps(data))
                path.chmod(0o600)
            original = token_path.read_bytes()
            with patch('google.oauth2.credentials.Credentials.from_authorized_user_info', return_value=credentials) as load, \
                 patch('googleapiclient.discovery.build') as build:
                build.return_value.users.return_value.getProfile.return_value.execute.return_value = {'emailAddress': 'owner@gmail.com'}
                api = g.build_gmail_client('owner@gmail.com')
                self.assertEqual(api.account(), 'owner@gmail.com')
                self.assertEqual(token_path.read_bytes(), original)
                self.assertEqual(load.call_args.args[0], token)
                token['scopes'].append('extra')
                token_path.write_text(json.dumps(token))
                with self.assertRaises(g.InboxAuthError): g.build_gmail_client('owner@gmail.com')
                token['scopes'] = list(g.SCOPES)
                token['client_id'] = 'butler'
                token_path.write_text(json.dumps(token))
                with self.assertRaises(g.InboxAuthError): g.build_gmail_client('owner@gmail.com')
                token_path.unlink()
                with self.assertRaises(g.InboxAuthError): g.build_gmail_client('owner@gmail.com')
                self.assertFalse(token_path.exists())
                with self.assertRaises(g.InboxAuthError): g.build_gmail_client('')

    def test_refresh_always_rejects_expanded_grants(self):
        import inbox_gmail as g
        self.assertTrue(hasattr(g, 'load_readonly_credentials'), 'Guarded refresh missing')
        from google.oauth2.credentials import Credentials
        token = {'client_id': 'inbox', 'client_secret': 'fake', 'refresh_token': 'fake',
                 'scopes': list(g.SCOPES), 'token_uri': 'https://oauth2.googleapis.com/token'}
        credentials = g.load_readonly_credentials(token)
        def expanded(self, request):
            self._granted_scopes = list(g.SCOPES) + ['extra']
        with patch.object(Credentials, 'refresh', expanded):
            with self.assertRaises(g.InboxAuthError): credentials.refresh(Mock())

    def test_actual_callback_helpers_reject_unsafe_urls_and_replay(self):
        import inbox_authorize as a
        from authorize import ManualRedirect
        self.assertIs(a.ManualRedirect, ManualRedirect)
        good = 'http://127.0.0.1:8765/?state=synthetic&code=fake'
        bad = [good.replace('synthetic', 'wrong'), good.replace('127.0.0.1', 'localhost'),
               good + '#', good + '&code=duplicate', good + '&error=denied',
               good + '&bad=%QQ', good + '&bad=%00', good + '\n', good.replace('code=fake', 'code=')]
        for callback in bad:
            flow = Mock(redirect_uri='http://127.0.0.1:8765/')
            attempt = a.ManualRedirect(flow, 'synthetic')
            with self.assertRaises(ValueError): attempt.complete(callback)
            flow.fetch_token.assert_not_called()
            with self.assertRaises(ValueError): attempt.complete(good)
        flow = Mock(redirect_uri='http://127.0.0.1:8765/')
        attempt = a.ManualRedirect(flow, 'synthetic')
        self.assertIs(attempt.complete(good), flow.credentials)
        flow.fetch_token.assert_called_once_with(code='fake')
        with self.assertRaises(ValueError): attempt.complete(good)

    def test_real_sdk_pkce_exchange_offline(self):
        import base64
        import hashlib
        from urllib.parse import parse_qs, urlsplit
        from google_auth_oauthlib.flow import InstalledAppFlow
        import requests
        import inbox_authorize as a
        import inbox_gmail as g
        payload = {'installed': {'client_id': 'synthetic', 'client_secret': 'fake',
                   'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
                   'token_uri': 'https://oauth2.googleapis.com/token'}}
        flow = InstalledAppFlow.from_client_config(payload, list(g.SCOPES), autogenerate_code_verifier=True)
        flow.redirect_uri = 'http://127.0.0.1:8765/'
        url, state = flow.authorization_url(access_type='offline', include_granted_scopes='false')
        query = parse_qs(urlsplit(url).query)
        self.assertEqual(query['scope'], list(g.SCOPES))
        self.assertEqual(query['code_challenge_method'], ['S256'])
        challenge = base64.urlsafe_b64encode(hashlib.sha256(flow.code_verifier.encode()).digest()).decode().rstrip('=')
        self.assertEqual(query['code_challenge'], [challenge])
        response = requests.Response()
        response.status_code = 200
        response.request = requests.Request('POST', 'https://oauth2.googleapis.com/token').prepare()
        response._content = json.dumps({'access_token': 'fake', 'refresh_token': 'fake',
                                        'token_type': 'Bearer', 'expires_in': 3600,
                                        'scope': g.SCOPES[0]}).encode()
        with patch('requests.sessions.Session.request', return_value=response) as request:
            creds = a.ManualRedirect(flow, state).complete(flow.redirect_uri + '?state=' + state + '&code=fake')
        g.validate_credentials(creds)
        data = request.call_args.kwargs['data']
        if not isinstance(data, dict): data = dict(data)
        self.assertEqual(data['code_verifier'], flow.code_verifier)
        self.assertEqual(data['redirect_uri'], flow.redirect_uri)
        self.assertEqual(data['code'], 'fake')

    def test_hidden_input_fallback_fails_closed(self):
        import authorize as original
        import getpass
        import warnings
        import logging
        flow = Mock()
        flow.authorization_url.return_value = ('https://accounts.google.com/synthetic', 'state')
        def fallback(prompt):
            warnings.warn('synthetic no tty', getpass.GetPassWarning)
            return 'MUST NOT BE USED'
        previous = logging.root.manager.disable
        try:
            with patch.object(original.sys.stdin, 'isatty', return_value=True), \
                 patch.object(original.sys.stdout, 'isatty', return_value=True), \
                 patch.object(original.sys.stderr, 'isatty', return_value=True), \
                 patch.object(original.getpass, 'getpass', side_effect=fallback), patch('builtins.print'):
                with self.assertRaises(getpass.GetPassWarning): original.run_manual_redirect(flow, 8765, 'owner@gmail.com')
                flow.fetch_token.assert_not_called()
        finally:
            logging.disable(previous)

    def test_raw_rejects_invalid_base64url(self):
        import inbox_gmail as g
        service = Mock()
        api = g.GmailReadonly(service, 'owner@gmail.com')
        for raw in ('a', 'a===', 'a+aa', '===='):
            service.users.return_value.messages.return_value.get.return_value.execute.return_value = {
                'id': 'abc', 'raw': raw, 'internalDate': '123'}
            with self.assertRaises(g.InboxAuthError): api.get_raw('abc')

    def test_save_checks_opened_directory_mode(self):
        import inbox_authorize as a
        import inbox_gmail as g
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'token.json'
            target.parent.chmod(0o755)
            with patch.object(a, 'prepare_token_target'):
                with self.assertRaises(g.InboxAuthError): a.save_token(target, '{}')
            self.assertFalse(target.exists())


if __name__ == '__main__':
    unittest.main()
