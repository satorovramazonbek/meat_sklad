#!/usr/bin/env bash
# GoshtSklad (serversiz: baza + server qismi ichida) ni macOS/Linux'da Docker (Wine) ichida yig'ish.
#   bash tools/build_exe.sh   -> dist/GoshtSklad_Setup.exe (o'rnatuvchi) va dist/GoshtSklad.zip
#   VERSION=1.0.1 bash tools/build_exe.sh   -> versiya raqami bilan
# Papka (onedir) rejimi: har ochilishda vaqtinchalik papkaga yoyilmaydi — tez ochiladi.
# Apple Silicon Mac'da Rosetta 2 kerak: softwareupdate --install-rosetta --agree-to-license
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGE="${BUILD_IMAGE:-tobix/pywine:3.12}"
# Versiya bitta joyda: backend/app/version.py (VERSION=... berilsa, o'shani yozadi)
if [ -n "${VERSION:-}" ]; then
  sed -i.bak "s/^VERSION = .*/VERSION = \"$VERSION\"/" backend/app/version.py && rm -f backend/app/version.py.bak
fi
VERSION=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' backend/app/version.py)
echo "Versiya: $VERSION"
STAGE=build/exe
rm -rf "$STAGE" && mkdir -p "$STAGE" dist
cp desktop/main.py desktop/app.ico desktop/requirements.txt "$STAGE/"
rsync -a --exclude __pycache__ backend/app "$STAGE/"
rsync -a frontend "$STAGE/"
docker run --rm --platform linux/amd64 -v "$PWD/$STAGE:/src" -v "$PWD/dist:/src/dist" -w /src "$IMAGE" sh -eu -c '
  wine python -m pip install --disable-pip-version-check -q -r requirements.txt
  wine python -m PyInstaller --noconfirm --clean --onedir --windowed --noupx \
    --name GoshtSklad --icon app.ico --paths . \
    --add-data "frontend;frontend" \
    --collect-all webview --collect-submodules uvicorn --collect-submodules app \
    --hidden-import openpyxl --hidden-import sqlalchemy.dialects.sqlite \
    --exclude-module psycopg --exclude-module tkinter \
    --workpath build main.py
'
rm -f dist/GoshtSklad.exe dist/GoshtSklad.zip dist/GoshtSklad_Setup.exe dist/GoshtSklad_Setup_ulangan.exe dist/GoshtSklad/sync_preset.json
(cd dist && zip -qr -9 GoshtSklad.zip GoshtSklad)
# PRESET_FILE=/yo'l/sync_preset.json ({"url":..., "code":...}) -> bir martalik ulanish kodi joylangan o'rnatuvchi
#   (kod serverda: python -m app.services.enroll). O'rnatilgach o'zini o'chiradi; kod bir marta ishlaydi.
if [ -n "${PRESET_FILE:-}" ]; then cp "$PRESET_FILE" dist/GoshtSklad/sync_preset.json; fi

# O'rnatuvchi (NSIS, Linux konteynerda)
if ! docker image inspect gosht-nsis >/dev/null 2>&1; then
  printf 'FROM debian:bookworm-slim\nRUN apt-get update && apt-get install -y --no-install-recommends nsis && rm -rf /var/lib/apt/lists/*\n' \
    | docker build -q -t gosht-nsis -
fi
docker run --rm -v "$PWD:/src" gosht-nsis makensis -V2 -DROOT=/src -DVERSION="$VERSION" ${PRESET_FILE:+-DPRESET=1} /src/tools/installer.nsi
ls -lh dist/GoshtSklad_Setup*.exe dist/GoshtSklad.zip
if [ -n "${PRESET_FILE:-}" ]; then
  rm -f dist/GoshtSklad/sync_preset.json
  # oddiy (kodsiz) o'rnatuvchi ham
  docker run --rm -v "$PWD:/src" gosht-nsis makensis -V2 -DROOT=/src -DVERSION="$VERSION" /src/tools/installer.nsi
fi
# Tayyor o'rnatuvchilar loyiha ichidagi exe/ papkasiga (git'ga tushmaydi)
mkdir -p exe && cp dist/GoshtSklad_Setup*.exe exe/ && ls -lh exe/
