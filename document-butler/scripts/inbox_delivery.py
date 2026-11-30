"""Explicit migration and existing-Hermes delivery. Never called on import."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from butler import Closed,locked_state,save_ledger
from archive_shared import ArchiveSession
from inbox_archive import NS,SOURCE_HEADER,notify,FOLDER,SPREADSHEET
from inbox_intake import load_config,trusted,read_private,_ledger,encoded
from inbox_parse import digest


def hermes_send(target,message):
    # Installed supported CLI bootstraps its own interpreter and existing tool.
    # No message in argv, no token reads here, no provider response in diagnostics.
    try:
        result=subprocess.run([str(Path.home()/'.local/bin/hermes'),'send','--to',target,'--file','-','--json'],input=message,text=True,capture_output=True,timeout=90,check=False)
        response=json.loads(result.stdout)
        if result.returncode or response.get('success') is not True or any(response.get(k) for k in ('skipped','partial_success','delivery_unconfirmed','error')) or not response.get('message_id'): raise ValueError()
        return {'verified':True,'message_id':str(response['message_id'])}
    except Exception: raise Closed('Telegram server acknowledgement unavailable; reconcile') from None


def migrate(config,drive,sheets,expected_registry,approved):
    if approved is not True or drive.account()!=config['account']: raise Closed('Migration approval/account required')
    with locked_state(config['state_dir']) as directory:
        session=ArchiveSession(drive,directory,_ledger(directory))
        root=session.resource(NS+'root','Dobby Family Archive',FOLDER,existing_only=True)
        registry=session.resource(NS+'registry','Dobby Document Registry',SPREADSHEET,root['id'],existing_only=True)
        if registry['id']!=expected_registry: raise Closed('Approved registry mismatch')
        before=sheets.read(registry['id'])
        sheets.migrate_sources(registry['id'],authorized=True)
        if sheets.read(registry['id'])!=before or sheets.read_sources(registry['id'])[0]!=SOURCE_HEADER: raise Closed('Migration readback failed')
        return {'status':'verified','version':'0.4','primary_changes':False}


def format_confirmation(doc, metadata):
    import re
    from photo_archive import validate_metadata
    metadata = validate_metadata(metadata)
    def safe(value):
        value = re.sub(r'MEDIA\s*:', 'MEDIA\u2236', str(value), flags=re.I)
        value = value.replace('@', '@\u200b')
        value = re.sub(r'(?<!\w)/(?=[A-Za-z])', '/\u200b', value)
        return ' '.join(value.split())[:400]
    categories = {'Invoice':'Счёт','Insurance':'Страховой документ','Tax':'Налоговый документ','School':'Школьный документ','Home':'Документ по дому','Other':'Документ'}
    types = {k.lower():v for k,v in categories.items()}
    types.update({'invoice with receipt':'Счёт с квитанцией','receipt':'Квитанция','bill':'Счёт','statement':'Выписка','contract':'Договор'})
    kind = metadata['document_type']
    kind = types.get(kind.lower(), kind if re.search('[А-Яа-яЁё]',kind) else categories[metadata['category']])
    labels = {'category':'категория','document_type':'тип документа','issuer':'отправитель / организация','date':'дата документа','amount':'сумма','currency':'валюта','deadline':'срок','reference':'номер / ссылка','summary':'краткое содержание'}
    lines = ['Привет, Юля и Алекс! 👋', 'Получил письмо с документом, сохранил его в семейный архив и проверил запись.', 'Тип: ' + safe(kind)]
    for label, key in [('Отправитель / организация','issuer'),('Дата документа','date')]:
        if metadata[key]: lines.append(label + ': ' + safe(metadata[key]))
    if metadata['amount']: lines.append('Сумма: ' + safe(metadata['amount'] + ' ' + metadata['currency']))
    if metadata['deadline']: lines.append('Срок, указанный в документе: ' + safe(metadata['deadline']))
    if metadata['reference']: lines.append('Номер / ссылка: ' + safe(metadata['reference']))
    if metadata['summary']: lines.append('Кратко: ' + safe(metadata['summary']))
    if metadata['uncertain_fields']: lines.append('Нужно уточнить: ' + ', '.join(labels.get(k,'поле документа') for k in metadata['uncertain_fields']))
    if doc['possible_matches']: lines.append('Возможный дубликат: нужна проверка; документы не объединены.')
    lines.extend(['Оригиналы: ' + doc['folder_link'], 'Реестр: ' + doc['registry_link']])
    return '\n'.join(lines)


def deliver(config,receipt_path,*,sender=hermes_send,pilot=None):
    from integration.pilot_intake import load_config as load_pilot,runtime_home
    receipt,parsed=trusted(config,receipt_path)
    pilot=load_pilot(runtime_home()) if pilot is None else pilot
    if pilot.get('enabled') is not True or pilot.get('real_documents_enabled') is not True or pilot.get('account')!=config['account']: raise Closed('Approved family transport unavailable')
    import re
    group_id=str(pilot.get('group_id',''))
    if not re.fullmatch(r'-[1-9][0-9]*',group_id): raise Closed('Invalid existing family destination')
    folder=Path(receipt_path).parent
    raw=read_private(folder/'result.json'); result=json.loads(raw); decision=json.loads(read_private(folder/'decision.json'))
    with locked_state(config['state_dir']) as directory:
        ledger=_ledger(directory); record=ledger.get('inbox:messages',{}).get(receipt['origin_id'],{})
        if record.get('status') not in ('notification_pending','verified') or record.get('result_sha256')!=digest(raw) or result.get('status')!='verified': raise Closed('Whole receipt is not verified')
        if len(result['results'])!=sum(g['classification']=='archive' for g in decision['groups']): raise Closed('Pending document groups')
        for doc in result['results']:
            if ledger.get(doc['source_key']+':verified')!=doc: raise Closed('Unverified source result')
    archived_groups = [g for g in decision['groups'] if g['classification'] == 'archive']
    for doc, group in zip(result['results'], archived_groups):
        text = format_confirmation(doc, group['metadata'])
        notify(doc['source_key'],config['state_dir'],lambda value:sender('telegram:'+group_id,text))
    with locked_state(config['state_dir']) as directory:
        ledger=_ledger(directory)
        for doc in result['results']:
            if ledger.get(doc['source_key']+':notification',{}).get('status')!='sent': raise Closed('Notification incomplete')
        ledger['inbox:messages'][receipt['origin_id']]['status']='verified'; save_ledger(directory,ledger)
    return {'status':'sent','request_id':receipt['request_id'],'server_accepted':True,'user_read':False}


def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--config',required=True,type=Path)
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('notify'); p.add_argument('--receipt',required=True,type=Path)
    p=sub.add_parser('migrate-apply'); p.add_argument('--expected-registry-id',required=True); p.add_argument('--confirm-migration',action='store_true')
    args=parser.parse_args()
    try:
        config=load_config(args.config)
        if args.command=='notify': result=deliver(config,args.receipt)
        else:
            from google_clients import build_clients,GooglePhotoSheets
            if not args.confirm_migration: raise Closed('Explicit migration confirmation required')
            drive,sheets=build_clients(); result=migrate(config,drive,GooglePhotoSheets(sheets.service),args.expected_registry_id,args.confirm_migration)
        print(json.dumps(result)); return 0
    except Exception:
        print('{"status":"blocked","reason":"private_review_required"}'); return 1

if __name__=='__main__': raise SystemExit(main())
