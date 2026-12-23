#!/usr/bin/env bash
# Skrót do install.sh --uninstall
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "$(readlink -f -- "$0")")" && pwd)
exec "$ROOT/install.sh" --uninstall "$@"
