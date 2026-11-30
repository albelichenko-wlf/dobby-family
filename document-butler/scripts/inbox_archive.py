"""Email/Telegram originals share one ledger, archive, and 13-cell registry."""
import json
from butler import Closed, locked_state
from archive_shared import ArchiveSession
from inbox_parse import digest
from photo_archive import FIELDS, FOLDER, SPREADSHEET, validate_metadata

NS='photo-v03-production:'
SOURCE_TAB='Sources_v04'
SOURCE_HEADER=['SourceKey','Source','OriginID','Forwarder','OriginalSenderUnverified','Hashes','EML','Body','PossibleMatches','Version','DocumentKey','Provenance']


def archive_documents(originals,metadata,origin_id,*,source,drive,sheets,state_dir,expected_account,
                      envelope=None,body=None,forwarder='',original_sender='',provenance='unverified'):
    metadata=validate_metadata(metadata)
    if source not in ('Email','Telegram') or not originals or len(originals)>20 or not origin_id:
        raise Closed('Invalid source')
    if drive.account()!=expected_account: raise Closed('Account verification failed')
    hashes=[digest(i['content']) for i in originals]
    source_key=NS+'source:'+digest((source+':'+origin_id).encode())
    doc_key=NS+'doc:'+digest((source+':'+origin_id).encode())
    fingerprint=digest(json.dumps([hashes,metadata,digest(envelope or b''),digest(body or b''),forwarder,original_sender,provenance],sort_keys=True).encode())
    with locked_state(state_dir) as directory:
        path=directory/'ledger.json'; ledger=json.loads(path.read_text()) if path.exists() else {}
        session=ArchiveSession(drive,directory,ledger)
        root=session.resource(NS+'root','Dobby Family Archive',FOLDER,existing_only=True)
        registry=session.resource(NS+'registry','Dobby Document Registry',SPREADSHEET,root['id'],existing_only=True)
        sources=sheets.read_sources(registry['id'])
        if not sources or sources[0]!=SOURCE_HEADER: raise Closed('Versioned migration required')
        request=source_key+':request'
        if request in ledger and ledger[request]!=fingerprint: raise Closed('Submission changed')
        ledger[request]=fingerprint; session.save()
        primary=sheets.read(registry['id'])
        if any(len(r)!=13 for r in primary) or len({r[0] for r in primary})!=len(primary):
            raise Closed('Malformed primary registry')
        # Hash metadata locates candidates; downloaded bytes and complete row link
        # multisets prove the document, not merely one shared attachment.
        folders=set()
        for sha in set(hashes):
            for item in drive.by_hash(sha):
                if not item.get('trashed'):
                    folders.update(item.get('parents',[]))
        matches=[]
        for candidate in primary:
            found=drive.find(candidate[0])
            if len(found)!=1 or found[0]['id'] not in folders: continue
            folder_candidate=found[0]
            if folder_candidate.get('parents')!=[root['id']]: raise Closed('Duplicate folder outside archive')
            children=drive.children(folder_candidate['id'])
            links=json.loads(candidate[11])
            originals_found=[i for i in children if i.get('webViewLink') in links and not i.get('trashed')]
            if sorted(i['webViewLink'] for i in originals_found)!=sorted(links): raise Closed('Duplicate originals incomplete')
            originals_found.sort(key=lambda item: links.index(item['webViewLink']))
            verified_hashes=[]
            for item in originals_found:
                actual=digest(drive.download(item['id']))
                if item.get('appProperties',{}).get('sha256')!=actual: raise Closed('Duplicate checksum mismatch')
                verified_hashes.append(actual)
            if sorted(verified_hashes)==sorted(hashes): matches.append((candidate,folder_candidate,originals_found))
        # Existing historical duplicates are ambiguous: never arbitrarily choose.
        if len(matches)>1: raise Closed('Ambiguous exact duplicate')
        mapping=ledger.get(source_key+':document')
        if mapping and (not matches or matches[0][0][0]!=mapping): raise Closed('Prior document changed')
        if matches:
            row,folder,files=matches[0]; doc_key=row[0]
            if row[12]!=folder['webViewLink']: raise Closed('Duplicate folder link mismatch')
            # Freeze the entire existing row for subsequent replay verification.
            frozen=ledger.get(source_key+':primary')
            if frozen is not None and frozen!=row: raise Closed('Duplicate row changed')
            ledger[source_key+':primary']=row
        else:
            folder=session.resource(doc_key,'Document '+doc_key[-16:],FOLDER,root['id'])
            files=[]
            for index,item in enumerate(originals):
                files.append(session.resource(doc_key+':page:'+str(index+1),item['name'],item['mime'],folder['id'],item['content']))
            row=[doc_key]+[metadata[f] for f in FIELDS]+[json.dumps(metadata['uncertain_fields']),json.dumps([i['webViewLink'] for i in files]),folder['webViewLink']]
            ledger[source_key+':primary']=row; session.save()
            session.row(doc_key+':row',row,lambda:sheets.read(registry['id']),lambda r:sheets.append(registry['id'],r))
        ledger[source_key+':primary']=row
        ledger[source_key+':document']=doc_key; session.save()
        def signature(values):
            import re
            from decimal import Decimal, InvalidOperation
            clean=lambda value: re.sub(r'[^\w]','',str(value).casefold())
            try: amount=str(Decimal(values['amount']).normalize()) if values['amount'] else ''
            except InvalidOperation: amount=''
            return (clean(values['issuer']),clean(values['reference']),amount,clean(values['currency']))
        sig=signature(metadata)
        possible=[r[0] for r in primary if r[0]!=doc_key and all(sig) and signature(dict(zip(FIELDS,r[1:10])))==sig]
        # Preserve the first review decision as later entries must not mutate provenance.
        possible=ledger.setdefault(source_key+':possible',possible); session.save()
        eml=body_item=None
        if envelope is not None: eml=session.resource(source_key+':eml','received.eml','message/rfc822',folder['id'],envelope)
        if body is not None: body_item=session.resource(source_key+':body','body.txt','text/plain',folder['id'],body)
        source_row=[source_key,source,origin_id,forwarder,original_sender,json.dumps(hashes),eml['webViewLink'] if eml else '',body_item['webViewLink'] if body_item else '',json.dumps(possible),'0.4',doc_key,provenance]
        session.row(source_key+':row',source_row,lambda:sheets.read_sources(registry['id'])[1:],lambda r:sheets.append_source(registry['id'],r))
        result=dict(status='verified',document_key=doc_key,summary=metadata['summary'],uncertain_fields=metadata['uncertain_fields'],image_links=[i['webViewLink'] for i in files],file_ids=[i['id'] for i in files],folder_link=folder['webViewLink'],registry_link=registry['webViewLink'],registry_id=registry['id'],source_key=source_key,possible_matches=possible)
        ledger[source_key+':verified']=result; session.save()
        return result


def notify(source_key,state_dir,sender):
    """Injected Hermes sender must return a server-acknowledged delivery ID.

    Uncertain transport is never blindly retried. Delivery reconciliation is manual.
    """
    with locked_state(state_dir) as directory:
        from butler import save_ledger
        path=directory/'ledger.json'; ledger=json.loads(path.read_text()) if path.exists() else {}
        result=ledger.get(source_key+':verified')
        if not result or result.get('status')!='verified': raise Closed('Notification requires verification')
        key=source_key+':notification'; status=ledger.get(key)
        if isinstance(status,dict) and status.get('status')=='sent': return status
        if status is not None: raise Closed('Notification uncertain; reconcile before retry')
        ledger[key]={'status':'pending'}; save_ledger(directory,ledger)
        try:
            delivery=sender(result)
            if not isinstance(delivery,dict) or delivery.get('verified') is not True or not delivery.get('message_id'): raise ValueError()
        except Exception:
            ledger[key]={'status':'uncertain'}; save_ledger(directory,ledger)
            raise Closed('Notification uncertain; reconcile before retry') from None
        ledger[key]={'status':'sent','message_id':delivery['message_id']}; save_ledger(directory,ledger)
        return ledger[key]
