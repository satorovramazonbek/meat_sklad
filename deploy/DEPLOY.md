# Go'sht Sklad — serverga o'rnatish (Docker'siz: venv + systemd + mavjud nginx)

Bu yo'riqnoma serverdagi Claude uchun. Server: Ubuntu 22.04, tizim nginx'i 80/443 da, certbot bor.
Dastur 127.0.0.1:8147 da ishlaydi, tashqaridan faqat nginx (HTTPS) orqali kiriladi.

QOIDALAR:
- Boshqa saytlar, nginx konfiguratsiyalari, firewall, postgres, redis va boshqa servislarga TEGMA.
- `nginx -t` o'tmasa, reload QILMA.
- /etc/gosht-sklad.env ichini ekranga chiqarma (cat/grep qilma): u yerda maxfiy kalitlar va bot tokeni turadi.
  Bot tokenini so'rama va hech qayerga yozma; uni egasi o'zi kiritadi.
- Botni (8-qadam) egasi "kompyuterdagi bot to'xtatildi" demaguncha ishga tushirma.

`DOMEN` — egasi aytgan subdomen (masalan `sklad.ramazonbek.uz`). Arxiv: `/root/gosht-sklad-server-*.tar.gz`.

## 0. DNS
`dig +short DOMEN` → `37.140.216.113` qaytishi kerak. Qaytmasa, to'xta: egasi DNS panelda A-yozuv qo'shishi kerak
(DOMEN → 37.140.216.113). Yangilanishi 5–30 daqiqa olishi mumkin.

## 1. Tizim tayyorlash
```bash
apt-get install -y python3-venv          # bo'lsa, o'tkazib yuboriladi
id gosht 2>/dev/null || useradd --system --home-dir /opt/gosht-sklad --shell /usr/sbin/nologin gosht
mkdir -p /opt/gosht-sklad/app /opt/gosht-sklad/data
tar -xzf /root/gosht-sklad-server-*.tar.gz -C /opt/gosht-sklad/app
chown -R root:root /opt/gosht-sklad/app && chmod -R a+rX /opt/gosht-sklad/app
chown -R gosht:gosht /opt/gosht-sklad/data && chmod 750 /opt/gosht-sklad/data
python3 -m venv /opt/gosht-sklad/venv
/opt/gosht-sklad/venv/bin/pip install -q --upgrade pip
/opt/gosht-sklad/venv/bin/pip install -q -r /opt/gosht-sklad/app/backend/requirements.txt
```

## 2. Maxfiy sozlamalar fayli (kalitlar shu yerda yaratiladi, ekranga chiqmaydi)
```bash
umask 077
cat > /etc/gosht-sklad.env <<EOT
SECRET_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')
SYNC_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')
TELEGRAM_BOT_TOKEN=
WEBAPP_URL=https://DOMEN
# Sklad o'z bazasi bilan (do'kon exe'si ulanmaydi). Bo'sh qoldirilsa — do'kon+sklad sinxron rejimi.
ONLY_LOC=sklad
EOT
chmod 600 /etc/gosht-sklad.env
```

## 3. API servisini ishga tushirish
```bash
cp /opt/gosht-sklad/app/deploy/gosht-sklad-api.service /opt/gosht-sklad/app/deploy/gosht-sklad-bot.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now gosht-sklad-api
sleep 3; curl -s http://127.0.0.1:8147/api/status
```
Kutiladi: `"mode":"server"`, `"version":"1.2.5"`, `"needs_setup":true`. Xato bo'lsa: `journalctl -u gosht-sklad-api -n 50`.

## 4. Nginx + HTTPS
```bash
sed 's/DOMEN/<haqiqiy domen>/g' /opt/gosht-sklad/app/deploy/nginx-sklad.conf > /etc/nginx/sites-available/<haqiqiy domen>
ln -s /etc/nginx/sites-available/<haqiqiy domen> /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
certbot --nginx -d <haqiqiy domen> --redirect --non-interactive --agree-tos
curl -s https://<haqiqiy domen>/api/status
```
Port 8147 tashqariga ochilmaydi (faqat 127.0.0.1), shuning uchun ufw o'zgartirilmaydi.

## 5. Egasiga ayting (u o'zi bajaradi)
1. Bot tokenini kiritish: `sudo nano /etc/gosht-sklad.env` → `TELEGRAM_BOT_TOKEN=` qatoriga tokenni yozib saqlash.
2. Server kalitini ko'rish (birinchi admin va kompyuter sinxroni uchun kerak): `sudo grep ^SYNC_KEY /etc/gosht-sklad.env`
3. Kompyuterdagi sinov botini to'xtatish (Mac'dagi Claude'ga aytadi).

## 6. Token kiritilgach
```bash
systemctl restart gosht-sklad-api      # WebApp kirishini tekshirish uchun token kerak
```

## 7. Birinchi administrator
Egasi brauzerda `https://DOMEN` ni ochadi va administratorni yaratadi. Formada "Server kaliti (SYNC_KEY)"
so'raladi (kalitsiz hech kim admin bo'lib ololmaydi). Keyin Sozlamalar → "Telegram bot" bo'limida
egasi, sklad va do'kon uchun bot parollarini qo'yadi.

## 8. Bot (FAQAT egasi "kompyuterdagi bot to'xtatildi" degandan keyin)
```bash
systemctl enable --now gosht-sklad-bot
sleep 5; journalctl -u gosht-sklad-bot -n 20 --no-pager
```
Kutiladi: `Bot ishlayapti: @...`. `WEBAPP_URL https emas` yozuvi chiqmasligi kerak. `Conflict` (409) chiqsa,
boshqa joyda ham shu bot ishlayapti, demak kompyuterdagi bot hali to'xtatilmagan.

## 9. Hisobot (maxfiy qiymatlarsiz)
- `curl -s https://DOMEN/api/status` natijasi
- `systemctl is-active gosht-sklad-api gosht-sklad-bot`
- botning oxirgi 10 qator logi
- `df -h /` (bo'sh joy)

## Keyinchalik
- Yangilash: yangi arxivni /root ga qo'yib, `bash /opt/gosht-sklad/app/deploy/update.sh /root/<arxiv>.tar.gz`
  (baza tegilmaydi, oldin nusxa olinadi).
- Baza: `/opt/gosht-sklad/data/meat.db`. Kundalik nusxalar: `/opt/gosht-sklad/data/backups/` (dastur o'zi oladi).
- Loglar: `journalctl -u gosht-sklad-api -f`, `journalctl -u gosht-sklad-bot -f`.
