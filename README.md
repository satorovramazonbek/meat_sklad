# Go'sht Sklad — go'sht do'koni uchun ombor va kassa

**Serversiz ishlaydi.** Asosiy dastur va baza do'kondagi Windows kompyuterda (`GoshtSklad.exe`).
Internet kerak emas. Server va Telegram WebApp keyinroq ulanadi va ixtiyoriy.

```
 Do'kondagi Windows kompyuter                          VPS (keyinroq, ixtiyoriy)
 ┌───────────────────────────────┐   har N soatda     ┌───────────────────────────┐
 │ GoshtSklad.exe                │ ── nusxa ────────► │ onlayn nusxa (faqat       │◄── Telegram WebApp
 │  • kassa, ombor, qarzlar      │   (Sozlamalarda)   │ ko'rish) + bot            │    (@meatskladbot)
 │  • baza: SQLite (shu yerda)   │                    └───────────────────────────┘
 │  • 1-chek printeri (ESC/POS)  │
 │  • 2-yorliq printeri (TSPL)   │
 └───────────────────────────────┘
```

- **Exe:** ichida baza va server qismi bor. Ochiladi va darhol ishlaydi, server manzili so'ralmaydi.
  Ma'lumotlar `%APPDATA%\GoshtSklad\data` papkasida. Har kuni avtomatik zaxira nusxa olinadi
  (`data\backups`, oxirgi 30 kun saqlanadi).
- **Onlayn nusxa:** Sozlamalar → «Onlayn nusxa». Server manzili va kalit kiritiladi.
  Oraliq tanlanadi: qo'lda, 1, 3, 6, **12 (standart)**, 24 yoki 48 soat.
  Bazaning to'liq nusxasi yuboriladi. Internet bo'lmasa, 15 daqiqadan keyin qayta uriniladi.
- **Telegram WebApp:** admin panelning aynan o'zi, lekin **faqat ko'rish uchun**: bosh sahifa, sotuvlar,
  xaridorlar va qarzlar, tovarlar, hisobotlar. Yuqorida «Yangilangan: …» vaqti ko'rinadi.
  Kassa, kirim va tahrirlash faqat kompyuterdagi dasturda bo'ladi.

## Imkoniyatlar

- **Kassa:** tovar tugmalari, kategoriyalar, qidiruv, shtrix-kod skaneri. Miqdor **kg**, **gramm**,
  **summa bo'yicha** («50 ming so'mlik») yoki **dona** bilan kiritiladi. Narxni o'zgartirish mumkin
  (masalan, restoran uchun ulgurji narx). Chegirma va qaytim hisoblanadi. Tezkor tugmalar: F2 — kassa, F9 — to'lash.
- **Aralash to'lov:** naqd + karta + qarz. Masalan: Lavita restorani 50 kg mol go'shti oldi, jami 10 000 000.
  2 000 000 naqd, 1 500 000 karta, qolgan **6 500 000 qarzga** yoziladi. Har bir xarid naqd, karta, qarz,
  vaqt va sotuvchi bilan saqlanadi.
- **Xaridorlar (hamkorlar) va qarzlar:** restoran, kafe va boshqalar. Kartada har bir xarid va qarz to'lovi
  (naqd/karta) vaqti hamda qarz qoldig'i bilan ko'rinadi. Qarzni qisman yoki to'liq to'lash mumkin.
- **Ikki printer bir vaqtda:** sotuvda chek 1-printerdan, shtrix-kodli yorliqlar 2-printerdan **parallel** chiqadi.
- **Yorliq / shtrix-kod:** go'shtni tortib, og'irlik kodli EAN-13 yorliq chop etiladi. Kodi:
  `22 PLU(5) gramm(5) nazorat`. Yorliqda do'kon, tovar, og'irlik, 1 kg narxi, summa va sana bor.
  Kassada shu yorliq skanerlansa, tovar og'irligi bilan savatchaga tushadi. Bir nechta yorliqni navbatga qo'yib,
  hammasini birdan chiqarish mumkin.
- **Tovarlar va ombor:** kirim (o'rtacha tannarx hisoblanadi), hisobdan chiqarish, inventarizatsiya,
  har bir harakat tarixi, kam qolganlar ogohlantirishi.
- **Sotuvlar:** davr bo'yicha naqd, karta va qarz jamlari. Chekni qayta chop etish, bekor qilish:
  tovar omborga qaytadi, qarz yozuvi ham bekor bo'ladi.
- **Hisobotlar:** savdo, foyda, kassaga tushum (qarz to'lovlari bilan), tovarlar, sotuvchilar va kunlar bo'yicha.
  **Excel** eksport ham bor.
- **6 ta mavzu:** Yorug', Qog'oz (sepiya), Yashil, Qorong'i, Tungi ko'k, Kontrast. Shrift o'lchamini A−/A+ bilan
  o'zgartirish mumkin. Toza oq va qora ranglar ishlatilmagan, kontrast yumshoq.
- **Rollar:** administrator (hamma narsa) va sotuvchi (kassa, yorliq, sotuvlar, xaridorlar, qarz qabul qilish).

## 1. Desktop ilova — asosiysi

**Sensorli ekran:** sensorli monitorda dastur buni o'zi aniqlaydi: tugmalar kattalashadi, raqam kiritiladigan oynalarda
(miqdor, to'lov, qarz, kirim, yorliq) yonida numpad chiqadi, matn maydonlariga bosilganda ekran klaviaturasi ochiladi
(o', g' harflari bor). Oddiy klaviatura va skaner ham ishlayveradi. Sozlamalar → Ko'rinish → «Sensorli ekran»: Avtomatik / Yoqilgan / O'chirilgan.

`dist/GoshtSklad_Setup.exe` — o'rnatuvchi. Windows kompyuterda oching → «Keyingi» → «O'rnatish» → «Tayyor».
Administrator huquqi kerak emas. Rabochiy stolda va Pusk menyusida «Go'sht Sklad» belgisi paydo bo'ladi.
Yangi versiyani ham shu yo'l bilan o'rnatasiz: eskisining ustiga yoziladi, ma'lumotlar saqlanadi.
O'chirish: «Программы и компоненты» yoki Pusk → Go'sht Sklad → O'chirish. Baza `%APPDATA%\GoshtSklad` papkasida qoladi.
Muqobil variant: `dist/GoshtSklad.zip` (arxivdan chiqarib, `GoshtSklad.exe` ni ochish).
Muammo bo'lsa: `%APPDATA%\GoshtSklad\app.log` jurnaliga qarang.
Windows 10/11 da WebView2 bo'lishi kerak (odatda allaqachon o'rnatilgan).

## 2. Server: sklad, Telegram bot va WebApp

Ikki joy: **Do'kon** (kassa) va **Sklad**. Tovarlar ro'yxati umumiy, qoldig'i alohida. Sklad do'konni ta'minlaydi
(«Ko'chirish»), sklad o'zi ham sotadi. Dasturning yuqori qismidagi «Do'kon | Sklad» tugmasi qaysi joy bilan
ishlayotganingizni tanlaydi (kassa, kirim, sotuvlar, hisobot shu joy bo'yicha).

Baza ikki joyda turadi: kompyuterda va serverda. Kompyuter har 20 daqiqada (Sozlamalar → «Sinxron (server)»,
5 daqiqadan 2 soatgacha yoki qo'lda) server bilan **ikki tomonlama** sinxronlanadi: kompyuterdagi sotuv/kirim serverga,
Telegram'da qilingan sotuv, kirim, ko'chirish, narx o'zgarishlari kompyuterga keladi. Bir yozuv ikki joyda
o'zgarsa — keyingi o'zgarish yutadi. Qoldiq har doim harakatlardan qayta hisoblanadi, shuning uchun ikki tomonda
bir vaqtda sotilsa ham to'g'ri chiqadi. Telegram'dagi cheklar `T` harfi bilan raqamlanadi (T12).

**Kompyuterda sinash** (bot shu kompyuterdan ishlaydi, HTTPS shart emas — bot chat tugmalari orqali ishlaydi):

```bash
bash tools/run_server_local.sh      # server :8000 (APP_MODE=server, data/server) + bot, .env dagi token bilan
```

Dasturda: Sozlamalar → Sinxron → manzil `http://127.0.0.1:8000`, kalit = `.env` dagi `SYNC_KEY` → «Hozir sinxronlash».

**Botga kirish — parol bilan.** Sozlamalar → «Telegram bot»da uchta parol qo'yiladi:
Egasi (hammasini ko'radi), Sklad xodimi (faqat sklad), Do'kon sotuvchisi (faqat do'kon). Xodim botga `/start` yozib
parolni kiritadi — bot uni o'z ismi bilan foydalanuvchi qilib yozadi (kim nima qilgani ko'rinadi), parolli xabar
chatdan o'chiriladi, 5 marta xato — 15 daqiqa blok. Chiqarib yuborish: Foydalanuvchilar → «Faol» belgisini olish.

Bot menyusi: 🛒 Sotish (gramm: `500g`, boshqa narx: `2,5 75000`, 👤 xaridor tanlash), 📦 Qoldiq, 📥 Kirim (kimdan keldi),
🔁 Ko'chirish (kim olib ketdi), 📊 Bugun, 🧾 Sotuvlar (qayerda, kim sotdi, kimga — 🏢 firma / 👤 oddiy),
🚚 Harakatlar (kirim, ko'chirish, chiqim — 7 kun), 🏬 Joy (faqat egasida), 🚪 Chiqish.

**Xaridorlar:** 🏢 firma (restoran, kafe, hamkor) — doim qarzga olishi mumkin; 👤 oddiy xaridor — qarzga faqat
Sozlamalar → Telegram bot → «Oddiy xaridorga ham qarzga berish mumkin» yoqilgan bo'lsa.

**Rollar:** Egasi/administrator — hammasi; Mudir — kirim, chiqim, ko'chirish, sotish (o'z joyida);
Sotuvchi — sotish. Har bir xodimni «Faqat Sklad» yoki «Faqat Do'kon»ga bog'lash mumkin.

**Hostingda (Docker'siz, tavsiya):** `bash tools/make_deploy.sh` → `dist/gosht-sklad-server-<versiya>.tar.gz`;
o'rnatish va yangilash — `deploy/DEPLOY.md` (venv + systemd + mavjud nginx/certbot). Serverda birinchi admin
faqat server kaliti (SYNC_KEY) bilan yaratiladi.

**Hostingda (Docker bilan):**

```bash
cp .env.example .env      # SECRET_KEY, SYNC_KEY, TELEGRAM_BOT_TOKEN, WEBAPP_URL=https://domen
docker compose up -d --build
```

To'liq WebApp (dasturning o'zi Telegram ichida) uchun HTTPS kerak: domen va Caddy/nginx (`https://domen` → `localhost:8000`).
Kompyuterda sinxron manzilini `https://domen` ga almashtiring. Kompyuter ma'lumotlari birinchi sinxronda serverga to'liq o'tadi.

## 3. Exe yig'ish

**macOS / Linux'da, Docker ichida (Wine + Windows Python):**

```bash
bash tools/build_exe.sh                                   # dist/GoshtSklad.exe
```

**Windows kompyuterda:** `desktop\build.bat`

**Mac (Apple Silicon) uchun Docker sozlamasi** — bu kompyuterda shunday sozlangan:

```bash
softwareupdate --install-rosetta --agree-to-license   # Wine uchun shart (usiz exe yig'ilmaydi)
brew install colima docker docker-compose docker-buildx
colima start --cpu 4 --memory 6 --disk 60 --vm-type vz --vz-rosetta
brew services start colima                              # kompyuter yoqilganda o'zi ishga tushadi
```

`~/.colima/default/colima.yaml` da `docker: registry-mirrors: [https://mirror.gcr.io]` — Docker Hub sekin bo'lsa
obrazlar ko'zgudan tez yuklanadi. `~/.docker/config.json` da `cliPluginsExtraDirs: ["/opt/homebrew/lib/docker/cli-plugins"]`.

Sozlamalar → Printerlar bo'limida ikkita printer tanlanadi:

| | Printer | Til | Nima chiqaradi |
|---|---|---|---|
| 1 | Chek printeri (58/80 mm) | ESC/POS | sotuv cheki, xaridorning umumiy qarzi bilan |
| 2 | Yorliq printeri (XPrinter, Gprinter, TSC…) | TSPL | og'irlik shtrix-kodli yorliq |

Ikkalasi ham «Sinov» tugmasi bilan tekshiriladi. Yorliq o'lchami, tirqishi, quyuqligi va tarozi prefiksi
Sozlamalar → Yorliq va tarozi bo'limida o'zgartiriladi. Windows 10/11 da WebView2 o'rnatilgan bo'lishi kerak
(odatda allaqachon bor). Chop etish jurnali: `%APPDATA%\GoshtSklad\print.log`.

Brauzer yoki Telegram'da chek va yorliq tizimning chop etish oynasi orqali chiqadi.
To'g'ridan-to'g'ri RAW chop etish faqat exe'da ishlaydi.

## Mahalliy ishga tushirish (dasturchi uchun)

```bash
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
cd backend && ../.venv/bin/uvicorn app.main:app --reload --port 8000   # SQLite: data/meat.db
```

Test: `python tests/test_api.py` (SQLite) yoki `DATABASE_URL=postgresql+psycopg://... python tests/test_api.py`.

## Tuzilma

```
backend/app/
  main.py            FastAPI, panelni beradi (/ va /tg)
  models.py          jadvallar: users, products, stock_moves, customers, sales, sale_items, debt_payments
  routers/           auth+users, catalog, stock, sales, customers (qarz), reports (+Excel), system (sozlama, chop etish)
  services/          barcode (EAN-13 tarozi kodi), printers (ESC/POS chek, TSPL yorliq), settings
  seed.py            namunaviy ma'lumotlar
backend/bot.py       Telegram: faqat WebApp tugmasi
frontend/            panel (HTML/CSS/JS, yig'ishsiz): css/app.css — mavzular, js/pages/* — sahifalar
desktop/main.py      exe: oyna + ikki printerga parallel RAW chop etish
tools/build_exe.sh   Docker/Wine'da exe yig'ish
```
