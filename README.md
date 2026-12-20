# DOJU Эслатма Котиби

Telegram бот + веб ойна (Mini App): тўлов, ойлик, солиқ ва бошқа ишлар эслатмаси (UZ/RU). Бренд: **DOJU**.
Бот: `@eslatma_Kotibi_bot` · Канал: https://t.me/doju_eslatma

## Папкалар
| Папка / файл | Ичида нима |
|---|---|
| `eslatma_bot/` | КОД: `server.py` (вебхук сервер), `bot.py` (бот), `logic.py` (эслатма мантиғи), `webapi.py` (веб ойна API), `webapp/index.html` (веб ойна), `db.py` (Postgres), `texts.py` (UZ/RU матн), `Dockerfile`, тестлар |
| `deploy/` | Серверга жойлаш: `YANGI_SERVER.md` (қадамлар), `docker-compose.yml`, `.env.example` |
| `dizayn/` | Бренд ва дизайн: аватар, баннер, фонлар, овоз, сплеш иконка; `dizayn/video/` — видео ясаш кодлари |
| `LOYIHA_XARITASI.md` | ЯГОНА ХОТИРА: ҳолат, қарорлар, қолган ишлар, хатолар (ҳар чатда биринчи ўқилади) |
| `TALABLAR.md` | Dostonbek'нинг ҲАР талаби, ҳолати ва қандай текширилгани |
| `CLAUDE.md` | Доимий қоидалар (Claude учун) |
| `TADQIQOT.md`, `KANAL.md` | Ўхшаш ботлар тадқиқоти; Telegram канал тўплами |
| `render.yaml` | Эски Render созламаси (ҳозир ишлатилмайди) |

## Тест
```bash
cd eslatma_bot
pip install -r requirements.txt playwright
python3 run_tests.py             # мантиқ + бот + сервер + веб API (SQLite)
python3 test_webapp_browser.py   # веб ойна: ҳақиқий браузерда босиб текширади
TEST_PG_URL=postgresql://... python3 run_tests.py   # худди шу тестлар Postgres'да
```

## Ишга тушириш (маҳаллий, синов)
`TELEGRAM_BOT_TOKEN=... WEBHOOK_SECRET=... python3 server.py` (DATABASE_URL бўлмаса SQLite). Ҳақиқий сервер: `deploy/YANGI_SERVER.md`.

## Махфийлик
Токен, база пароли, калитлар ҲЕЧ ҚАЧОН код/репо/чатга ёзилмайди: фақат `.env` ёки хизматнинг махфий созламалари.
