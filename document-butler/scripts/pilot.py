#!/usr/bin/env python3
"""Manual single synthetic pilot. Default is local-only, never a Google write."""
import argparse
import json
import logging
from pathlib import Path
import sys
from butler import archive
from extract import extract_synthetic, SYNTHETIC_SHA256
from google_clients import build_clients, private_home


def main(argv=None, *, client_factory=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--synthetic-pilot', action='store_true')
    parser.add_argument('--upload', action='store_true', help='Google writes; separate permission required')
    parser.add_argument('--confirm-upload', action='store_true', help='Confirm explicit authorization for this one synthetic pilot')
    args = parser.parse_args(argv)
    if not args.synthetic_pilot:
        parser.error('Privacy gate closed. Only --synthetic-pilot is supported.')
    if args.upload and not args.confirm_upload:
        parser.error('Upload needs explicit --confirm-upload authorization.')
    logging.disable(logging.CRITICAL)
    fixture = Path(__file__).resolve().parents[1] / 'fixtures/synthetic-invoice.pdf'
    try:
        metadata = extract_synthetic(fixture)
        if not args.upload:
            print(json.dumps({'status':'local-only', 'sha256':SYNTHETIC_SHA256, 'metadata':metadata}))
            return 0
        drive, sheets = (client_factory or build_clients)()
        result = archive(fixture, metadata, drive, sheets, private_home() / 'state', synthetic=True)
        print(json.dumps(result))
        return 0
    except Exception:
        # Exception strings may contain token/request/document data; never log them.
        print('Pilot stopped safely. Check isolated dependencies/authorization or reconcile pending writes. No success claimed.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
