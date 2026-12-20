"""Мантиқ: база (SQLite), эслатма жадвали, қайта эслатиш алгоритми. Telegram'га боғлиқ эмас."""
import calendar, json, os, re, sqlite3, time
from datetime import date, datetime, timedelta, timezone

MAX_REMINDERS = 100
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(user_id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL,
  tz REAL NOT NULL DEFAULT 5, repeat_h REAL NOT NULL DEFAULT 0.016667, quiet_start INTEGER NOT NULL DEFAULT 22,
  quiet_end INTEGER NOT NULL DEFAULT 7, lang TEXT, panel_mid INTEGER, anchor_mid INTEGER, anchor_lang TEXT, digest_hour INTEGER, digest_date TEXT, digest_mid INTEGER, blocked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
  title TEXT NOT NULL, freq TEXT NOT NULL, day INTEGER, date TEXT, hhmm TEXT NOT NULL DEFAULT '09:00',
  lead_days INTEGER NOT NULL DEFAULT 0, amount TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1,
  times TEXT, created_ts REAL NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_rem_user ON reminders(user_id);
CREATE TABLE IF NOT EXISTS occ(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
  reminder_id INTEGER NOT NULL, due TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
  next_ts REAL NOT NULL, sent_count INTEGER NOT NULL DEFAULT 0, card_mid INTEGER, UNIQUE(reminder_id, due));
CREATE TABLE IF NOT EXISTS conv(user_id INTEGER PRIMARY KEY, step TEXT NOT NULL, data TEXT NOT NULL, ts REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, text TEXT NOT NULL,
  ts REAL NOT NULL, sent INTEGER NOT NULL DEFAULT 0, done INTEGER NOT NULL DEFAULT 0);
"""
USER_TABLES = ("occ", "reminders", "conv", "feedback", "users")
FEEDBACK_PER_DAY = 5


def connect(path):
    """path — SQLite файли ёки postgres://… манзили (Neon). Тестда TEST_PG_URL бўлса, ўша тоза Postgres базаси ишлатилади."""
    url = os.environ.get("TEST_PG_URL") or (path if str(path).startswith("postgres") else None)
    if url:
        from db import PgConn, to_pg_ddl
        conn = PgConn(url)
        if os.environ.get("TEST_PG_URL"):  # ҳар тест тоза базада бошланади (олдинги тестнинг очиқ уланишлари ёпилади)
            conn.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid()")
            conn.commit()
            for t in ("occ", "reminders", "conv", "feedback", "users", "meta"):
                conn.execute(f"DROP TABLE IF EXISTS {t}")
            conn.commit()
        ddl = to_pg_ddl
        cols = lambda t: {r[0] for r in conn.execute("SELECT column_name FROM information_schema.columns WHERE table_name=?", (t,))}
        new = False
    else:
        new = not os.path.exists(path)
        conn = sqlite3.connect(path, check_same_thread=False)  # сервер бир неча оқимдан, лекин LOCK орқали навбат билан
        conn.row_factory = sqlite3.Row
        ddl = lambda x: x
        cols = lambda t: {r[1] for r in conn.execute(f"PRAGMA table_info({t})")}
    conn.executescript(ddl(SCHEMA))
    for t, c, typ in (("users", "lang", "TEXT"), ("users", "panel_mid", "INTEGER"), ("users", "anchor_mid", "INTEGER"), ("users", "anchor_lang", "TEXT"), ("users", "digest_hour", "INTEGER"), ("users", "digest_date", "TEXT"), ("users", "digest_mid", "INTEGER"), ("conv", "ts", "REAL NOT NULL DEFAULT 0"), ("occ", "card_mid", "INTEGER"), ("reminders", "times", "TEXT"), ("reminders", "created_ts", "REAL NOT NULL DEFAULT 0"), ("feedback", "done", "INTEGER NOT NULL DEFAULT 0"), ("users", "blocked", "INTEGER NOT NULL DEFAULT 0")):
        if c not in cols(t):  # эски базани йўқотмасдан янгилаш
            conn.execute(f"ALTER TABLE {t} ADD COLUMN {c} {ddl(typ)}")
    if not conn.execute("SELECT 1 FROM meta WHERE k='rep_1min'").fetchone():  # 2026-10-17: стандарт такрор 3 соат → 1 дақиқа (барча учун)
        conn.execute("UPDATE users SET repeat_h=0.016667 WHERE repeat_h=3")
        conn.execute("INSERT INTO meta VALUES('rep_1min','1')")
    conn.commit()
    if new:
        os.chmod(path, 0o600)  # базани фақат эгаси ўқийди
    return conn


# ---------- вақт ----------
def local_dt(u, now):
    return datetime.fromtimestamp(now, timezone.utc).replace(tzinfo=None) + timedelta(hours=u["tz"])


def to_ts(u, naive_local):
    return (naive_local - timedelta(hours=u["tz"])).replace(tzinfo=timezone.utc).timestamp()


def at(u, d, hhmm):
    h, m = map(int, hhmm.split(":"))
    return to_ts(u, datetime(d.year, d.month, d.day, h, m))


def in_quiet(hour, qs, qe):
    return (hour >= qs or hour < qe) if qs > qe else (qs <= hour < qe)


# ---------- фойдаланувчи ----------
def ensure_user(conn, uid, chat_id):
    conn.execute("INSERT INTO users(user_id, chat_id) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET chat_id=excluded.chat_id, blocked=0", (uid, chat_id))
    conn.commit()
    return get_user(conn, uid)


def get_user(conn, uid):
    return conn.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()


def set_user(conn, uid, **kw):
    for k in kw:
        assert k in ("lang", "tz", "repeat_h", "quiet_start", "quiet_end", "blocked", "panel_mid", "anchor_mid", "anchor_lang", "digest_hour", "digest_date", "digest_mid")
    conn.execute("UPDATE users SET " + ",".join(f"{k}=?" for k in kw) + " WHERE user_id=?", (*kw.values(), uid))
    conn.commit()


def delete_user_data(conn, uid):
    for t in USER_TABLES:
        conn.execute(f"DELETE FROM {t} WHERE user_id=?", (uid,))
    conn.commit()


# ---------- асосчига хат ----------
def add_feedback(conn, uid, text, now):
    """Хатни сақлайди; кунига FEEDBACK_PER_DAY тадан ортиқ бўлмайди. id ёки None (лимит/бўш матн)."""
    text = (text or "").replace("\x00", "").strip()[:1000]
    if not text:
        return None
    n = conn.execute("SELECT COUNT(*) FROM feedback WHERE user_id=? AND ts>?", (uid, now - 86400)).fetchone()[0]
    if n >= FEEDBACK_PER_DAY:
        return None
    cur = conn.execute("INSERT INTO feedback(user_id, text, ts) VALUES(?,?,?)", (uid, text, now))
    conn.commit()
    return cur.lastrowid


def unsent_feedback(conn):
    return conn.execute("SELECT id, text FROM feedback WHERE sent=0 ORDER BY id LIMIT 20").fetchall()


def mark_feedback_sent(conn, fid):
    conn.execute("UPDATE feedback SET sent=1 WHERE id=?", (fid,))
    conn.commit()


# ---------- суҳбат ҳолати ----------
def get_conv(conn, uid, now=None, ttl=1800):
    """Ярим қолган оқим 30 дақиқадан кейин эскиради (қоралама ўчади)."""
    r = conn.execute("SELECT step, data, ts FROM conv WHERE user_id=?", (uid,)).fetchone()
    if not r:
        return None, {}
    if now is not None and now - r["ts"] > ttl:
        clear_conv(conn, uid)
        return None, {}
    return r["step"], json.loads(r["data"])


def set_conv(conn, uid, step, data, now=None):
    conn.execute("INSERT INTO conv(user_id, step, data, ts) VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET step=excluded.step, data=excluded.data, ts=excluded.ts", (uid, step, json.dumps(data, ensure_ascii=False), now if now is not None else time.time()))
    conn.commit()


def clear_conv(conn, uid):
    conn.execute("DELETE FROM conv WHERE user_id=?", (uid,))
    conn.commit()


# ---------- парсерлар ----------
def clean(s, n):
    return re.sub(r"\s+", " ", (s or "").replace("\x00", "")).strip()[:n]


def parse_int(s, lo, hi):
    s = (s or "").strip()
    return int(s) if s.isdigit() and lo <= int(s) <= hi else None


def parse_hours(s):
    try:
        h = float((s or "").strip().replace(",", "."))
    except ValueError:
        return None
    return h if 0.1 <= h <= 72 else None


def parse_time(s):
    m = re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?", (s or "").strip())
    if not m:
        return None
    h, mi = int(m[1]), int(m[2] or 0)
    return f"{h:02d}:{mi:02d}" if h < 24 and mi < 60 else None


# ---------- эслатмалар ----------
def times_of(r):
    return sorted({t for t in (r["times"] or r["hhmm"] or "09:00").split(",") if t})


def add_reminder(conn, uid, d, now=None):
    if conn.execute("SELECT COUNT(*) FROM reminders WHERE user_id=?", (uid,)).fetchone()[0] >= MAX_REMINDERS:
        return None
    times = sorted(set(d.get("times") or ["09:00"]))
    cur = conn.execute(
        "INSERT INTO reminders(user_id,title,freq,day,date,hhmm,lead_days,amount,times,created_ts) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (uid, clean(d["title"], 80), d["freq"], d.get("day"), d.get("date"), times[0], d.get("lead", 0), clean(d.get("amount", ""), 40), ",".join(times), now or time.time()))
    conn.commit()
    return cur.lastrowid


def own_reminder(conn, uid, rid):
    return conn.execute("SELECT * FROM reminders WHERE id=? AND user_id=?", (rid, uid)).fetchone()


def own_occ(conn, uid, oid):
    return conn.execute("SELECT * FROM occ WHERE id=? AND user_id=?", (oid, uid)).fetchone()


def dues_near(r, today):
    f = r["freq"]
    if f == "once":
        return [date.fromisoformat(r["date"])]
    if f == "daily":
        return [today, today + timedelta(days=1)]
    if f == "every":  # ҳар N кунда: бошланиш санасидан N кун оралиқда (N = day, бошланиш = date)
        n, first = max(1, int(r["day"])), date.fromisoformat(r["date"])
        d0 = first if today <= first else first + timedelta(days=-(-(today - first).days // n) * n)
        return [d0, d0 + timedelta(days=n)]
    if f == "weekly":
        return [today + timedelta(d) for d in range(8) if (today + timedelta(d)).weekday() == r["day"]]
    out, y, m = [], today.year, today.month
    for _ in range(2):
        out.append(date(y, m, min(r["day"], calendar.monthrange(y, m)[1])))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def next_due(r, today):
    c = [d for d in dues_near(r, today) if d >= today]
    return min(c) if c else None


def first_fire(u, r, due, now, created):
    """Муддат (due) учун биринчи эслатма вақти (ts). Яратилгандан олдинги вақтлар ўтказиб юборилади."""
    times = times_of(r)
    today = local_dt(u, now).date()
    cdate = local_dt(u, created).date() if created > 0 else date.min
    d = max(due - timedelta(days=r["lead_days"]), cdate)
    while d <= due:
        for t in times:
            ts = at(u, d, t)
            if ts >= created:
                return ts
        d += timedelta(days=1)
    return None


def next_fire(conn, uid, r, now):
    """Шу эслатманинг энг яқин келажакдаги вақти (кўрсатиш учун)."""
    u = get_user(conn, uid)
    best = None
    for due in dues_near(r, local_dt(u, now).date()):
        ts = first_fire(u, r, due, now, now)
        if ts is not None and (best is None or ts < best):
            best = ts
    return best


def sync(conn, now):
    """Муддати яқинлашган эслатмалар учун вазифа (occ) яратади."""
    for u in conn.execute("SELECT * FROM users").fetchall():
        today = local_dt(u, now).date()
        for r in conn.execute("SELECT * FROM reminders WHERE user_id=? AND active=1", (u["user_id"],)).fetchall():
            if r["freq"] == "daily":
                conn.execute("UPDATE occ SET status='missed' WHERE reminder_id=? AND due<? AND status='pending'", (r["id"], today.isoformat()))
            for due in dues_near(r, today):
                if not (due - timedelta(days=r["lead_days"]) <= today <= due):
                    continue
                if conn.execute("SELECT 1 FROM occ WHERE reminder_id=? AND due=?", (r["id"], due.isoformat())).fetchone():
                    continue
                ts = first_fire(u, r, due, now, r["created_ts"])
                conn.execute("INSERT INTO occ(user_id,reminder_id,due,status,next_ts) VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING",
                             (u["user_id"], r["id"], due.isoformat(), "pending" if ts is not None else "missed", ts if ts is not None else now))
    cutoff = (datetime.fromtimestamp(now, timezone.utc).date() - timedelta(days=8)).isoformat()
    conn.execute("UPDATE occ SET status='missed' WHERE status='pending' AND due < ?", (cutoff,))
    conn.commit()


def next_after_send(x, times, now):
    """Юборгандан кейин навбатдаги эслатма: бугунги қолган вақтлар, сўнг такрор, сўнг эртанги биринчи вақт."""
    loc = local_dt(x, now)
    later = [ts for ts in (at(x, loc.date(), t) for t in times) if ts > now + 60]
    if later:
        return min(later)
    if x["repeat_h"] > 0:
        nag = now + x["repeat_h"] * 3600
        nl = local_dt(x, nag)
        if nl.date() == loc.date() and not in_quiet(nl.hour, x["quiet_start"], x["quiet_end"]):
            return nag
    return at(x, loc.date() + timedelta(days=1), times[0])


def pop_due(conn, now):
    """Ҳозир юбориладиган хабарлар. Навбатдаги вақтни ЮБОРИШДАН ОЛДИН ёзади (иккилаб кетмасин)."""
    rows = conn.execute(
        "SELECT o.id oid, o.user_id, o.due, o.sent_count, o.card_mid, r.title, r.amount, r.hhmm, r.times, r.freq, u.chat_id, u.tz, u.repeat_h, u.quiet_start, u.quiet_end, u.lang "
        "FROM occ o JOIN reminders r ON r.id=o.reminder_id JOIN users u ON u.user_id=o.user_id "
        "WHERE o.status='pending' AND o.next_ts<=? AND r.active=1 AND u.blocked=0", (now,)).fetchall()
    out = []
    for x in rows:
        conn.execute("UPDATE occ SET next_ts=?, sent_count=sent_count+1 WHERE id=?", (next_after_send(x, times_of(x), now), x["oid"]))
        out.append({**dict(x), "days_left": (date.fromisoformat(x["due"]) - local_dt(x, now).date()).days})
    conn.commit()
    return out


def next_wake(conn, now):
    """Бот базага қачон қайтиб қарашини ҳисоблайди (барча иш шу вақтгача кутади): энг яқин эслатма, маҳаллий ярим тун
    (янги кун учун sync), кунлик хулоса соати, ва камида ҳар 30 дақиқада. Шунда база керак бўлмаса ухлайди (Neon бепул соатлари тежалади)."""
    cands = [now + 1800]
    m = conn.execute("SELECT MIN(o.next_ts) FROM occ o JOIN reminders r ON r.id=o.reminder_id JOIN users u ON u.user_id=o.user_id "
                     "WHERE o.status='pending' AND r.active=1 AND u.blocked=0").fetchone()[0]
    if m is not None:
        cands.append(m)
    for (tz,) in [tuple(r) for r in conn.execute("SELECT DISTINCT tz FROM users").fetchall()]:
        loc = local_dt({"tz": tz}, now)
        cands.append(to_ts({"tz": tz}, datetime(loc.year, loc.month, loc.day) + timedelta(days=1)) + 30)
    if conn.execute("SELECT COUNT(*) FROM users WHERE digest_hour IS NOT NULL AND blocked=0").fetchone()[0]:
        cands.append(now - now % 3600 + 3600 + 5)
    conn.commit()  # ўқиш транзакцияси очиқ қолмасин (бошқа жараёнларнинг базани ўзгартиришига тўсқинлик қилмайди)
    return min(cands)


def mark_done(conn, uid, oid):
    cur = conn.execute("UPDATE occ SET status='done' WHERE id=? AND user_id=?", (oid, uid))
    conn.commit()
    return cur.rowcount == 1


def snooze(conn, uid, oid, now, hours=None, tomorrow=False):
    o = own_occ(conn, uid, oid)
    if not o or o["status"] != "pending":
        return None
    u = get_user(conn, uid)
    if tomorrow:
        r = conn.execute("SELECT * FROM reminders WHERE id=?", (o["reminder_id"],)).fetchone()
        ts = at(u, local_dt(u, now).date() + timedelta(days=1), times_of(r)[0])
    else:
        ts = now + hours * 3600
    conn.execute("UPDATE occ SET next_ts=? WHERE id=?", (ts, oid))
    conn.commit()
    return ts


def update_reminder(conn, uid, rid, d, now):
    """Таҳрирлаш. Фақат жадвал ўзгарса кутилаётган эслатмалар қайта ҳисобланади (ном/сумма ўзгарса — тегилмайди)."""
    r = own_reminder(conn, uid, rid)
    if not r:
        return False
    times = sorted(set(d.get("times") or times_of(r)))
    new = (d["freq"], d.get("day"), d.get("date"), d.get("lead", 0), ",".join(times))
    changed = (r["freq"], r["day"], r["date"], r["lead_days"], ",".join(times_of(r))) != new
    conn.execute("UPDATE reminders SET title=?, freq=?, day=?, date=?, hhmm=?, lead_days=?, amount=?, times=?" + (", created_ts=?" if changed else "") + " WHERE id=? AND user_id=?",
                 (clean(d["title"], 80), new[0], new[1], new[2], times[0], new[3], clean(d.get("amount", ""), 40), new[4], *((now,) if changed else ()), rid, uid))
    if changed:
        conn.execute("DELETE FROM occ WHERE reminder_id=? AND user_id=? AND status='pending'", (rid, uid))
    conn.commit()
    return True


def skip_next(conn, uid, rid, now):
    """Энг яқин келаси муддатни ўтказиб юборади (масалан, шу ой аренда йўқ). Сана қайтаради."""
    r = own_reminder(conn, uid, rid)
    if not r or r["freq"] == "once":
        return None
    u = get_user(conn, uid)
    today = local_dt(u, now).date()
    for due in sorted(x for x in dues_near(r, today) if x >= today):
        row = conn.execute("SELECT status FROM occ WHERE reminder_id=? AND due=?", (rid, due.isoformat())).fetchone()
        if row and row["status"] in ("done", "skipped"):
            continue
        if row:
            conn.execute("UPDATE occ SET status='skipped' WHERE reminder_id=? AND due=?", (rid, due.isoformat()))
        else:
            conn.execute("INSERT INTO occ(user_id,reminder_id,due,status,next_ts) VALUES(?,?,?,'skipped',?)", (uid, rid, due.isoformat(), now))
        conn.commit()
        return due
    return None


def overdue_items(conn, uid, now):
    u = get_user(conn, uid)
    today = local_dt(u, now).date().isoformat()
    return conn.execute("SELECT o.due, r.title, r.amount FROM occ o JOIN reminders r ON r.id=o.reminder_id WHERE o.user_id=? AND o.status='pending' AND r.active=1 AND o.due<? ORDER BY o.due",
                        (uid, today)).fetchall()


def digest_items(conn, uid, now):
    """Эрталабки хулоса: муддати ўтган, бугунги ва яқин 3 кундаги. [(сана, ном, сумма, тоифа)]"""
    u = get_user(conn, uid)
    today = local_dt(u, now).date()
    out, seen = [], set()
    for o in conn.execute("SELECT o.reminder_id rid, o.due, r.title, r.amount FROM occ o JOIN reminders r ON r.id=o.reminder_id WHERE o.user_id=? AND o.status='pending' AND r.active=1 AND o.due<=? ORDER BY o.due",
                          (uid, today.isoformat())).fetchall():
        d = date.fromisoformat(o["due"])
        out.append((d, o["title"], o["amount"], "over" if d < today else "today"))
        seen.add((o["rid"], o["due"]))
    for r in conn.execute("SELECT * FROM reminders WHERE user_id=? AND active=1", (uid,)).fetchall():
        for d in dues_near(r, today):
            if today < d <= today + timedelta(days=3) and (r["id"], d.isoformat()) not in seen:
                st = conn.execute("SELECT status FROM occ WHERE reminder_id=? AND due=?", (r["id"], d.isoformat())).fetchone()
                if not (st and st["status"] in ("done", "skipped")):
                    out.append((d, r["title"], r["amount"], "soon"))
    return sorted(out, key=lambda x: (x[0], x[1]))


def set_card(conn, oid, mid):
    conn.execute("UPDATE occ SET card_mid=? WHERE id=?", (mid, oid))
    conn.commit()
