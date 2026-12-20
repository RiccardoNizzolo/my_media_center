#!/usr/bin/env bash
# Run from a complete checkout; sources and configuration live beside this script.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset PYTHONPATH PYTHONHOME
script_directory="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec /usr/bin/python3 -I "$script_directory/src/install.py" "$@"
