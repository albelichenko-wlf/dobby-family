"""Offline Telegram pilot receipts; no credentials or network."""
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))

class PilotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.runtime = self.home / 'telegram-pilot'
        self.runtime.mkdir(mode=0o700)
        self.config = dict(enabled=True, group_id='-100123', allowed_user_ids=['123'],
                           account='pilot@gmail.com', repository_root=str(ROOT), bot_username='dobby_test_bot')
        self.private(self.runtime/'config.json', self.config)
        self.private(self.runtime/'admitted.json', {'images': {}})

    def private(self, path, data):
        path.write_text(json.dumps(data))
        path.chmod(0o600)

    def module(self):
        self.assertTrue((ROOT/'integration/pilot_intake.py').exists(), 'pilot intake missing')
        return importlib.import_module('integration.pilot_intake')

    def event(self, **changes):
        event = NS(text='Добби сохрани', source=NS(platform='telegram', chat_id='-100123',
                   user_id='123', chat_type='group'), user_id='123', message_id='77',
                   raw_message=NS(media_group_id=None), media_urls=[], media_types=[],
                   auto_skill=None, internal=False)
        for key, value in changes.items():
            setattr(event, key, value)
        return event

    def images(self, group='school_album'):
        from PIL import Image
        images = {}
        paths = []
        count = 2 if group == 'school_album' else 1
        for index in range(count):
            path = self.home / f'{group}-{index}.png'
            Image.new('RGB', (10, 10), 'green' if group == 'single_invoice' else ('red', 'blue')[index]).save(path)
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            images[sha] = dict(group=group, page_index=index+1, page_count=count, mime='image/png')
            paths.append(str(path))
        self.private(self.runtime/'admitted.json', {'images': images})
        return paths

    def test_known_album_is_ordered_private_and_replayed(self):
        p = self.module()
        paths = self.images()
        event = self.event(media_urls=list(reversed(paths)))
        result = p.intake(event, self.runtime)
        self.assertEqual(result['action'], 'rewrite')
        self.assertIn(str(ROOT/'PILOT_SKILL.md'), result['text'])
        self.assertIn('skill_view(name="family-document-butler")', result['text'])
        self.assertEqual(event.auto_skill, 'family-document-butler')
        receipt_id = result['text'].split('PILOT_REQUEST=')[1].split()[0]
        self.assertRegex(receipt_id, r'^[0-9a-f]{64}$')
        folder = self.runtime/'requests'/receipt_id
        receipt = json.loads((folder/'request.json').read_text())
        self.assertEqual([Path(x).read_bytes() for x in event.media_urls], [Path(x).read_bytes() for x in paths])
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        for file in folder.iterdir():
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        replay = self.event(media_urls=paths)
        self.assertEqual(p.intake(replay, self.runtime), result)
        self.assertEqual(receipt, json.loads((folder/'request.json').read_text()))

    def test_shared_route_admits_captured_actor_and_finalizer_requires_receipt(self):
        p = self.module()
        event = self.event(media_urls=self.images())
        result = p.intake(event, self.runtime)
        request_id = result['text'].split('PILOT_REQUEST=')[1].split()[0]
        source = vars(event.source).copy(); source['user_id'] = ''
        self.assertIsNone(p.post_admission('telegram', source, event.message_id, result['text'],
                                         runtime=self.runtime, session_key='session'))
        self.assertTrue((self.runtime/'requests'/request_id/'admission.json').exists())

    def test_admission_binds_staged_text_transport_and_session(self):
        p = self.module()
        event = self.event(media_urls=self.images())
        result = p.intake(event, self.runtime)
        request_id = result['text'].split('PILOT_REQUEST=')[1].split()[0]
        folder = self.runtime/'requests'/request_id
        self.assertFalse((folder/'admission.json').exists())
        self.assertEqual(p.post_admission('telegram', vars(event.source), 'other', result['text'],
                                         runtime=self.runtime, session_key='session')['action'], 'handled')
        self.assertFalse((folder/'admission.json').exists())
        self.assertIsNone(p.post_admission('telegram', vars(event.source), event.message_id, result['text'],
                                         runtime=self.runtime, session_key='session'))
        self.assertEqual(json.loads((folder/'admission.json').read_text())['session_key'], 'session')

    def test_bad_images_rejected_without_agent_or_cloud(self):
        p = self.module()
        paths = self.images()
        unknown = self.home/'unknown.png'; unknown.write_bytes(b'unknown')
        for files in ([str(unknown)], paths[:1], [paths[0], paths[0]]):
            event = self.event(media_urls=files)
            result = p.intake(event, self.runtime)
            self.assertEqual(result, {'action': 'rewrite', 'text': p.REJECT})
            self.assertEqual(event.media_urls, [])
            self.assertEqual(p.post_admission('telegram', vars(event.source), event.message_id,
                                             result['text'], runtime=self.runtime),
                             {'action': 'handled', 'reply': p.REPLY})
        self.assertFalse((self.runtime/'requests').exists())
        self.assertIsNone(p.post_admission('telegram', vars(self.event().source), '77', 'hello', runtime=self.runtime))

    def test_disabled_unknown_sender_and_bare_photos_noop(self):
        p = self.module()
        paths = self.images()
        for event in [self.event(media_urls=paths, user_id='999'),
                      self.event(media_urls=paths, text='look at this'),
                      self.event(media_urls=paths, text='Добби календарь')]:
            self.assertIsNone(p.intake(event, self.runtime))
            self.assertEqual(event.media_urls, paths)
        self.config['enabled'] = False
        self.private(self.runtime/'config.json', self.config)
        self.assertIsNone(p.intake(self.event(media_urls=paths), self.runtime))
        self.assertFalse((self.runtime/'requests').exists())

    def test_changed_membership_mixed_symlink_and_permissions_rejected(self):
        p = self.module()
        paths = self.images()
        first = p.intake(self.event(media_urls=paths), self.runtime)
        admitted = json.loads((self.runtime/'admitted.json').read_text())['images']
        single = self.images('single_invoice')
        admitted.update(json.loads((self.runtime/'admitted.json').read_text())['images'])
        self.private(self.runtime/'admitted.json', {'images': admitted})
        for files in (single, [paths[0], single[0]]):
            self.assertEqual(p.intake(self.event(media_urls=files), self.runtime)['text'], p.REJECT)
        link = self.home/'link.png'; link.symlink_to(paths[0])
        self.assertEqual(p.intake(self.event(media_urls=[str(link), paths[1]]), self.runtime)['text'], p.REJECT)
        self.assertEqual(p.intake(self.event(media_urls=paths), self.runtime), first)
        (self.runtime/'admitted.json').chmod(0o644)
        self.assertEqual(p.intake(self.event(media_urls=paths), self.runtime)['text'], p.REJECT)

    def finalizer(self):
        self.assertTrue((ROOT/'scripts/telegram_photo_finalize.py').exists(), 'finalizer missing')
        return importlib.import_module('telegram_photo_finalize')

    def admitted_request(self):
        p = self.module()
        event = self.event(media_urls=self.images())
        result = p.intake(event, self.runtime)
        rid = result['text'].split('PILOT_REQUEST=')[1].split()[0]
        p.post_admission('telegram', vars(event.source), event.message_id, result['text'],
                         runtime=self.runtime, session_key='session')
        return rid

    def context(self):
        return {'HERMES_SESSION_PLATFORM': 'telegram', 'HERMES_SESSION_CHAT_ID': '-100123',
                'HERMES_SESSION_ACTOR_ID': '123', 'HERMES_SESSION_KEY': 'session',
                'HERMES_SESSION_MESSAGE_ID': '77'}

    def test_finalizer_without_admitted_receipt_never_builds_clients(self):
        from unittest.mock import Mock
        f = self.finalizer()
        clients = Mock(side_effect=AssertionError('must not build clients'))
        for rid in ('bad', '0'*64):
            self.assertEqual(f.finalize(rid, runtime=self.runtime, client_factory=clients,
                                        session_env=self.context())['status'], 'blocked')
        clients.assert_not_called()
        p = self.module()
        result = p.intake(self.event(media_urls=self.images()), self.runtime)
        rid = result['text'].split('PILOT_REQUEST=')[1].split()[0]
        self.assertEqual(f.finalize(rid, runtime=self.runtime, client_factory=clients,
                                    session_env=self.context())['status'], 'blocked')
        clients.assert_not_called()

    def metadata(self):
        from photo_archive import FIELDS
        value = dict.fromkeys(FIELDS, '')
        value.update(category='Invoice', document_type='Invoice', summary='Read from synthetic pages',
                     uncertain_fields=['issuer', 'date', 'amount', 'currency', 'deadline', 'reference'])
        path = self.home/'vision.json'; self.private(path, value)
        return path, value

    def test_finalizer_verified_replay_original_bytes_and_frozen_metadata(self):
        from unittest.mock import Mock, patch
        from test_butler import MemoryDrive, MemorySheets
        f = self.finalizer()
        rid = self.admitted_request()
        metadata_path, metadata = self.metadata()
        drive, sheets = MemoryDrive(), MemorySheets()
        drive.account = lambda: self.config['account']
        create = drive.create
        def linked(*args):
            item_id = create(*args)
            drive.items[-1]['webViewLink'] = 'https://example.invalid/' + item_id
            return item_id
        drive.create = linked
        factory = Mock(return_value=(drive, sheets))
        before = os.environ.get('DOBBY_DOCUMENT_ACCOUNT')
        result = f.finalize(rid, metadata_path, runtime=self.runtime, client_factory=factory, session_env=self.context())
        self.assertEqual(result['status'], 'verified')
        self.assertIn('Сохранено', result['reply'])
        self.assertEqual(result['metadata'], metadata)
        self.assertEqual(os.environ.get('DOBBY_DOCUMENT_ACCOUNT'), before)
        self.assertEqual(len(sheets.rows), 1)
        with patch.object(drive, 'create', side_effect=AssertionError('duplicate')), patch.object(sheets, 'append', side_effect=AssertionError('duplicate')):
            self.assertEqual(f.finalize(rid, runtime=self.runtime, client_factory=factory, session_env=self.context()), result)
        self.private(metadata_path, dict(metadata, summary='changed'))
        factory.reset_mock()
        self.assertEqual(f.finalize(rid, metadata_path, runtime=self.runtime, client_factory=factory,
                                   session_env=self.context())['status'], 'blocked')
        factory.assert_not_called()
        saved = self.runtime/'requests'/rid/'metadata.json'
        self.assertEqual(json.loads(saved.read_text()), metadata)
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)

    def test_finalizer_disabled_foreign_context_tamper_no_cloud(self):
        from unittest.mock import Mock
        f = self.finalizer()
        rid = self.admitted_request()
        path, _ = self.metadata()
        factory = Mock(side_effect=AssertionError('cloud forbidden'))
        for context in ({}, dict(self.context(), HERMES_SESSION_ACTOR_ID='999'),
                        dict(self.context(), HERMES_SESSION_KEY='foreign')):
            self.assertEqual(f.finalize(rid, path, runtime=self.runtime, client_factory=factory, session_env=context)['status'], 'blocked')
        self.config['enabled'] = False; self.private(self.runtime/'config.json', self.config)
        self.assertEqual(f.finalize(rid, path, runtime=self.runtime, client_factory=factory, session_env=self.context())['status'], 'blocked')
        factory.assert_not_called()

    def test_single_jpeg_address_variants_and_album_identity(self):
        p = self.module()
        from PIL import Image
        path = self.home/'invoice.jpg'; Image.new('RGB', (10, 10), 'white').save(path)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        self.private(self.runtime/'admitted.json', {'images': {sha: dict(group='single_invoice', page_index=1,
                                                                      page_count=1, mime='image/jpeg')}})
        for index, text in enumerate(('Добби, сохрани синтетический счёт.', 'Добби сохранить фото',
                                      'Добби заархивируй', 'Dobby save', 'Dobby archive', '@dobby_test_bot save')):
            event = self.event(text=text, message_id=str(index+1), media_urls=[str(path)])
            self.assertTrue(p.intake(event, self.runtime)['text'].startswith('PILOT_REQUEST='))
        paths = self.images()
        event = self.event(media_urls=paths, raw_message=NS(media_group_id='album'))
        result = p.intake(event, self.runtime)
        rid = result['text'].split('PILOT_REQUEST=')[1].split()[0]
        record = json.loads((self.runtime/'requests'/rid/'request.json').read_text())
        self.assertEqual(record['identity']['kind'], 'album')
        self.assertEqual(record['identity']['id'], 'album')

    def test_finalizer_cli_blocks_without_receipt_safe_json(self):
        import subprocess
        result = subprocess.run([sys.executable, str(ROOT/'scripts/telegram_photo_finalize.py'), '--request', '0'*64],
                                env={**os.environ, 'HERMES_HOME': str(self.home)}, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)['status'], 'blocked')
        self.assertEqual(result.stderr, '')
        self.assertNotIn(self.config['account'], result.stdout)

    def test_finalizer_tampered_copy_metadata_mode_and_admission_block(self):
        from unittest.mock import Mock
        f = self.finalizer(); rid = self.admitted_request(); path, _ = self.metadata()
        factory = Mock(side_effect=AssertionError('cloud forbidden'))
        path.chmod(0o644)
        self.assertEqual(f.finalize(rid, path, runtime=self.runtime, client_factory=factory, session_env=self.context())['status'], 'blocked')
        path.chmod(0o600)
        folder = self.runtime/'requests'/rid
        image = folder/'page-001.png'; original = image.read_bytes(); image.write_bytes(b'tamper')
        self.assertEqual(f.finalize(rid, path, runtime=self.runtime, client_factory=factory, session_env=self.context())['status'], 'blocked')
        image.write_bytes(original)
        admission = json.loads((folder/'admission.json').read_text()); admission['request_sha256'] = '0'*64
        self.private(folder/'admission.json', admission)
        self.assertEqual(f.finalize(rid, path, runtime=self.runtime, client_factory=factory, session_env=self.context())['status'], 'blocked')
        factory.assert_not_called()

    def test_plugin_registers_only_two_hooks(self):
        import integration
        self.assertTrue(callable(getattr(integration, 'register', None)), 'plugin registration missing')
        callbacks = {}
        integration.register(NS(register_hook=lambda name, fn: callbacks.setdefault(name, fn)))
        self.assertEqual(set(callbacks), {'pre_gateway_dispatch', 'post_gateway_admission'})
        from unittest.mock import patch
        with patch.dict(os.environ, {'HERMES_HOME': str(self.home)}):
            self.assertIsNone(callbacks['pre_gateway_dispatch'](self.event(), gateway=None, session_store=None))
        self.assertTrue(callable(integration.setup))

    def test_unrelated_and_unauthorized_are_unchanged(self):
        p = self.module()
        events = [self.event(text='hello'), self.event(text='save'), self.event(text='Добби календарь'),
                  self.event(user_id='999'), self.event(user_id='@123'), self.event(text='Dobby save')]
        bad_group = self.event(); bad_group.source.chat_id='-100999'; events.append(bad_group)
        bad_platform = self.event(); bad_platform.source.platform='discord'; events.append(bad_platform)
        for event in events:
            before = vars(event).copy()
            self.assertIsNone(p.intake(event, self.runtime))
            self.assertEqual(vars(event), before)
