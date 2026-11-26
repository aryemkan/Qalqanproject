"""Вся работа с SQLite: статистика, пользователи, жалобы, квиз, рассылки."""
import csv
import hashlib
import io
import os
import sqlite3
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
DB = Path(__file__).with_name("stats.db")
SALT = os.getenv("HASH_SALT", "qalqan-change-me")
REPORTS_PER_DAY = 20


def conn():
    return sqlite3.connect(DB)


def h(value: str) -> str:
    return hashlib.sha256((SALT + value).encode("utf-8")).hexdigest()[:32]


def init():
    with conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS checks (ts INTEGER, kind TEXT, risk TEXT, lang TEXT)")
        cols = [r[1] for r in c.execute("PRAGMA table_info(checks)")]
        if "scheme" not in cols:
            c.execute("ALTER TABLE checks ADD COLUMN scheme INTEGER DEFAULT 0")
        c.execute(
            "CREATE TABLE IF NOT EXISTS users (uid INTEGER PRIMARY KEY, lang TEXT, "
            "subscribed INTEGER DEFAULT 1, faculty TEXT, first_seen INTEGER)"
        )
        c.execute(
            "CREATE TABLE IF NOT EXISTS reports (ts INTEGER, kind TEXT, vhash TEXT, uhash TEXT, UNIQUE(vhash, uhash))"
        )
        c.execute("CREATE TABLE IF NOT EXISTS quiz (uid INTEGER PRIMARY KEY, points INTEGER DEFAULT 0, answered INTEGER DEFAULT 0, correct INTEGER DEFAULT 0)")
        c.execute("CREATE TABLE IF NOT EXISTS quiz_done (uid INTEGER, qid TEXT, PRIMARY KEY (uid, qid))")
        c.execute("CREATE TABLE IF NOT EXISTS alerts (ts INTEGER, lang TEXT, sent INTEGER, failed INTEGER)")
        c.execute(
            "CREATE TABLE IF NOT EXISTS incidents (id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, kind TEXT, "
            "place TEXT, lat REAL, lon REAL, text TEXT, photo TEXT, source TEXT, status TEXT DEFAULT 'new', uhash TEXT)"
        )


# ---------- проверки
def record_check(kind: str, risk: str, lang: str, scheme: int = 0):
    with conn() as c:
        c.execute("INSERT INTO checks (ts, kind, risk, lang, scheme) VALUES (?,?,?,?,?)",
                  (int(time.time()), kind, risk, lang, scheme))


# ---------- пользователи
def upsert_user(uid: int, lang: str):
    with conn() as c:
        c.execute(
            "INSERT INTO users (uid, lang, subscribed, first_seen) VALUES (?,?,1,?) "
            "ON CONFLICT(uid) DO UPDATE SET lang=excluded.lang",
            (uid, lang, int(time.time())),
        )


def set_lang(uid: int, lang: str):
    upsert_user(uid, lang)


def all_langs() -> dict[int, str]:
    with conn() as c:
        return {u: l for u, l in c.execute("SELECT uid, lang FROM users WHERE lang IS NOT NULL")}


def set_subscribed(uid: int, value: bool):
    with conn() as c:
        c.execute("UPDATE users SET subscribed=? WHERE uid=?", (1 if value else 0, uid))


def subscribers(lang: str | None = None) -> list[tuple[int, str]]:
    with conn() as c:
        if lang:
            rows = c.execute("SELECT uid, lang FROM users WHERE subscribed=1 AND lang=?", (lang,)).fetchall()
        else:
            rows = c.execute("SELECT uid, lang FROM users WHERE subscribed=1").fetchall()
    return [(u, l or "ru") for u, l in rows]


def log_alert(lang: str | None, sent: int, failed: int):
    with conn() as c:
        c.execute("INSERT INTO alerts VALUES (?,?,?,?)", (int(time.time()), lang or "all", sent, failed))


# ---------- жалобы (значения хранятся только в виде хэшей)
def add_report(kind: str, value: str, uid: int) -> tuple[str, int]:
    vh, uh, now = h(f"{kind}:{value}"), h(f"u:{uid}"), int(time.time())
    with conn() as c:
        today = c.execute("SELECT COUNT(*) FROM reports WHERE uhash=? AND ts>?", (uh, now - 86400)).fetchone()[0]
        if today >= REPORTS_PER_DAY:
            return "limit", 0
        cur = c.execute("INSERT OR IGNORE INTO reports VALUES (?,?,?,?)", (now, kind, vh, uh))
        n = c.execute("SELECT COUNT(*) FROM reports WHERE vhash=?", (vh,)).fetchone()[0]
    return ("added" if cur.rowcount else "dup"), n


def report_count(kind: str, value: str) -> int:
    with conn() as c:
        return c.execute("SELECT COUNT(*) FROM reports WHERE vhash=?", (h(f"{kind}:{value}"),)).fetchone()[0]


# ---------- квиз
def get_faculty(uid: int) -> str | None:
    with conn() as c:
        r = c.execute("SELECT faculty FROM users WHERE uid=?", (uid,)).fetchone()
    return r[0] if r else None


def set_faculty(uid: int, faculty: str):
    with conn() as c:
        c.execute("UPDATE users SET faculty=? WHERE uid=?", (faculty, uid))


def quiz_answer(uid: int, qid: str, correct: bool) -> int:
    gained = 0
    with conn() as c:
        c.execute("INSERT OR IGNORE INTO quiz (uid) VALUES (?)", (uid,))
        c.execute("UPDATE quiz SET answered=answered+1 WHERE uid=?", (uid,))
        if correct:
            cur = c.execute("INSERT OR IGNORE INTO quiz_done VALUES (?,?)", (uid, qid))
            if cur.rowcount:
                c.execute("UPDATE quiz SET points=points+10, correct=correct+1 WHERE uid=?", (uid,))
                gained = 10
    return gained


def quiz_points(uid: int) -> int:
    with conn() as c:
        r = c.execute("SELECT points FROM quiz WHERE uid=?", (uid,)).fetchone()
    return r[0] if r else 0


def leaderboard() -> list[tuple[str, float, int]]:
    with conn() as c:
        return c.execute(
            "SELECT u.faculty, ROUND(AVG(q.points), 1) AS avg, COUNT(*) FROM quiz q "
            "JOIN users u ON u.uid=q.uid WHERE u.faculty IS NOT NULL "
            "GROUP BY u.faculty ORDER BY avg DESC"
        ).fetchall()


# ---------- админка
def stats_summary() -> dict:
    now = int(time.time())
    with conn() as c:
        q = lambda sql, *a: c.execute(sql, a).fetchall()
        return {
            "total": q("SELECT COUNT(*) FROM checks WHERE kind!='law_card'")[0][0],
            "week": q("SELECT COUNT(*) FROM checks WHERE kind!='law_card' AND ts>?", now - 7 * 86400)[0][0],
            "by_kind": q("SELECT kind, COUNT(*) FROM checks GROUP BY kind"),
            "by_risk": q("SELECT risk, COUNT(*) FROM checks WHERE kind IN ('text','image','voice','qr','apk') GROUP BY risk"),
            "by_lang": q("SELECT lang, COUNT(*) FROM checks GROUP BY lang"),
            "top": q("SELECT scheme, COUNT(*) n FROM checks WHERE scheme>0 GROUP BY scheme ORDER BY n DESC LIMIT 5"),
            "users": q("SELECT COUNT(*), COALESCE(SUM(subscribed),0) FROM users")[0],
            "reports": q("SELECT COUNT(*), COUNT(DISTINCT vhash) FROM reports")[0],
            "quiz": q("SELECT COUNT(*), COALESCE(ROUND(AVG(points),1),0) FROM quiz")[0],
            "alerts": q("SELECT COUNT(*), COALESCE(SUM(sent),0) FROM alerts")[0],
        }


def daily_csv() -> bytes:
    with conn() as c:
        rows = c.execute(
            "SELECT date(ts,'unixepoch') d, kind, risk, scheme, lang, COUNT(*) FROM checks "
            "GROUP BY d, kind, risk, scheme, lang ORDER BY d"
        ).fetchall()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "kind", "risk", "scheme_id", "lang", "count"])
    w.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


# ---------- кампус: обращения и SOS (анонимно: хранится только обезличенный хэш для защиты от спама)
INCIDENTS_PER_DAY = 5
_INC_COLS = ["id", "ts", "kind", "place", "lat", "lon", "text", "photo", "source", "status"]


def add_incident(kind, place, lat, lon, text, photo, source, uid=None):
    now = int(time.time())
    uh = h(f"u:{uid}") if uid is not None else None
    with conn() as c:
        if uh:
            n = c.execute("SELECT COUNT(*) FROM incidents WHERE uhash=? AND ts>?", (uh, now - 86400)).fetchone()[0]
            if n >= INCIDENTS_PER_DAY:
                return None
        cur = c.execute(
            "INSERT INTO incidents (ts, kind, place, lat, lon, text, photo, source, status, uhash) "
            "VALUES (?,?,?,?,?,?,?,?,'new',?)",
            (now, kind, place, lat, lon, text, photo, source, uh),
        )
        return cur.lastrowid


def list_incidents(days=None, kind=None, limit=1000):
    sql, args = "SELECT " + ", ".join(_INC_COLS) + " FROM incidents WHERE 1=1", []
    if days:
        sql += " AND ts>?"
        args.append(int(time.time()) - int(days) * 86400)
    if kind:
        sql += " AND kind=?"
        args.append(kind)
    sql += " ORDER BY ts DESC LIMIT ?"
    args.append(limit)
    with conn() as c:
        rows = c.execute(sql, args).fetchall()
    out = []
    for r in rows:
        d = dict(zip(_INC_COLS, r))
        d["photo"] = bool(d["photo"])  # сам file_id наружу не отдаём
        out.append(d)
    return out


def get_incident(iid: int):
    with conn() as c:
        r = c.execute("SELECT " + ", ".join(_INC_COLS) + " FROM incidents WHERE id=?", (iid,)).fetchone()
    return dict(zip(_INC_COLS, r)) if r else None


def set_incident_status(iid: int, status: str) -> bool:
    with conn() as c:
        return c.execute("UPDATE incidents SET status=? WHERE id=?", (status, iid)).rowcount > 0


def incident_counts():
    with conn() as c:
        total = c.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
        new = c.execute("SELECT COUNT(*) FROM incidents WHERE status='new'").fetchone()[0]
        sos = c.execute("SELECT COUNT(*) FROM incidents WHERE kind='sos'").fetchone()[0]
    return total, new, sos


def incidents_csv() -> bytes:
    rows = list_incidents(limit=100000)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "date_time", "kind", "place", "lat", "lon", "text", "has_photo", "source", "status"])
    for r in rows:
        w.writerow([r["id"], time.strftime("%Y-%m-%d %H:%M", time.localtime(r["ts"])), r["kind"], r["place"],
                    r["lat"], r["lon"], r["text"], int(r["photo"]), r["source"], r["status"]])
    return buf.getvalue().encode("utf-8-sig")


# ---------- аналитика угроз для вкладки «Угрозы» в панели
SCAN_KINDS = ("text", "image", "voice", "qr", "apk")


def threat_stats(days=None) -> dict:
    since = int(time.time()) - int(days) * 86400 if days else 0
    marks = ",".join("?" * len(SCAN_KINDS))
    with conn() as c:
        q = lambda sql, *a: c.execute(sql, a).fetchall()
        daily_rows = q(
            f"SELECT date(ts,'unixepoch','localtime') d, risk, COUNT(*) FROM checks "
            f"WHERE ts>? AND kind IN ({marks}) GROUP BY d, risk ORDER BY d", since, *SCAN_KINDS)
        by_kind = q("SELECT kind, COUNT(*) FROM checks WHERE ts>? GROUP BY kind ORDER BY COUNT(*) DESC", since)
        by_risk = q(f"SELECT risk, COUNT(*) FROM checks WHERE ts>? AND kind IN ({marks}) GROUP BY risk", since, *SCAN_KINDS)
        by_lang = q("SELECT lang, COUNT(*) FROM checks WHERE ts>? GROUP BY lang", since)
        top = q("SELECT scheme, COUNT(*) n FROM checks WHERE ts>? AND scheme>0 GROUP BY scheme ORDER BY n DESC LIMIT 8", since)
        users = q("SELECT COUNT(*), COALESCE(SUM(subscribed),0) FROM users")[0]
        reports = q("SELECT COUNT(*), COUNT(DISTINCT vhash) FROM reports WHERE ts>?", since)[0]
        quiz = q("SELECT COUNT(*) FROM quiz")[0][0]
    daily: dict[str, dict] = {}
    for d, risk, n in daily_rows:
        row = daily.setdefault(d, {"d": d, "high": 0, "medium": 0, "low": 0, "unknown": 0, "total": 0})
        row[risk if risk in ("high", "medium", "low") else "unknown"] += n
        row["total"] += n
    return {
        "daily": list(daily.values()),
        "by_kind": dict(by_kind),
        "risk": dict(by_risk),
        "by_lang": dict(by_lang),
        "top": [{"id": sid, "n": n} for sid, n in top],
        "users": {"total": users[0], "subscribed": users[1]},
        "reports": {"total": reports[0], "unique": reports[1]},
        "quiz": quiz,
    }
