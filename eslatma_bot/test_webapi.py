"""Mini App мантиғи: имзо, хавфсизлик (бошқа одам маълумоти), текширув, бот билан бир база."""
import json, os, tempfile, time
from datetime import datetime, timezone
import logic as L, webapi as W

TOKEN = "123456:TEST-TOKEN"


def ts(y, mo, d, h=0, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=timezone.utc).timestamp() - 5 * 3600


NOW = ts(2026, 11, 2, 10)


def fresh():
    db = L.connect(os.path.join(tempfile.mkdtemp(), "w.db"))
    for uid in (1, 2):
        L.ensure_user(db, uid, uid); L.set_user(db, uid, lang="uz")
    return db


def init_data(uid, auth_date=None, token=TOKEN, extra=None):
    f = {"auth_date": str(int(auth_date or time.time())), "query_id": "AAH", "user": json.dumps({"id": uid, "first_name": "X"})}
    f.update(extra or {})
    return W.sign_init_data(f, token)


def raises(code, fn, *a, **k):
    try:
        fn(*a, **k)
    except W.ApiError as e:
        assert e.code == code, (e.code, code)
        return
    raise AssertionError(f"ApiError({code}) чиқмади")


def test_init_data_signature_checks():
    now = time.time()
    assert W.verify_init_data(init_data(7), TOKEN, now) == 7
    raises("auth", W.verify_init_data, init_data(7, token="999:OTHER"), TOKEN, now)  # бошқа токен билан имзоланган
    forged = init_data(7).replace("%22id%22%3A+7", "%22id%22%3A+8")  # ID алмаштирилди
    assert forged != init_data(7)
    raises("auth", W.verify_init_data, forged, TOKEN, now)
    raises("auth", W.verify_init_data, "", TOKEN, now)
    raises("auth", W.verify_init_data, "hash=abc&user=%7B%7D", TOKEN, now)
    raises("auth", W.verify_init_data, init_data(7).replace("hash=", "hash=0"), TOKEN, now)
    raises("expired", W.verify_init_data, init_data(7, auth_date=now - 2 * 86400), TOKEN, now)
    raises("expired", W.verify_init_data, init_data(7, auth_date=now + 3600), TOKEN, now)
    raises("auth", W.verify_init_data, init_data(7, extra={"user": "not json"}), TOKEN, now)
    raises("auth", W.verify_init_data, "x" * 5000, TOKEN, now)


def test_unregistered_user_must_start_bot_first():
    db = fresh()
    raises("start_bot", W.handle, db, 99, "state", {}, NOW)
    raises("start_bot", W.handle, db, 99, "reminder", {"title": "x"}, NOW)
    L.ensure_user(db, 98, 98)  # /start босган, лекин тил танламаган
    raises("start_bot", W.handle, db, 98, "state", {}, NOW)


def test_create_edit_delete_pause_skip_and_bot_sees_same_data():
    db = fresh()
    st = W.handle(db, 1, "reminder", {"title": "  Ijara   to'lovi ", "freq": "monthly", "day": 31, "times": ["9:00", "18:00", "09:00"], "lead": 1, "amount": "5000000"}, NOW)
    r = st["reminders"][0]
    assert r["title"] == "Ijara to'lovi" and r["day"] == 31 and r["times"] == ["09:00", "18:00"] and r["lead"] == 1 and r["amount"] == "5000000"
    # бот шу эслатмани ўзининг функциялари билан кўради
    br = L.own_reminder(db, 1, r["id"])
    assert br["title"] == "Ijara to'lovi" and L.times_of(br) == ["09:00", "18:00"]
    # ботда қўшилган эслатма веб'да кўринади
    L.add_reminder(db, 1, {"title": "Botdan", "freq": "daily", "times": ["08:00"]}, NOW)
    assert {x["title"] for x in W.handle(db, 1, "state", {}, NOW)["reminders"]} == {"Ijara to'lovi", "Botdan"}
    # таҳрирлаш
    st = W.handle(db, 1, "reminder", {"id": r["id"], "title": "Yangi nom", "freq": "weekly", "day": 2, "times": ["12:00"], "lead": 0}, NOW)
    r2 = [x for x in st["reminders"] if x["id"] == r["id"]][0]
    assert (r2["title"], r2["freq"], r2["day"], r2["times"]) == ("Yangi nom", "weekly", 2, ["12:00"])
    # пауза
    assert [x for x in W.handle(db, 1, "pause", {"id": r["id"]}, NOW)["reminders"] if x["id"] == r["id"]][0]["active"] is False
    assert [x for x in W.handle(db, 1, "pause", {"id": r["id"]}, NOW)["reminders"] if x["id"] == r["id"]][0]["active"] is True
    # ўтказиб юбориш
    W.handle(db, 1, "skip", {"id": r["id"]}, NOW)
    # ўчириш
    st = W.handle(db, 1, "delete", {"id": r["id"]}, NOW)
    assert all(x["id"] != r["id"] for x in st["reminders"])
    assert db.execute("select count(*) from occ where reminder_id=?", (r["id"],)).fetchone()[0] == 0


def test_validation_rejects_bad_input():
    db = fresh()
    good = {"title": "A", "freq": "daily", "times": ["09:00"]}
    for bad, code in (({**good, "title": "   "}, "title"), ({**good, "freq": "yearly"}, "freq"), ({**good, "times": []}, "times"), ({**good, "times": ["25:00"]}, "times"),
                      ({**good, "times": "09:00"}, "times"), ({**good, "times": ["09:00"] * 13}, "times"),
                      ({**good, "freq": "monthly", "day": 0}, "day"), ({**good, "freq": "monthly", "day": 32}, "day"), ({**good, "freq": "monthly"}, "bad_value"),
                      ({**good, "freq": "weekly", "day": 7}, "weekday"), ({**good, "freq": "once", "date": "2020-01-01"}, "date_past"),
                      ({**good, "freq": "once", "date": "not-a-date"}, "date"), ({**good, "lead": 2}, "lead"), ({**good, "lead": "x"}, "bad_value")):
        raises(code, W.handle, db, 1, "reminder", bad, NOW)
    assert db.execute("select count(*) from reminders").fetchone()[0] == 0
    long = W.handle(db, 1, "reminder", {**good, "title": "x" * 500, "amount": "9" * 500}, NOW)["reminders"][0]
    assert len(long["title"]) == 80 and len(long["amount"]) == 40
    raises("unknown", W.handle, db, 1, "drop_tables", {}, NOW)
    raises("bad_value", W.handle, db, 1, "reminder", ["x"], NOW)
    # лимит
    for i in range(L.MAX_REMINDERS - 1):
        L.add_reminder(db, 1, good, NOW)
    raises("limit", W.handle, db, 1, "reminder", good, NOW)


def test_users_cannot_touch_each_others_data():
    db = fresh()
    W.handle(db, 1, "reminder", {"title": "Maxfiy", "freq": "daily", "times": ["11:00"]}, NOW)
    rid = db.execute("select id from reminders").fetchone()[0]
    L.sync(db, ts(2026, 11, 2, 10, 30))
    oid = db.execute("select id from occ").fetchone()[0]
    assert W.handle(db, 2, "state", {}, NOW)["reminders"] == []
    for action, p in (("delete", {"id": rid}), ("pause", {"id": rid}), ("skip", {"id": rid}), ("reminder", {"id": rid, "title": "Hack", "freq": "daily", "times": ["09:00"]}),
                      ("done", {"oid": oid}), ("snooze", {"oid": oid, "minutes": 15})):
        raises("not_found", W.handle, db, 2, action, p, NOW)
    assert db.execute("select title, active from reminders where id=?", (rid,)).fetchone()[:] == ("Maxfiy", 1)
    assert db.execute("select status from occ where id=?", (oid,)).fetchone()[0] == "pending"


def test_done_snooze_and_state_buckets():
    db = fresh()
    W.handle(db, 1, "reminder", {"title": "Bugun", "freq": "monthly", "day": 2, "times": ["09:00"]}, ts(2026, 11, 1, 10))  # шу ойнинг 2-куни
    W.handle(db, 1, "reminder", {"title": "Yaqin", "freq": "monthly", "day": 10, "times": ["09:00"]}, NOW)
    L.sync(db, ts(2026, 11, 2, 9, 30))
    st = W.handle(db, 1, "state", {}, ts(2026, 11, 2, 9, 30))
    assert [p["title"] for p in st["pending"]] == ["Bugun"] and st["pending"][0]["days"] == 0
    assert [s["title"] for s in st["soon"]] == ["Yaqin"] and st["soon"][0]["days"] == 8
    oid = st["pending"][0]["oid"]
    assert st["pending"][0]["snoozed"] is False  # ҳали юборилмаган ва ўзи белгиланган вақт — «кейинга қолдирилган» эмас
    db.execute("UPDATE occ SET sent_count=1 WHERE id=?", (oid,)); db.commit()  # эслатма ботдан келди
    raises("bad_value", W.handle, db, 1, "snooze", {"oid": oid, "minutes": 7}, NOW)
    st = W.handle(db, 1, "snooze", {"oid": oid, "minutes": 60}, ts(2026, 11, 2, 9, 30))
    assert st["pending"][0]["snoozed"] is True and abs(st["pending"][0]["fire_ts"] - (ts(2026, 11, 2, 9, 30) + 3600)) < 1
    st = W.handle(db, 1, "snooze", {"oid": oid, "tomorrow": True}, ts(2026, 11, 2, 9, 30))
    assert st["pending"][0]["fire_ts"] > ts(2026, 11, 3, 0)
    st = W.handle(db, 1, "done", {"oid": oid}, ts(2026, 11, 2, 9, 40))
    assert st["pending"] == [] and all(s["title"] != "Bugun" or s["days"] > 0 for s in st["soon"])
    raises("not_found", W.handle, db, 1, "done", {"oid": oid + 999}, NOW)


def test_web_created_reminder_fires_in_bot_loop():
    db = fresh()
    W.handle(db, 1, "reminder", {"title": "Vebdan", "freq": "once", "date": "2026-11-02", "times": ["10:30"]}, NOW)
    L.sync(db, ts(2026, 11, 2, 10, 31))
    due = L.pop_due(db, ts(2026, 11, 2, 10, 31))
    assert [x["title"] for x in due] == ["Vebdan"]


def test_settings_and_feedback():
    db = fresh()
    st = W.handle(db, 1, "settings", {"lang": "ru", "tz": 3, "repeat_h": 3, "digest_hour": 8}, NOW)
    assert st["user"]["lang"] == "ru" and st["user"]["tz"] == 3 and st["user"]["repeat_h"] == 3 and st["user"]["digest_hour"] == 8
    assert st["user"]["quiet_start"] == 22  # тинч соатлар ўзгармайди
    for bad in ({"lang": "en"}, {"tz": 9}, {"tz": "x"}, {"repeat_h": 2}, {"digest_hour": 12}, {"tz": None}):
        raises("bad_value", W.handle, db, 1, "settings", bad, NOW)
    assert L.get_user(db, 2)["lang"] == "uz"  # бошқа фойдаланувчига тегмайди
    st = W.handle(db, 1, "settings", {"digest_hour": None}, NOW)
    assert st["user"]["digest_hour"] is None
    W.handle(db, 1, "feedback", {"text": "Salom"}, NOW)
    assert len(L.unsent_feedback(db)) == 1
    raises("feedback_limit", W.handle, db, 1, "feedback", {"text": "   "}, NOW)
    for i in range(L.FEEDBACK_PER_DAY):
        try:
            W.handle(db, 1, "feedback", {"text": f"x{i}"}, NOW)
        except W.ApiError:
            pass
    raises("feedback_limit", W.handle, db, 1, "feedback", {"text": "ortiqcha"}, NOW)


def test_admin_inbox_only_for_admin_and_anonymous():
    db = fresh()
    W.handle(db, 2, "feedback", {"text": "Tugma kichik"}, NOW)
    W.handle(db, 2, "feedback", {"text": "Rang yoqmadi"}, NOW)
    st = W.handle(db, 1, "state", {}, NOW, admin_id=0)
    assert st["admin"] is False and "feedback" not in st
    st = W.handle(db, 1, "state", {}, NOW, admin_id=9)  # админ эмас
    assert st["admin"] is False and "feedback" not in st
    raises("forbidden", W.handle, db, 1, "fb_done", {"id": 1, "done": True}, NOW, admin_id=9)
    raises("forbidden", W.handle, db, 1, "fb_done", {"id": 1, "done": True}, NOW, admin_id=0)
    assert db.execute("select done from feedback where id=1").fetchone()[0] == 0
    L.ensure_user(db, 9, 9); L.set_user(db, 9, lang="uz")
    st = W.handle(db, 9, "state", {}, NOW, admin_id=9)
    assert st["admin"] is True and [f["text"] for f in st["feedback"]] == ["Rang yoqmadi", "Tugma kichik"]  # янгиси юқорида
    assert all(set(f) == {"id", "text", "ts", "done"} for f in st["feedback"])  # юборувчи ID'си йўқ
    st = W.handle(db, 9, "fb_done", {"id": 1, "done": True}, NOW, admin_id=9)
    assert [f["done"] for f in st["feedback"]] == [False, True]
    st = W.handle(db, 9, "fb_done", {"id": 1, "done": False}, NOW, admin_id=9)
    assert [f["done"] for f in st["feedback"]] == [False, False]
    raises("not_found", W.handle, db, 9, "fb_done", {"id": 999, "done": True}, NOW, admin_id=9)


def test_quiet_hours_settable_and_validated():
    db = fresh()
    st = W.handle(db, 1, "settings", {"quiet_start": 23, "quiet_end": 8}, NOW)
    assert (st["user"]["quiet_start"], st["user"]["quiet_end"]) == (23, 8)
    st = W.handle(db, 1, "settings", {"quiet_off": True}, NOW)
    qs, qe = st["user"]["quiet_start"], st["user"]["quiet_end"]
    assert qs == qe and not L.in_quiet(3, qs, qe) and not L.in_quiet(23, qs, qe)
    for bad in ({"quiet_start": 10, "quiet_end": 7}, {"quiet_start": 22, "quiet_end": 15}, {"quiet_start": 22}, {"quiet_start": "x", "quiet_end": 7}, {"quiet_start": 24, "quiet_end": 7}):
        raises("bad_value", W.handle, db, 1, "settings", bad, NOW)
    assert (L.get_user(db, 2)["quiet_start"], L.get_user(db, 2)["quiet_end"]) == (22, 7)  # бошқа фойдаланувчига тегмайди
    W.handle(db, 1, "settings", {"quiet_start": 22, "quiet_end": 8, "repeat_h": 1}, NOW)
    u = dict(L.get_user(db, 1))
    assert L.next_after_send(u, ["09:00"], ts(2026, 11, 2, 19, 0)) == ts(2026, 11, 2, 20, 0)  # 20:00 тинч эмас — такрор бор
    assert L.next_after_send(u, ["09:00"], ts(2026, 11, 2, 21, 30)) == ts(2026, 11, 3, 9, 0)  # 22:30 тинч — эртага эрталаб
    W.handle(db, 1, "settings", {"quiet_off": True}, NOW)
    u = dict(L.get_user(db, 1))
    assert L.next_after_send(u, ["09:00"], ts(2026, 11, 2, 21, 30)) == ts(2026, 11, 2, 22, 30)  # тинч соат ўчиқ — кечаси ҳам такрор


def test_state_contains_video_link_for_user_language_only():
    db = fresh(); old = dict(W.VIDEO)
    try:
        W.VIDEO.update(uz="https://youtu.be/UZ", ru="https://youtu.be/RU")
        assert W.handle(db, 1, "state", {}, NOW)["video"] == "https://youtu.be/UZ"
        assert W.handle(db, 1, "settings", {"lang": "ru"}, NOW)["video"] == "https://youtu.be/RU"
        W.VIDEO.update(uz="", ru="")
        assert W.handle(db, 1, "state", {}, NOW)["video"] == ""
    finally:
        W.VIDEO.update(old)


def test_every_n_days_create_validate_and_state():
    db = fresh()
    today = "2026-11-02"
    base = {"title": "Kun ora", "freq": "every", "times": ["09:00"]}
    st = W.handle(db, 1, "reminder", {**base, "day": 2, "date": today}, NOW)
    r = st["reminders"][0]
    assert (r["freq"], r["day"], r["date"]) == ("every", 2, today)
    for bad, code in (({"day": 0, "date": today}, "every"), ({"day": 366, "date": today}, "every"), ({"day": "x", "date": today}, "bad_value"),
                      ({"day": 2, "date": "2020-01-01"}, "date_past"), ({"day": 2, "date": "xx"}, "date"), ({"day": 2}, "date"), ({"date": today}, "bad_value")):
        raises(code, W.handle, db, 1, "reminder", {**base, **bad}, NOW)
    # таҳрир: N ни ўзгартириш
    st = W.handle(db, 1, "reminder", {**base, "id": r["id"], "day": 5, "date": today}, NOW)
    assert st["reminders"][0]["day"] == 5
    # ботнинг ўз функциялари ҳам кўради
    assert L.own_reminder(db, 1, r["id"])["freq"] == "every"
    # келгуси муддатлар «Yaqinda» рўйхатида
    st = W.handle(db, 1, "reminder", {**base, "title": "Ertaga boshlanadi", "day": 3, "date": "2026-11-03"}, NOW)
    assert any(s["title"] == "Ertaga boshlanadi" and s["days"] == 1 for s in st["soon"])
