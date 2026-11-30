"""Family Inbox v0.4. No scheduler, authorization, or migration is run implicitly."""
import argparse
import json
from pathlib import Path
from inbox_intake import load_config, poll, prepare, finalize, read_private


def monitor_output(result):
    if result['queued_count']==0 and not result.get('notification_receipts'): return {'wakeAgent':False}
    return {'wakeAgent':True,'context':{'queued_count':result['queued_count'],'receipts':result['receipts'],'notification_receipts':result.get('notification_receipts',[]),'has_more':result['has_more']}}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path)
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('migrate-plan',help='offline schema plan only; never contacts Google')
    polling=sub.add_parser('poll'); polling.add_argument('--max-pages',type=int,default=5); polling.add_argument('--monitor',action='store_true')
    for name in ('prepare','process'):
        p=sub.add_parser(name); p.add_argument('--receipt',required=True,type=Path)
    p=sub.add_parser('finalize'); p.add_argument('--receipt',required=True,type=Path); p.add_argument('--metadata',required=True,type=Path)
    args=parser.parse_args(argv)
    try:
        if args.command=='migrate-plan':
            from inbox_archive import SOURCE_HEADER, SOURCE_TAB, NS
            result={'version':'0.4','tab':SOURCE_TAB,'header':SOURCE_HEADER,'archive_key':NS+'root','registry_key':NS+'registry','primary_changes':False,'remote_executed':False,'requires':'separate migration approval; unique existing resources; state lock; exact header readback'}
        else:
            if args.config is None: raise ValueError('Private config required')
            config=load_config(args.config)
            if args.command in ('prepare','process'): result=prepare(config,args.receipt)
            else:
                from inbox_gmail import build_gmail_client
                gmail=build_gmail_client(config['inbox_account'])
                if args.command=='poll':
                    result=poll(config,gmail,max_pages=args.max_pages)
                    if args.monitor: result=monitor_output(result)
                else:
                    from google_clients import build_clients, GooglePhotoSheets
                    drive,sheets=build_clients()
                    result=finalize(config,args.receipt,json.loads(read_private(args.metadata)),gmail,drive,GooglePhotoSheets(sheets.service))
        print(json.dumps(result,sort_keys=True)); return 0
    except Exception:
        # No provider response, sender address, body, metadata, or credential in logs.
        print(json.dumps({'status':'blocked','reason':'private_review_required'})); return 1

if __name__=='__main__': raise SystemExit(main())
