"""Executable OFFLINE integration demo. Supplied fixture metadata is NOT AI extraction."""
import base64
import hashlib
import json
import tempfile
from pathlib import Path
from inbox_intake import poll, prepare, finalize
from inbox_archive import SOURCE_HEADER, notify

ROOT=Path(__file__).resolve().parents[1]

class MemoryDrive:
    def __init__(self): self.items=[]
    def account(self): return 'butler@example.invalid'
    def create(self,key,name,mime,parent=None,content=None):
        ident='fake'+str(len(self.items)+1)
        self.items.append(dict(id=ident,key=key,name=name,mimeType=mime,parents=[parent] if parent else [],content=content,webViewLink='https://example.invalid/'+ident,appProperties={'sha256':hashlib.sha256(content).hexdigest()} if content is not None else {}))
        return ident
    def find(self,key): return [i for i in self.items if i['key']==key]
    def download(self,ident): return next(i['content'] for i in self.items if i['id']==ident)
    def by_hash(self,sha): return [i for i in self.items if i['appProperties'].get('sha256')==sha]
    def children(self,ident): return [i for i in self.items if i['parents']==[ident]]

class MemorySheets:
    def __init__(self): self.rows=[]; self.sources=[SOURCE_HEADER[:]]
    def read(self,ident): return [r[:] for r in self.rows]
    def append(self,ident,row): self.rows.append(row[:])
    def read_sources(self,ident): return [r[:] for r in self.sources]
    def append_source(self,ident,row): self.sources.append(row[:])

class MemoryGmail:
    def __init__(self): self.messages={n:(ROOT/'fixtures/emails'/f'{n}.eml').read_bytes() for n in ('pdf-forward','body-forward')}
    def account(self): return 'butler@example.invalid'
    def list_messages(self,query,page_token=None,max_results=50):
        ids=list(self.messages); start=int(page_token or 0)
        return {'messages':[{'id':i} for i in ids[start:start+max_results]],'nextPageToken':str(start+max_results) if start+max_results<len(ids) else None}
    def get_raw(self,ident): return {'id':ident,'raw':base64.urlsafe_b64encode(self.messages[ident]).decode(),'internalDate':'1796032800000'}


def run_demo():
    expected=json.loads((ROOT/'fixtures/emails/expected.json').read_text())
    with tempfile.TemporaryDirectory(prefix='inbox-v04-demo-') as tmp:
        home=Path(tmp); config=dict(account='butler@example.invalid',inbox_account='butler@example.invalid',allowlist=['parent@example.invalid'],start_after=1796000000,queue_dir=str(home/'queue'),state_dir=str(home/'state'))
        gmail=MemoryGmail(); drive=MemoryDrive(); sheets=MemorySheets()
        root=drive.create('photo-v03-production:root','Existing fictional archive','application/vnd.google-apps.folder')
        drive.create('photo-v03-production:registry','Existing fictional registry','application/vnd.google-apps.spreadsheet',root)
        batch=poll(config,gmail,page_size=1); runs=[]
        for path in batch['receipts']:
            prepared=prepare(config,path); assert prepared['status']=='awaiting_metadata'
            receipt=json.loads(Path(path).read_text())
            # Deliberately supplied oracle, never represented as agent extraction.
            decision={'version':'0.4','groups':[{'candidate_ids':[receipt['candidates'][0]['id']],'classification':'archive','metadata':expected[receipt['origin_id']]['metadata'] }]}
            if len(receipt['candidates'])>1:
                decision['groups'].append({'candidate_ids':[c['id'] for c in receipt['candidates'][1:]],'classification':'irrelevant','reason':'non_document'})
            result=finalize(config,path,decision,gmail,drive,sheets); assert result['status']=='verified'
            runs.append((path,decision,result))
        before=(len(drive.items),len(sheets.rows),len(sheets.sources)); deliveries=[]
        for path,decision,result in runs:
            assert finalize(config,path,decision,gmail,drive,sheets)==result
            from inbox_delivery import deliver
            pilot={'enabled':True,'real_documents_enabled':True,'account':config['account'],'group_id':'-123'}
            def sender(target,text):
                deliveries.append(target); return {'verified':True,'message_id':'fake-delivery-'+str(len(deliveries))}
            deliver(config,path,sender=sender,pilot=pilot)
            deliver(config,path,sender=sender,pilot=pilot)
        assert before==(len(drive.items),len(sheets.rows),len(sheets.sources))
        assert poll(config,gmail)['queued_count']==0
        assert poll(config,gmail)['notification_receipts']==[]
        return {'status':'verified_offline','messages':len(runs),'primary_rows':len(sheets.rows),'provenance_rows':len(sheets.sources)-1,'drive_resources':len(drive.items),'replay_new_writes':0,'fake_notifications':len(deliveries),'actual_ai_extraction':False,'remote_calls':0}

if __name__=='__main__': print(json.dumps(run_demo(),sort_keys=True))
