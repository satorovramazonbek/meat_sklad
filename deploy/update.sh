#!/bin/bash
# Yangilash:  sudo bash /opt/gosht-sklad/app/deploy/update.sh /root/gosht-sklad-server-X.Y.Z.tar.gz
# Baza (/opt/gosht-sklad/data) tegilmaydi; yangilashdan oldin nusxa olinadi. Dastur o'zi ham
# migratsiyadan oldin nusxa oladi. Xato bo'lsa eski kod app.prev da qoladi.
set -euo pipefail
ARCHIVE=${1:?arxiv yo\'lini bering}
BASE=/opt/gosht-sklad
TS=$(date +%Y%m%d_%H%M%S)

rm -rf "$BASE/app.new"; mkdir -p "$BASE/app.new"
tar -xzf "$ARCHIVE" -C "$BASE/app.new"
"$BASE/venv/bin/pip" install -q -r "$BASE/app.new/backend/requirements.txt"

BOT_WAS=$(systemctl is-active gosht-sklad-bot || true)   # bot faqat oldin ishlayotgan bo'lsa qayta yoqiladi
systemctl stop gosht-sklad-bot gosht-sklad-api
if [ -f "$BASE/data/meat.db" ]; then
  mkdir -p "$BASE/data/backups"
  "$BASE/venv/bin/python" -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()" \
    "$BASE/data/meat.db" "$BASE/data/backups/pre_update_$TS.db"
  chown -R gosht:gosht "$BASE/data"
  echo "Baza nusxasi: $BASE/data/backups/pre_update_$TS.db"
fi
rm -rf "$BASE/app.prev"
[ -d "$BASE/app" ] && mv "$BASE/app" "$BASE/app.prev"
mv "$BASE/app.new" "$BASE/app"
chown -R root:root "$BASE/app"; chmod -R a+rX "$BASE/app"

systemctl start gosht-sklad-api
for i in $(seq 1 20); do curl -fs http://127.0.0.1:8147/api/status >/dev/null && break; sleep 1; done
curl -fs http://127.0.0.1:8147/api/status; echo
if [ "$BOT_WAS" = "active" ]; then systemctl start gosht-sklad-bot; fi
echo "Tayyor."
