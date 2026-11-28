#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
python="${LABELLENS_LABEL_PYTHON:-$root/.runtime/label/bin/python}"
if [[ "$python" != /* ]]; then python="$root/$python"; fi
if [[ ! -x "$python" ]]; then
    echo "The LabelLens Python environment is missing. Run bash setup_macos.sh first." >&2
    exit 1
fi
exec "$python" "$root/runtime/launch.py" "$@"
