# DOJU: янги серверга жойлаш (домен билан)

Натижа: бот ва веб ойна `https://<сизнинг-домен>` да 24/7 ишлайди, база ўз серверингизда, HTTPS автоматик (Caddy).

## Нима керак
1. **Сервер** (VPS): Ubuntu 22.04 ёки 24.04, SSH орқали кириш (root ёки sudo), камида 1 ГБ хотира.
2. **Домен** ва унинг DNS созламаларига кириш.
3. Бот токени (`@BotFather`), Telegram ID'нгиз (`5421990729`).

## 1. DNS (2 минут, домен сайтида)
Доменнинг DNS бўлимида **A-ёзув** қўшинг: исм `@` (ёки `doju`), қиймат: **сервернинг IP манзили**. 5–30 дақиқада ишлай бошлайди.

## 2. Серверга киринг ва Docker ўрнатинг
```bash
ssh root@СЕРВЕР_IP
curl -fsSL https://get.docker.com | sh
ufw allow OpenSSH && ufw allow 80 && ufw allow 443 && ufw --force enable
```

## 3. Лойиҳани олинг
Репо хусусий бўлгани учун икки йўл бор:
- **Осон:** GitHub → Settings → Developer settings → Personal access tokens → ўқиш ҳуқуқли (Contents: read) токен олиб:
  ```bash
  git clone https://<ТОКЕН>@github.com/juraevdostonbek26-ship-it/-.git /opt/doju
  ```
  (токенни чатга ЁЗМАНГ, фақат серверда ишлатинг)
- **Хавфсизроқ:** сервердa `ssh-keygen -t ed25519`, `cat ~/.ssh/id_ed25519.pub` чиқишини репонинг Settings → Deploy keys га қўшинг, кейин `git clone git@github.com:juraevdostonbek26-ship-it/-.git /opt/doju`.

Кейин:
```bash
cd /opt/doju && git checkout claude/happy-carson-61yqi1
```

## 4. Созламалар (.env)
```bash
cd /opt/doju/deploy
cp .env.example .env
nano .env       # DOMAIN, TELEGRAM_BOT_TOKEN, ADMIN_ID, POSTGRES_PASSWORD ни тўлдиринг
```
- `DOMAIN` = домен (масалан `bot.doju.uz`), `https://` ёзилмайди.
- `POSTGRES_PASSWORD` = узун тасодифий матн (ўзингиз ўйлаб топинг).
- Токен ва пароллар фақат шу файлда қолади (GitHub'га юкланмайди).

## 5. Ишга тушириш
```bash
docker compose up -d --build
docker compose ps          # app, db, caddy "running/healthy" бўлиши керак
docker compose logs -f app # «вебхук ўрнатилди» ёзуви чиқиши керак (чиқиш: Ctrl+C)
```
Биринчи марта 2–4 дақиқа: образ қурилади ва HTTPS сертификат олинади.

## 6. Текшириш
1. Браузерда `https://<домен>/healthz` → `{"ok": true}`.
2. Ботга `/start`: жавоб келиши керак.
3. **BotFather → Bot Settings → Main App** (ёки Configure Mini App): манзилни `https://<домен>/app/` га алмаштиринг (Menu Button серверда автоматик ўзгаради).

## 7. Эски жойларни ўчиринг
- Render'даги `doju-eslatma` хизматини ўчиринг/тўхтатинг.
- cron-job.org даги `DOJU bot` вазифасини ўчиринг: энди керак эмас (сервер доим уйғоқ).

## 8. Эски (Neon) маълумотларни кўчириш — ихтиёрий
Агар Neon'даги эслатмалар керак бўлса:
```bash
docker run --rm postgres:16-alpine pg_dump "NEON_ҲАВОЛАСИ" > /tmp/neon.sql
docker compose exec -T db psql -U doju doju < /tmp/neon.sql
```
(Neon ҳаволаси — `KALITLAR.txt` даги `NEON_DOJU`; чатга ёзилмайди.) Агар фақат синов маълумотлари бўлса, шарт эмас.

## 9. Нусха ва янгилаш
```bash
chmod +x backup.sh update.sh
crontab -e     # қўшинг:  17 3 * * * /opt/doju/deploy/backup.sh
./update.sh    # янги версия чиққанда: кодни олиб, қайта ишга туширади (база сақланади)
```

## Муаммо бўлса
- `docker compose logs --tail 100 app` — хато матни (токен ва пароллар кўринмайди).
- «сертификат олинмади»: DNS ҳали тарқалмаган ёки 80/443 порт ёпиқ.
- Бот жавоб бермаса: токен нотўғри ёки эски сервер ҳали ишлаяпти (битта токен учун вебхук битта жойга боради).
