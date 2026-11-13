#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${KB_TEST_DB_URL:?Set KB_TEST_DB_URL to a disposable kb_test database before running integration tests}"
export KB_ALLOW_TEST_DB=1
exec bash scripts/kb-wsl.sh pytest tests -q "$@"
