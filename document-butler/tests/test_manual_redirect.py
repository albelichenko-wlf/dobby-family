"""Offline manual-loopback tests; all OAuth material is synthetic."""
import pathlib
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'scripts'))
import authorize

REDIRECT = 'http://127.0.0.1:8765/'
CALLBACK = REDIRECT + '?state=synthetic-state&code=synthetic-code'


class ManualRedirectTests(unittest.TestCase):
    def test_success_exchanges_only_code_using_exact_redirect(self):
        self.assertTrue(hasattr(authorize, 'ManualRedirect'), 'manual flow missing')
        flow = Mock(redirect_uri=REDIRECT)
        pending = authorize.ManualRedirect(flow, 'synthetic-state')
        self.assertIs(pending.complete(CALLBACK), flow.credentials)
        flow.fetch_token.assert_called_once_with(code='synthetic-code')
        self.assertEqual(flow.redirect_uri, REDIRECT)

    def test_callback_validation_rejects_invalid_without_exchange(self):
        bad = [
            CALLBACK.replace('synthetic-state', 'wrong'),
            CALLBACK.replace('synthetic-state', 'synthetic-state%20'),
            CALLBACK.replace('synthetic-state', '%FF'),
            REDIRECT + '?code=synthetic-code',
            REDIRECT + '?state=synthetic-state',
            REDIRECT + '?state=synthetic-state&code=',
            REDIRECT + '?state=synthetic-state&code=%20',
            CALLBACK + '&error=access_denied',
            CALLBACK + '&code=other', CALLBACK + '&%73tate=other',
            CALLBACK + '&scope=a&scope=b', CALLBACK + '&broken',
            CALLBACK + '&extra=%ZZ', CALLBACK + '&extra=%FF',
            CALLBACK + '#fragment', CALLBACK + '#',
            ' ' + CALLBACK, CALLBACK + '\n',
            CALLBACK.replace('code=synthetic-code', 'code=abc%0A'),
            CALLBACK.replace('127.0.0.1', 'localhost'),
            CALLBACK.replace('127.0.0.1', '127.0.0.1.evil.invalid'),
            CALLBACK.replace('127.0.0.1', 'user@127.0.0.1'),
            CALLBACK.replace('http:', 'https:'),
            CALLBACK.replace('8765', '8766'),
            CALLBACK.replace('8765', '08765'),
            CALLBACK.replace('/?', '/other?'),
            CALLBACK.replace('/?', '?'), 'not-a-url',
        ]
        for callback in bad:
            with self.subTest(callback=callback):
                flow = Mock(redirect_uri=REDIRECT)
                with self.assertRaises(ValueError):
                    authorize.ManualRedirect(flow, 'synthetic-state').complete(callback)
                flow.fetch_token.assert_not_called()

    def test_attempt_is_consumed_after_success_invalid_or_uncertain_exchange(self):
        for outcome in ('success', 'invalid', 'uncertain'):
            with self.subTest(outcome=outcome):
                flow = Mock(redirect_uri=REDIRECT)
                pending = authorize.ManualRedirect(flow, 'synthetic-state')
                if outcome == 'uncertain':
                    flow.fetch_token.side_effect = TimeoutError('synthetic timeout')
                if outcome == 'success':
                    pending.complete(CALLBACK)
                else:
                    with self.assertRaises((ValueError, TimeoutError)):
                        pending.complete('invalid' if outcome == 'invalid' else CALLBACK)
                flow.fetch_token.reset_mock(side_effect=True)
                with self.assertRaises(ValueError):
                    pending.complete(CALLBACK)
                flow.fetch_token.assert_not_called()

    def test_redirect_cannot_change_after_authorization(self):
        flow = Mock(redirect_uri=REDIRECT)
        pending = authorize.ManualRedirect(flow, 'synthetic-state')
        flow.redirect_uri = REDIRECT.replace('8765', '9876')
        with self.assertRaises(ValueError):
            pending.complete(CALLBACK.replace('8765', '9876'))
        flow.fetch_token.assert_not_called()

    def test_only_canonical_loopback_redirect_can_be_configured(self):
        for redirect in ('https://127.0.0.1:8765/', 'http://evil.invalid:8765/',
                         'http://127.0.0.1:0/', 'http://127.0.0.1:65536/',
                         REDIRECT + '?x=y', REDIRECT + '#',
                         'http://user@127.0.0.1:8765/'):
            with self.subTest(redirect=redirect), self.assertRaises(ValueError):
                authorize.ManualRedirect(Mock(redirect_uri=redirect), 'synthetic-state')

    def test_manual_prompt_requires_all_three_ttys_before_url_or_input(self):
        self.assertTrue(hasattr(authorize, 'run_manual_redirect'), 'manual prompt missing')
        for stream in ('stdin', 'stdout', 'stderr'):
            with self.subTest(stream=stream), patch('sys.stdin.isatty', return_value=True), \
                    patch('sys.stdout.isatty', return_value=True), \
                    patch('sys.stderr.isatty', return_value=True), \
                    patch('sys.' + stream + '.isatty', return_value=False), \
                    patch('getpass.getpass') as prompt:
                flow = Mock()
                with self.assertRaises(ValueError):
                    authorize.run_manual_redirect(flow, 8765, 'butler@example.invalid')
                flow.authorization_url.assert_not_called()
                prompt.assert_not_called()

    def test_manual_prompt_disallows_getpass_echo_fallback(self):
        self.assertTrue(hasattr(authorize, 'run_manual_redirect'), 'manual prompt missing')
        import getpass
        import logging
        old = logging.root.manager.disable
        self.addCleanup(logging.disable, old)
        flow = Mock()
        flow.authorization_url.return_value = ('https://accounts.invalid/consent', 'synthetic-state')
        with patch('sys.stdin.isatty', return_value=True), \
                patch('sys.stdout.isatty', return_value=True), \
                patch('sys.stderr.isatty', return_value=True), \
                patch('builtins.print'), patch('getpass.getpass', side_effect=getpass.fallback_getpass), \
                patch('getpass._raw_input') as echo_input:
            with self.assertRaises(getpass.GetPassWarning):
                authorize.run_manual_redirect(flow, 8765, 'butler@example.invalid')
        echo_input.assert_not_called()
        flow.fetch_token.assert_not_called()

    def test_sdk_pkce_hidden_prompt_and_exact_token_redirect_offline(self):
        self.assertTrue(hasattr(authorize, 'run_manual_redirect'), 'manual prompt missing')
        try:
            from google_auth_oauthlib.flow import InstalledAppFlow
            import requests
        except ImportError:
            self.skipTest('optional Google SDK missing')
        import base64
        import hashlib
        import logging
        from urllib.parse import parse_qs, urlsplit
        old = logging.root.manager.disable
        self.addCleanup(logging.disable, old)
        payload = {'installed': {'client_id': 'synthetic-client', 'client_secret': 'synthetic-secret',
                   'auth_uri': 'https://accounts.invalid/authorize',
                   'token_uri': 'https://accounts.invalid/token'}}
        flow = InstalledAppFlow.from_client_config(payload, authorize.SCOPES,
                                                   autogenerate_code_verifier=True)
        printed = []
        posted = []

        def hidden(prompt):
            self.assertIn('hidden', prompt.lower())
            self.assertGreaterEqual(logging.root.manager.disable, logging.CRITICAL)
            query = parse_qs(urlsplit(printed[-1].split('\n')[-1]).query)
            self.assertEqual(query['redirect_uri'], [REDIRECT])
            self.assertEqual(query['scope'], authorize.SCOPES)
            self.assertEqual(query['code_challenge_method'], ['S256'])
            expected = base64.urlsafe_b64encode(hashlib.sha256(flow.code_verifier.encode()).digest()).decode().rstrip('=')
            self.assertEqual(query['code_challenge'], [expected])
            self.assertEqual(query['access_type'], ['offline'])
            self.assertEqual(query['include_granted_scopes'], ['false'])
            self.assertEqual(query['login_hint'], ['butler@example.invalid'])
            self.assertTrue(query['state'][0])
            return REDIRECT + '?code=synthetic-code&state=' + query['state'][0]

        def send(session, request, **kwargs):
            posted.append(parse_qs(request.body))
            self.assertEqual(request.url, 'https://accounts.invalid/token')
            self.assertEqual(posted[-1]['redirect_uri'], [REDIRECT])
            self.assertEqual(posted[-1]['code_verifier'], [flow.code_verifier])
            self.assertEqual(posted[-1]['code'], ['synthetic-code'])
            response = requests.Response()
            response.status_code = 200
            response._content = b'{"access_token":"synthetic-access","refresh_token":"synthetic-refresh","token_type":"Bearer","expires_in":3600}'
            response.request = request
            return response

        with patch('sys.stdin.isatty', return_value=True), \
                patch('sys.stdout.isatty', return_value=True), \
                patch('sys.stderr.isatty', return_value=True), \
                patch('builtins.print', side_effect=printed.append), \
                patch('getpass.getpass', side_effect=hidden) as prompt, \
                patch.object(requests.Session, 'send', autospec=True, side_effect=send), \
                patch('socket.socket', side_effect=AssertionError('no network allowed')):
            credentials = authorize.run_manual_redirect(flow, 8765, 'butler@example.invalid')
        prompt.assert_called_once()
        self.assertEqual(len(posted), 1)
        self.assertEqual(credentials.refresh_token, 'synthetic-refresh')
        self.assertNotIn('synthetic-code', '\n'.join(printed))

    def test_manual_cli_noninteractive_refuses_before_secret_read(self):
        import subprocess
        result = subprocess.run([sys.executable, str(authorize.__file__),
                                 '--manual-redirect', '--client-secret', '/not-read.json'],
                                input='', text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('private interactive terminal', result.stderr)
        self.assertNotIn('Traceback', result.stderr)

    def test_manual_cli_reuses_account_scope_and_private_save_gates(self):
        import logging
        import os
        import tempfile
        import types
        from settings import Settings
        old = logging.root.manager.disable
        self.addCleanup(logging.disable, old)
        flow_module = types.ModuleType('google_auth_oauthlib.flow')
        flow_module.InstalledAppFlow = Mock()
        flow = flow_module.InstalledAppFlow.from_client_config.return_value
        discovery = types.ModuleType('googleapiclient.discovery')
        discovery.build = Mock()
        modules = {'google_auth_oauthlib': types.ModuleType('google_auth_oauthlib'),
                   'google_auth_oauthlib.flow': flow_module,
                   'googleapiclient': types.ModuleType('googleapiclient'),
                   'googleapiclient.discovery': discovery}
        for scenario in ('success', 'wrong-account', 'wrong-scope', 'no-refresh'):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory(dir=pathlib.Path(__file__).resolve().parents[1]) as tmp:
                home = pathlib.Path(tmp)
                secret = home / 'client.json'
                secret.write_text('{"installed":{"client_id":"synthetic-client"}}')
                credentials = Mock(granted_scopes=authorize.SCOPES, refresh_token='synthetic-refresh')
                credentials.to_json.return_value = 'synthetic-token-only'
                if scenario == 'wrong-scope':
                    credentials.granted_scopes = ['unexpected']
                if scenario == 'no-refresh':
                    credentials.refresh_token = None
                actual = 'wrong@example.invalid' if scenario == 'wrong-account' else 'butler@example.invalid'
                discovery.build.return_value.about().get().execute.return_value = {'user': {'emailAddress': actual}}
                with patch.dict(os.environ, {'HERMES_HOME': tmp}), patch.dict(sys.modules, modules), \
                        patch.object(sys, 'argv', ['authorize.py', '--manual-redirect', '--client-secret', str(secret)]), \
                        patch('sys.stdin.isatty', return_value=True), \
                        patch('sys.stdout.isatty', return_value=True), \
                        patch('sys.stderr.isatty', return_value=True), \
                        patch('authorize.os.umask'), patch('builtins.print'), \
                        patch('authorize.load_settings', return_value=Settings(account='butler@example.invalid')), \
                        patch('authorize.run_manual_redirect', return_value=credentials) as manual:
                    if scenario == 'success':
                        authorize.main()
                    else:
                        with self.assertRaises(ValueError):
                            authorize.main()
                manual.assert_called_once_with(flow, 8765, 'butler@example.invalid')
                flow.run_local_server.assert_not_called()
                flow_module.InstalledAppFlow.from_client_config.assert_called_with(
                    {'installed': {'client_id': 'synthetic-client'}}, authorize.SCOPES,
                    autogenerate_code_verifier=True)
                token = home / 'document-butler/token.json'
                self.assertEqual(token.exists(), scenario == 'success')
                if token.exists():
                    self.assertEqual(token.stat().st_mode & 0o777, 0o600)
                    self.assertEqual(token.read_text(), 'synthetic-token-only')

    def test_state_uses_constant_time_comparison(self):
        flow = Mock(redirect_uri=REDIRECT)
        import secrets
        with patch.object(secrets, 'compare_digest', wraps=secrets.compare_digest) as compare:
            authorize.ManualRedirect(flow, 'synthetic-state').complete(CALLBACK)
        compare.assert_called_once_with(b'synthetic-state', b'synthetic-state')


if __name__ == '__main__':
    unittest.main()
