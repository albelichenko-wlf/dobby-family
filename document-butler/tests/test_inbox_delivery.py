import unittest,sys,json,tempfile,importlib.util
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from test_inbox_archive import Drive,Sheets
from butler import Closed
class DeliveryTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('inbox_delivery'))
        import inbox_delivery
        return inbox_delivery
    def test_existing_cli_private_stdin_server_ack(self):
        m=self.module()
        def run(argv,**kw):
            self.assertEqual(argv[1:3],['send','--to']); self.assertNotIn('private content',str(argv))
            self.assertEqual(kw['input'],'private content')
            return type('Result',(),{'returncode':0,'stdout':json.dumps({'success':True,'message_id':'42'}),'stderr':''})()
        with patch('subprocess.run',side_effect=run): self.assertEqual(m.hermes_send('telegram:-123','private content')['message_id'],'42')
        with patch('subprocess.run',return_value=type('Result',(),{'returncode':0,'stdout':'{"success":true,"skipped":true}','stderr':''})()):
            with self.assertRaises(Closed): m.hermes_send('telegram:-123','private content')
    def test_partial_receipt_never_sends_and_uncertainty_stays_pending(self):
        from test_inbox_intake import Gmail
        from test_inbox import message
        from inbox_intake import poll,finalize
        from inbox_archive import SOURCE_HEADER
        m=self.module()
        with tempfile.TemporaryDirectory() as tmp:
            config=dict(account='butler@example.invalid',inbox_account='butler@example.invalid',allowlist=['parent@example.invalid'],start_after=1999999999,queue_dir=tmp+'/queue',state_dir=tmp+'/state')
            gmail=Gmail({'m':message()}); receipt=poll(config,gmail)['receipts'][0]
            pilot={'enabled':True,'real_documents_enabled':True,'account':config['account'],'group_id':'-123'}; calls=[]
            with self.assertRaises((Closed,FileNotFoundError)): m.deliver(config,receipt,pilot=pilot,sender=lambda *args:calls.append(args))
            d=Drive(); s=Sheets(); root=d.create('photo-v03-production:root','Archive','application/vnd.google-apps.folder'); reg=d.create('photo-v03-production:registry','Registry','application/vnd.google-apps.spreadsheet',root); s.migrate_sources(reg)
            meta=dict(category='Invoice',document_type='Invoice',issuer='',date='',summary='Fictional',amount='',currency='',deadline='',reference='',uncertain_fields=[])
            candidate=json.loads(Path(receipt).read_text())['candidates'][0]['id']
            finalize(config,receipt,{'version':'0.4','groups':[{'candidate_ids':[candidate],'classification':'archive','metadata':meta}]},gmail,d,s)
            def uncertain(*args): calls.append(args); raise TimeoutError()
            with self.assertRaises(Closed): m.deliver(config,receipt,pilot=pilot,sender=uncertain)
            with self.assertRaises(Closed): m.deliver(config,receipt,pilot=pilot,sender=uncertain)
            self.assertEqual(len(calls),1)
            self.assertEqual(poll(config,gmail)['notification_receipts'],[receipt])

    def test_migration_exact_account_resources_id_and_lock(self):
        m=self.module(); d=Drive(); s=Sheets(); root=d.create('photo-v03-production:root','Archive','application/vnd.google-apps.folder'); ident=d.create('photo-v03-production:registry','Registry','application/vnd.google-apps.spreadsheet',root)
        with tempfile.TemporaryDirectory() as tmp:
            config={'account':'butler@example.invalid','state_dir':tmp}
            with self.assertRaises(Closed): m.migrate(config,d,s,'wrong',True)
            with self.assertRaises(Closed): m.migrate(config,d,s,ident,False)
            self.assertIsNone(s.sources)
            self.assertEqual(m.migrate(config,d,s,ident,True)['status'],'verified')
            self.assertEqual(s.rows,[])
