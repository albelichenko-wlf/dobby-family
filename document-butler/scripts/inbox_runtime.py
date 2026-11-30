"""Restricted production inbox entry point; private operator config only."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from inbox_intake import read_private


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('poll')
    for name in ('prepare', 'process', 'finalize', 'notify'):
        command = sub.add_parser(name)
        command.add_argument('--receipt', required=True)
        if name == 'finalize':
            command.add_argument('--metadata', required=True)
    args = parser.parse_args(argv)
    try:
        home = Path(os.environ.get('HERMES_HOME', str(Path.home()/'.hermes')))
        config_path = home/'family-inbox/config.json'
        config = json.loads(read_private(config_path))
        if config.get('enabled') is not True:
            if args.command == 'poll':
                print(json.dumps({'wakeAgent': False}))
                return 0
            raise ValueError()
        account = config.get('account')
        if not isinstance(account, str) or not account:
            raise ValueError()
        env = os.environ.copy()
        env['DOBBY_DOCUMENT_ACCOUNT'] = account
        script = 'inbox_delivery.py' if args.command == 'notify' else 'inbox.py'
        child = [sys.executable, str(Path(__file__).with_name(script)), '--config', str(config_path), args.command]
        if args.command == 'poll':
            child += ['--max-pages', '1', '--monitor']
        else:
            child += ['--receipt', args.receipt]
            if args.command == 'finalize':
                child += ['--metadata', args.metadata]
        return subprocess.run(child, env=env, check=False).returncode
    except Exception:
        print(json.dumps({'status':'blocked','reason':'private_review_required'}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
