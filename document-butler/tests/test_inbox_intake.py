import sys, json, tempfile, unittest, importlib.util, base64
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from test_inbox import message, ROOT
from test_inbox_archive import Drive, Sheets
from butler import Closed

class Gmail:
    def __init__(self,raws): self.raws=raws; self.queries=[]; self.gets=[]
    def account(self): return 'butler@example.invalid'
    def list_messages(self,query,page_token=None,max_results=50):
        self.queries.append(query); start=int(page_token or 0); ids=list(self.raws)
        return {'messages':[{'id':i} for i in ids[start:start+max_results]],'nextPageToken':str(start+max_results) if start+max_results<len(ids) else None}
    def get_raw(self,ident):
        self.gets.append(ident)
        return {'id':ident,'raw':base64.urlsafe_b64encode(self.raws[ident]).decode(),'internalDate':'2000000000000'}

class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.home=Path(self.tmp.name)
        self.config={'account':'butler@example.invalid','inbox_account':'butler@example.invalid','allowlist':['parent@example.invalid'],'start_after':1999999999,'queue_dir':str(self.home/'queue'),'state_dir':str(self.home/'state')}
        self.gmail=Gmail({'m1':message()})
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('inbox_intake'),'durable queue missing')
        import inbox_intake
        return inbox_intake
    def test_pagination_receipt_private_no_content_output(self):
        m=self.module(); self.gmail.raws={f'm{i}':message() for i in range(5)}
        a=m.poll(self.config,self.gmail,max_pages=1,page_size=2)
        self.assertTrue(a['has_more']); self.assertEqual(a['queued_count'],2)
        b=m.poll(self.config,self.gmail,max_pages=2,page_size=2)
        self.assertFalse(b['has_more']); self.assertEqual(b['queued_count'],5)
        self.assertEqual(len(self.gmail.gets),5)
        self.assertNotIn('Invoice',json.dumps(b)); self.assertIn('after:1999999999',self.gmail.queries[0])
        for path in b['receipts']:
            self.assertEqual(Path(path).stat().st_mode&0o777,0o600)
            self.assertEqual(Path(path).parent.stat().st_mode&0o777,0o700)
        m.poll(self.config,self.gmail,max_pages=5,page_size=2)
        self.assertEqual(len(self.gmail.gets),5)

    def test_skip_durable_without_content_and_prestart(self):
        m=self.module(); self.gmail.raws['bad']=message().replace(b'parent@example.invalid',b'attacker@example.invalid')
        result=m.poll(self.config,self.gmail)
        self.assertEqual(result['queued_count'],1); self.assertEqual(result['skipped_count'],1)
        config=dict(self.config,start_after=2000000001,queue_dir=str(self.home/'other'),state_dir=str(self.home/'otherstate'))
        self.assertEqual(m.poll(config,self.gmail)['queued_count'],0)

    def test_raw_id_start_and_account_validated(self):
        m=self.module()
        self.gmail.account=lambda:'wrong@example.invalid'
        with self.assertRaises(Closed): m.poll(self.config,self.gmail)
        self.assertFalse((self.home/'state').exists())

    def test_transient_fetch_resumes_without_losing_pending(self):
        m=self.module(); self.gmail.raws={'a':message(),'b':message()}; original=self.gmail.get_raw
        def failed(ident):
            if ident=='b': raise TimeoutError('private')
            return original(ident)
        self.gmail.get_raw=failed
        with self.assertRaises(TimeoutError): m.poll(self.config,self.gmail)
        self.gmail.get_raw=original
        result=m.poll(self.config,self.gmail)
        self.assertEqual(result['queued_count'],2)
        self.assertEqual(self.gmail.gets,['a','b'])

    def test_scanned_prepare_requires_native_renderer_and_no_claim(self):
        import io
        from pypdf import PdfWriter
        m=self.module(); writer=PdfWriter(); writer.add_blank_page(width=200,height=200); stream=io.BytesIO(); writer.write(stream)
        self.gmail.raws={'scan':message(attachments=[(stream.getvalue(),'application/pdf','scan.pdf')])}
        receipt=m.poll(self.config,self.gmail)['receipts'][0]
        prepared=m.prepare(self.config,receipt)
        instructions=json.loads(Path(prepared['instructions_path']).read_text())
        self.assertEqual(instructions['evidence'][0]['method'],'scanned_pdf_render_with_hermes_pdf_skill')
        self.assertEqual(prepared['status'],'awaiting_metadata')

    def test_grouping_relevance_and_complete_candidate_coverage(self):
        from inbox_demo import MemoryDrive, MemorySheets
        m=self.module(); pdf=(ROOT/'fixtures/synthetic-invoice.pdf').read_bytes(); image=(ROOT/'fixtures/photos/single_invoice.jpg').read_bytes()
        self.gmail.raws={'multi':message(attachments=[(pdf,'application/pdf','invoice.pdf'),(image,'image/jpeg','photo.jpg')])}
        receipt=m.poll(self.config,self.gmail)['receipts'][0]; manifest=json.loads(Path(receipt).read_text())
        drive=MemoryDrive(); sheets=MemorySheets(); root=drive.create('photo-v03-production:root','Archive','application/vnd.google-apps.folder'); drive.create('photo-v03-production:registry','Registry','application/vnd.google-apps.spreadsheet',root)
        with self.assertRaises(Closed): m.finalize(self.config,receipt,{'version':'0.4','groups':[]},self.gmail,drive,sheets)
        self.assertEqual(len(drive.items),2)
        decision={'version':'0.4','groups':[{'candidate_ids':[c['id'] for c in manifest['candidates']],'classification':'irrelevant','reason':'unrelated'}]}
        result=m.finalize(self.config,receipt,decision,self.gmail,drive,sheets)
        self.assertEqual(result['status'],'skipped'); self.assertEqual(sheets.rows,[])
        self.assertEqual(m.poll(self.config,self.gmail)['queued_count'],0)
        self.assertEqual(m.poll(self.config,self.gmail)['skipped_count'],1)

    def test_mixed_pdf_requires_render_of_missing_pages_and_suppresses_logs(self):
        import io,logging,contextlib
        from pypdf import PdfWriter,PdfReader
        from unittest.mock import patch
        m=self.module(); writer=PdfWriter(); writer.add_page(PdfReader(ROOT/'fixtures/synthetic-invoice.pdf').pages[0]); writer.add_blank_page(width=200,height=200); stream=io.BytesIO(); writer.write(stream)
        self.gmail.raws={'mixed':message(attachments=[(stream.getvalue(),'application/pdf','mixed.pdf')])}
        output=io.StringIO(); real=PdfReader
        def noisy(*a,**k): logging.getLogger('pypdf').warning('PRIVATE WARNING'); print('PRIVATE STDOUT'); return real(*a,**k)
        with contextlib.redirect_stdout(output),contextlib.redirect_stderr(output),patch('pypdf.PdfReader',side_effect=noisy):
            receipt=m.poll(self.config,self.gmail)['receipts'][0]; prepared=m.prepare(self.config,receipt)
        self.assertNotIn('PRIVATE',output.getvalue())
        evidence=json.loads(Path(prepared['instructions_path']).read_text())['evidence'][0]
        self.assertEqual(evidence['render_pages'],[2])

    def test_prepare_and_finalize_trusted_receipt_all_candidates(self):
        m=self.module(); pdf=(ROOT/'fixtures/synthetic-invoice.pdf').read_bytes()
        self.gmail.raws={'m1':message(attachments=[(pdf,'application/pdf','invoice.pdf')])}
        result=m.poll(self.config,self.gmail)
        receipt=result['receipts'][0]
        prep=m.prepare(self.config,receipt)
        self.assertEqual(prep['status'],'awaiting_metadata')
        self.assertTrue(Path(prep['instructions_path']).is_file())
        manifest=json.loads(Path(receipt).read_text())
        meta=dict(category='Invoice',document_type='Invoice',issuer='Fictional',date='',summary='Synthetic supplied metadata',amount='',currency='',deadline='',reference='',uncertain_fields=[])
        decision={'version':'0.4','groups':[{'candidate_ids':[c['id'] for c in manifest['candidates']],'classification':'archive','metadata':meta}]}
        drive=Drive(); sheets=Sheets(); root=drive.create('photo-v03-production:root','Archive','application/vnd.google-apps.folder'); reg=drive.create('photo-v03-production:registry','Registry','application/vnd.google-apps.spreadsheet',root); sheets.migrate_sources(reg)
        out=m.finalize(self.config,receipt,decision,self.gmail,drive,sheets)
        self.assertEqual(out['status'],'verified'); self.assertEqual(len(sheets.rows),1)
        out2=m.finalize(self.config,receipt,decision,self.gmail,drive,sheets)
        self.assertEqual(out,out2); self.assertEqual(len(sheets.rows),1)
        self.assertEqual(m.poll(self.config,self.gmail)['queued_count'],0)
        self.assertEqual(m.poll(self.config,self.gmail)['notification_receipts'],[receipt])
        from inbox_delivery import deliver
        calls=[]
        pilot={'enabled':True,'real_documents_enabled':True,'account':self.config['account'],'group_id':'-123'}
        def sender(target,text): calls.append((target,text)); return {'verified':True,'message_id':'42'}
        self.assertEqual(deliver(self.config,receipt,sender=sender,pilot=pilot)['status'],'sent')
        self.assertEqual(deliver(self.config,receipt,sender=sender,pilot=pilot)['status'],'sent')
        self.assertEqual(len(calls),1)
        self.assertEqual(m.poll(self.config,self.gmail)['notification_receipts'],[])
        with self.assertRaises(Closed): m.finalize(dict(self.config,allowlist=['other@example.invalid']),receipt,decision,self.gmail,drive,sheets)
        raw=Path(receipt).parent/'received.eml'; raw.write_bytes(b'changed')
        with self.assertRaises(Closed): m.finalize(self.config,receipt,decision,self.gmail,drive,sheets)
