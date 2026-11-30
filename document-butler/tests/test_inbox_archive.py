import sys, tempfile, json, unittest, importlib.util, hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from test_butler import MemoryDrive, MemorySheets
from butler import Closed

class Drive(MemoryDrive):
    def create(self,key,name,mime,parent=None,content=None):
        ident=super().create(key,name,mime,parent,content)
        self.items[-1].update(webViewLink='https://example.invalid/'+ident, appProperties={'sha256':hashlib.sha256(content).hexdigest()} if content is not None else {})
        return ident
    def by_hash(self,sha): return [i for i in self.items if i['appProperties'].get('sha256')==sha]
    def children(self,parent): return [i for i in self.items if i.get('parents')==[parent]]

class Sheets(MemorySheets):
    def __init__(self): super().__init__(); self.sources=None
    def read_sources(self,ident):
        if self.sources is None: raise Closed('migration_required')
        return [r[:] for r in self.sources]
    def append_source(self,ident,row): self.sources.append(row[:])
    def migrate_sources(self,ident,*,authorized=True):
        from inbox_archive import SOURCE_HEADER
        if self.sources is None: self.sources=[SOURCE_HEADER[:]]

class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.state=Path(self.tmp.name)
        self.drive=Drive(); self.sheets=Sheets()
        root=self.drive.create('photo-v03-production:root','Archive','application/vnd.google-apps.folder')
        self.registry=self.drive.create('photo-v03-production:registry','Registry','application/vnd.google-apps.spreadsheet',root)
        self.metadata=dict(category='Invoice',document_type='Invoice',issuer='Fictional School',date='2026-11-01',summary='Fictional fee',amount='18',currency='EUR',deadline='',reference='001',uncertain_fields=[])
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('inbox_archive'),'shared inbox archive missing')
        import inbox_archive
        return inbox_archive
    def archive(self, ident='one', data=b'fictional body', **kw):
        m=self.module(); self.sheets.migrate_sources(self.registry)
        args=dict(originals=[{'content':data,'name':'body.txt','mime':'text/plain'}],metadata=self.metadata,origin_id=ident,source='Email',drive=self.drive,sheets=self.sheets,state_dir=self.state,expected_account='butler@example.invalid',envelope=b'fictional eml',body=b'fictional body',forwarder='parent@example.invalid',original_sender='school@example.invalid')
        args.update(kw); return m.archive_documents(**args)
    def test_shared_archive_preserves_and_repeat_is_noop(self):
        result=self.archive()
        self.assertEqual(result['status'],'verified'); self.assertEqual(len(self.sheets.rows),1)
        self.assertEqual(len(self.sheets.rows[0]),13)
        before=(len(self.drive.items),len(self.sheets.rows),len(self.sheets.sources))
        self.assertEqual(result,self.archive())
        self.assertEqual(before,(len(self.drive.items),len(self.sheets.rows),len(self.sheets.sources)))

    def test_exact_duplicates_both_directions_and_partial_overlap(self):
        first=self.archive()
        second=self.archive('telegram',source='Telegram',envelope=None,body=None)
        self.assertEqual(first['document_key'],second['document_key'])
        self.assertEqual(len(self.sheets.rows),1)
        third=self.archive('partial', originals=[{'content':b'fictional body','name':'a.txt','mime':'text/plain'},{'content':b'other body','name':'b.txt','mime':'text/plain'}])
        self.assertNotEqual(first['document_key'],third['document_key'])
        fourth=self.archive('partial-repeat',source='Telegram',envelope=None,body=None, originals=[{'content':b'other body','name':'b.txt','mime':'text/plain'},{'content':b'fictional body','name':'a.txt','mime':'text/plain'}])
        self.assertEqual(third['document_key'],fourth['document_key'])
        self.assertEqual(len(self.sheets.rows),2)

    def test_legacy_photo_exact_duplicate_adopted_without_row_change(self):
        from photo_archive import _archive_photos
        from settings import Settings
        from unittest.mock import patch
        image=Path(__file__).resolve().parents[1]/'fixtures/photos/single_invoice.jpg'
        with patch('photo_archive.load_settings',return_value=Settings(account='butler@example.invalid')):
            old=_archive_photos([image],self.metadata,'legacy',explicit_instruction=True,drive=self.drive,sheets=self.sheets,state_dir=self.state,allowed_hashes={hashlib.sha256(image.read_bytes()).hexdigest()},synthetic=False,production=True)
        rows=json.loads(json.dumps(self.sheets.rows))
        new=self.archive(data=image.read_bytes())
        self.assertEqual(new['document_key'],old['document_key'])
        self.assertEqual(rows,self.sheets.rows)

    def test_possible_duplicate_flag_never_merges(self):
        first=self.archive()
        second=self.archive('different',data=b'different scan')
        self.assertEqual(second['possible_matches'],[first['document_key']])
        self.assertEqual(len(self.sheets.rows),2)

    def test_possible_invoice_normalizes_amount_and_issuer(self):
        first=self.archive()
        self.metadata=dict(self.metadata,issuer='Fictional  School.',amount='18.00')
        second=self.archive('normalized',data=b'another scan')
        self.assertEqual(second['possible_matches'],[first['document_key']])

    def test_partial_failures_reconcile_only_if_readback_exists(self):
        for target in ('upload','primary','source'):
            for committed in (False,True):
                with self.subTest(target=target,committed=committed):
                    self.setUp(); self.module(); self.sheets.migrate_sources(self.registry)
                    owner=self.drive if target=='upload' else self.sheets
                    attr={'upload':'create','primary':'append','source':'append_source'}[target]
                    original=getattr(owner,attr); calls=[]
                    def failing(*args):
                        if target=='upload' and not args[0].endswith(':eml'): return original(*args)
                        calls.append(1)
                        if committed: original(*args)
                        raise TimeoutError('PRIVATE')
                    setattr(owner,attr,failing)
                    with self.assertRaises(Closed): self.archive()
                    if committed: self.assertEqual(self.archive()['status'],'verified')
                    else:
                        with self.assertRaises(Closed): self.archive()
                    self.assertEqual(len(calls),1)

    def test_missing_resources_fail_without_create(self):
        self.module(); self.drive.items=[]
        with self.assertRaises(Closed): self.archive()
        self.assertEqual(self.drive.items,[])

    def test_duplicate_preserves_primary_link_order_despite_drive_listing_order(self):
        originals=[{'content':b'page1','name':'one.txt','mime':'text/plain'},{'content':b'page2','name':'two.txt','mime':'text/plain'}]
        first=self.archive(originals=originals)
        original=self.drive.children
        self.drive.children=lambda parent:list(reversed(original(parent)))
        self.assertEqual(first,self.archive(originals=originals))

    def test_new_primary_row_tamper_blocks_replay(self):
        self.archive(); self.sheets.rows[0][3]='tampered issuer'
        with self.assertRaises(Closed): self.archive()

    def test_notification_success_is_exactly_once(self):
        m=self.module(); result=self.archive(); calls=[]
        def send(r): calls.append(r); return {'verified':True,'message_id':'synthetic1'}
        first=m.notify(result['source_key'],self.state,send)
        self.assertEqual(first,m.notify(result['source_key'],self.state,send))
        self.assertEqual(len(calls),1)

    def test_upgraded_photo_path_dedupes_email(self):
        from photo_archive import _archive_photos
        from settings import Settings
        from unittest.mock import patch
        image=Path(__file__).resolve().parents[1]/'fixtures/photos/single_invoice.jpg'
        first=self.archive(data=image.read_bytes())
        with patch('photo_archive.load_settings',return_value=Settings(account='butler@example.invalid')):
            result=_archive_photos([image],self.metadata,'telegram-upgraded',explicit_instruction=True,drive=self.drive,sheets=self.sheets,state_dir=self.state,allowed_hashes={hashlib.sha256(image.read_bytes()).hexdigest()},synthetic=False,production=True,inbox_v04=True)
        self.assertEqual(first['document_key'],result['document_key'])
        self.assertEqual(len(self.sheets.rows),1)

    def test_notification_requires_verified_and_uncertain_not_retried(self):
        m=self.module(); calls=[]
        with self.assertRaises(Closed): m.notify('missing',self.state,lambda r:calls.append(r))
        result=self.archive(); key=result['source_key']
        def bad(r): calls.append(r); raise TimeoutError()
        with self.assertRaises(Closed): m.notify(key,self.state,bad)
        with self.assertRaises(Closed): m.notify(key,self.state,bad)
        self.assertEqual(len(calls),1)
