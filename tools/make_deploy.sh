#!/bin/bash
# Server uchun arxiv: dist/gosht-sklad-server-<versiya>.tar.gz  (.env, data, build, dist kirmaydi)
set -euo pipefail
cd "$(dirname "$0")/.."
V=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' backend/app/version.py)
OUT=dist/gosht-sklad-server-$V.tar.gz
mkdir -p dist
COPYFILE_DISABLE=1 tar --no-xattrs -czf "$OUT" \
  --exclude='__pycache__' --exclude='*.pyc' --exclude='.DS_Store' --exclude='._*' --exclude='.env' \
  backend/app backend/bot.py backend/requirements.txt frontend deploy README.md
echo "$OUT"; ls -lh "$OUT"
