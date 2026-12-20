#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
VENV="$HERE/.venv"

find_python() {
    for candidate in python3 python; do
        if command -v "$candidate" >/dev/null 2>&1 \
            && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
            echo "$candidate"
            return 0
        fi
    done
    return 1
}

if [ ! -x "$VENV/bin/python" ]; then
    PYTHON="$(find_python)" || {
        echo "Python 3.10 or newer was not found." >&2
        echo "Install it from https://www.python.org/downloads/ and run this script again." >&2
        exit 1
    }
    "$PYTHON" -m venv "$VENV" || {
        echo "Could not create a virtual environment (on Debian/Ubuntu: sudo apt install python3-venv)." >&2
        rm -rf "$VENV"
        exit 1
    }
fi

if ! "$VENV/bin/python" -c "import pulp" 2>/dev/null; then
    "$VENV/bin/python" -m pip install --quiet -r "$HERE/requirements.txt"
fi

exec "$VENV/bin/python" "$HERE/puzzle_ilp.py" "$@"
