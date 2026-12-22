#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

fail() { echo "HATA: $1" >&2; exit 1; }

command -v python3 >/dev/null || fail "Python 3.10+ bulunamadı: https://www.python.org/downloads/"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || fail "Python 3.10 veya üzeri gerekli."
command -v ffmpeg >/dev/null || fail "ffmpeg bulunamadı. macOS: brew install ffmpeg | Ubuntu: sudo apt install ffmpeg"

[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet --only-binary :all: -r requirements.txt

echo "Kurulum tamamlandı. Başlatmak için: ./run.sh"
