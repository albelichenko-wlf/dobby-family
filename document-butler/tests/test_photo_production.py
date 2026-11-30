"""Offline production routing tests: generated images, no real documents."""
import json
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import unittest
import test_telegram_pilot as pilot_tests


class ProductionTests(unittest.TestCase):
    setUp = pilot_tests.PilotTests.setUp
    private = pilot_tests.PilotTests.private
    module = pilot_tests.PilotTests.module
    event = pilot_tests.PilotTests.event
    images = pilot_tests.PilotTests.images
    metadata = pilot_tests.PilotTests.metadata
    context = pilot_tests.PilotTests.context
    finalizer = pilot_tests.PilotTests.finalizer
    def real_event(self, **kwargs):
        paths = self.images('single_invoice')
        self.private(self.runtime/'admitted.json', {'images': {}})
        return self.event(media_urls=paths, media_types=['image/png'], **kwargs)

    def enable(self):
        self.config['real_documents_enabled'] = True
        self.private(self.runtime/'config.json', self.config)

    def admit_real(self, event=None):
        self.enable()
        event = event or self.real_event()
        result = self.module().intake(event, self.runtime)
        self.assertTrue(result['text'].startswith('PILOT_REQUEST='))
        rid = result['text'].split('=', 1)[1].split()[0]
        self.module().post_admission('telegram', vars(event.source), event.message_id, result['text'],
                                    runtime=self.runtime, session_key='session')
        return rid

    def test_real_gate_transport_and_mode(self):
        event = self.real_event()
        self.assertEqual(self.module().intake(event, self.runtime)['text'], self.module().REJECT)
        self.enable()
        event = self.real_event(user_id='999')
        before = vars(event).copy()
        self.assertIsNone(self.module().intake(event, self.runtime))
        self.assertEqual(vars(event), before)
        for event in (self.real_event(raw_message=NS(media_group_id='album')),
                      self.real_event()):
            if not event.raw_message.media_group_id:
                event.media_urls *= 2
            self.assertEqual(self.module().intake(event, self.runtime)['text'], self.module().REJECT)
        event = self.real_event(); event.media_types = ['application/pdf']
        self.assertEqual(self.module().intake(event, self.runtime)['text'], self.module().REJECT)
        rid = self.admit_real()
        record = json.loads((self.runtime/'requests'/rid/'request.json').read_text())
        self.assertEqual(record['mode'], 'production')
        self.assertEqual(json.loads((self.runtime/'admitted.json').read_text()), {'images': {}})
        self.assertEqual(self.admit_real(), rid)

    def test_production_private_result_names_state_and_replay(self):
        from test_butler import MemoryDrive, MemorySheets
        rid = self.admit_real()
        metadata, values = self.metadata()
        drive, sheets = MemoryDrive(), MemorySheets()
        drive.account = lambda: self.config['account']
        create = drive.create
        def linked(*args):
            ident = create(*args)
            drive.items[-1]['webViewLink'] = 'https://example.invalid/' + ident
            return ident
        drive.create = linked
        factory = Mock(return_value=(drive, sheets))
        result = self.finalizer().finalize(rid, metadata, runtime=self.runtime,
                                          client_factory=factory, session_env=self.context())
        self.assertEqual(result['status'], 'verified')
        self.assertEqual(set(result), {'status', 'result_path'})
        self.assertNotIn(values['summary'], json.dumps(result))
        saved = Path(result['result_path'])
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(saved.read_text())['metadata'], values)
        self.assertTrue(all(i['key'].startswith('photo-v03-production:') for i in drive.items))
        self.assertEqual([i['name'] for i in drive.items[:2]], ['Dobby Family Archive', 'Dobby Document Registry'])
        self.assertTrue((self.home/'state-photo-production'/'ledger.json').exists())
        self.assertFalse((self.home/'state-photo-test').exists())
        with patch.object(drive, 'create', side_effect=AssertionError('duplicate')), patch.object(sheets, 'append', side_effect=AssertionError('duplicate')):
            self.assertEqual(self.finalizer().finalize(rid, runtime=self.runtime, client_factory=factory,
                                                      session_env=self.context()), result)
        import io
        import os
        import sys
        from contextlib import redirect_stdout
        stdout = io.StringIO()
        f = self.finalizer()
        with patch.object(f, 'runtime_home', return_value=self.runtime), patch.object(f, 'photo_clients', factory), patch.dict(os.environ, self.context()), patch.object(sys, 'argv', ['finalize', '--request', rid]), redirect_stdout(stdout):
            self.assertEqual(f.main(), 0)
        self.assertEqual(json.loads(stdout.getvalue()), result)
        self.assertNotIn(values['summary'], stdout.getvalue())
        self.config['real_documents_enabled'] = False
        self.private(self.runtime/'config.json', self.config)
        factory.reset_mock()
        self.assertEqual(self.finalizer().finalize(rid, runtime=self.runtime, client_factory=factory,
                                                  session_env=self.context())['status'], 'blocked')
        factory.assert_not_called()

    def test_jpeg_size_cap_and_synthetic_stays_test(self):
        from PIL import Image
        self.enable()
        event = self.real_event()
        image = self.home/'photo.jpg'
        Image.new('RGB', (10, 10), 'white').save(image)
        event.media_urls = [str(image)]; event.media_types = ['image/jpeg']
        rid = self.admit_real(event)
        self.assertEqual((self.runtime/'requests'/rid/'page-001.jpg').read_bytes(), image.read_bytes())
        event = self.real_event(message_id='78')
        with open(event.media_urls[0], 'wb') as stream:
            stream.write(b'\x89PNG\r\n\x1a\n')
            stream.truncate(20 * 1024 * 1024 + 1)
        self.assertEqual(self.module().intake(event, self.runtime)['text'], self.module().REJECT)
        event = self.event(media_urls=self.images(), message_id='79')
        result = self.module().intake(event, self.runtime)
        rid = result['text'].split('=', 1)[1].split()[0]
        self.assertEqual(json.loads((self.runtime/'requests'/rid/'request.json').read_text())['mode'], 'synthetic')

    def test_production_session_and_copy_tamper_block(self):
        rid = self.admit_real()
        metadata, _ = self.metadata()
        factory = Mock(side_effect=AssertionError('no cloud'))
        for context in ({}, dict(self.context(), HERMES_SESSION_ACTOR_ID='999')):
            self.assertEqual(self.finalizer().finalize(rid, metadata, runtime=self.runtime,
                             client_factory=factory, session_env=context)['status'], 'blocked')
        (self.runtime/'requests'/rid/'page-001.png').write_bytes(b'changed')
        self.assertEqual(self.finalizer().finalize(rid, metadata, runtime=self.runtime,
                         client_factory=factory, session_env=self.context())['status'], 'blocked')
        factory.assert_not_called()

    def test_malformed_real_decode_precedes_clients(self):
        event = self.real_event()
        Path(event.media_urls[0]).write_bytes(b'\x89PNG\r\n\x1a\nmalformed')
        rid = self.admit_real(event)
        metadata, _ = self.metadata()
        factory = Mock(side_effect=AssertionError('no cloud'))
        result = self.finalizer().finalize(rid, metadata, runtime=self.runtime,
                                          client_factory=factory, session_env=self.context())
        self.assertEqual(result['status'], 'blocked')
        factory.assert_not_called()
        self.assertFalse((self.home/'state-photo-production').exists())
