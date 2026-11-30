#!/bin/sh
# Lightweight scheduler precheck; runtime reads only private operator policy.
set -eu
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$SCRIPT_DIR/../.venv/bin/python" "$SCRIPT_DIR/inbox_runtime.py" poll
