"""SQLite storage. The database file is local and git-ignored."""
import json
import re
import sqlite3
from datetime import datetime, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS submissions (
    id INTEGER PRIMARY KEY,
    gmail_message_id TEXT UNIQUE NOT NULL,
    gmail_thread_id TEXT,
    received_at TEXT,
    subject TEXT,
    title TEXT, abstract TEXT, audience TEXT, expertise TEXT, slot_length TEXT,
    recording_url TEXT,
    has_second INTEGER, backup INTEGER,
    status TEXT NOT NULL DEFAULT 'new',
    notes TEXT,
    warnings TEXT,
    raw_body TEXT,
    raw_is_html INTEGER NOT NULL DEFAULT 0,
    raw_links TEXT
);
CREATE TABLE IF NOT EXISTS speakers (
    id INTEGER PRIMARY KEY,
    submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    first_name TEXT, last_name TEXT, email TEXT, phone TEXT, role TEXT,
    organisation TEXT, linkedin TEXT, bio TEXT,
    photo_url TEXT, photo_path TEXT, photo_error TEXT,
    UNIQUE (submission_id, position)
);
CREATE TABLE IF NOT EXISTS tags (
    submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
    tag TEXT NOT NULL,
    PRIMARY KEY (submission_id, tag)
);
-- One rating per submission (single reviewer for now).
CREATE TABLE IF NOT EXISTS ratings (
    submission_id INTEGER PRIMARY KEY REFERENCES submissions(id) ON DELETE CASCADE,
    relevance INTEGER, quality INTEGER, speaker INTEGER,
    comment TEXT,
    updated_at TEXT
);
-- Gmail messages that matched the search but are not submissions (e.g. Re:/Fwd:), so we skip them next time.
CREATE TABLE IF NOT EXISTS ignored_messages (gmail_message_id TEXT PRIMARY KEY);
"""


def connect() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(speakers)")}
    if "raw_links" not in {r["name"] for r in conn.execute("PRAGMA table_info(submissions)")}:
        conn.execute("ALTER TABLE submissions ADD COLUMN raw_links TEXT")
    if "photo_error" not in cols:  # database created by an earlier version
        conn.execute("ALTER TABLE speakers ADD COLUMN photo_error TEXT")
    return conn


def _b(value):
    return None if value is None else int(bool(value))


def apply_parsed(conn, submission_id: int, parsed: dict) -> None:
    """Write parsed fields for a submission. Keeps status, notes, ratings and downloaded photos."""
    s = parsed["submission"]
    conn.execute(
        """UPDATE submissions SET title=?, abstract=?, audience=?, expertise=?, slot_length=?,
           recording_url=?, has_second=?, backup=?, warnings=? WHERE id=?""",
        (s.get("title"), s.get("abstract"), s.get("audience"), s.get("expertise"), s.get("slot_length"),
         s.get("recording_url"), _b(s.get("has_second")), _b(s.get("backup")),
         json.dumps(parsed["warnings"]) if parsed["warnings"] else None, submission_id),
    )
    conn.execute("DELETE FROM tags WHERE submission_id=?", (submission_id,))
    conn.executemany("INSERT INTO tags VALUES (?, ?)", [(submission_id, t) for t in s.get("tags", [])])

    old = {r["position"]: r for r in conn.execute("SELECT * FROM speakers WHERE submission_id=?", (submission_id,))}
    conn.execute("DELETE FROM speakers WHERE submission_id=?", (submission_id,))
    for sp in parsed["speakers"]:
        prev = old.get(sp["position"])
        keep_photo = prev["photo_path"] if prev and prev["photo_url"] == sp.get("photo_url") else None
        conn.execute(
            """INSERT INTO speakers (submission_id, position, first_name, last_name, email, phone, role,
               organisation, linkedin, bio, photo_url, photo_path) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (submission_id, sp["position"], sp.get("first_name"), sp.get("last_name"), sp.get("email"),
             sp.get("phone"), sp.get("role"), sp.get("organisation"), sp.get("linkedin"), sp.get("bio"),
             sp.get("photo_url"), keep_photo),
        )


def insert_submission(conn, *, message_id, thread_id, received_at, subject, body, is_html, parsed, links=None) -> int:
    cur = conn.execute(
        """INSERT INTO submissions (gmail_message_id, gmail_thread_id, received_at, subject, raw_body, raw_is_html,
           raw_links) VALUES (?,?,?,?,?,?,?)""",
        (message_id, thread_id, received_at, subject, body, int(is_html), json.dumps(links or [])),
    )
    apply_parsed(conn, cur.lastrowid, parsed)
    return cur.lastrowid


def renumber(conn) -> int:
    """Renumber submissions 1..N in received order (ties: current number). Moves speakers, tags and
    ratings along with them. Returns how many submissions got a new number."""
    rows = conn.execute("SELECT id FROM submissions ORDER BY received_at, id").fetchall()
    mapping = {r["id"]: i for i, r in enumerate(rows, start=1)}
    changed = {old: new for old, new in mapping.items() if old != new}
    if not changed:
        return 0
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")  # the id is a primary key that other tables reference
    try:
        offset = max(mapping) + max(mapping.values()) + 1  # park ids out of the way: no UNIQUE clashes
        tables = ("submissions", "speakers", "tags", "ratings")
        cols = {"submissions": "id"}
        cols.update({t: "submission_id" for t in tables[1:]})
        conn.execute("BEGIN")
        for t in tables:
            conn.executemany(f"UPDATE {t} SET {cols[t]} = ? WHERE {cols[t]} = ?",
                             [(old + offset, old) for old in changed])
        for t in tables:
            conn.executemany(f"UPDATE {t} SET {cols[t]} = ? WHERE {cols[t]} = ?",
                             [(new, old + offset) for old, new in changed.items()])
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    return len(changed)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_review(conn, submission_id: int, status: str, notes: str, scores: dict, comment: str) -> None:
    conn.execute("UPDATE submissions SET status=?, notes=? WHERE id=?", (status, notes or None, submission_id))
    conn.execute(
        """INSERT INTO ratings (submission_id, relevance, quality, speaker, comment, updated_at)
           VALUES (?,?,?,?,?,?)
           ON CONFLICT(submission_id) DO UPDATE SET relevance=excluded.relevance, quality=excluded.quality,
           speaker=excluded.speaker, comment=excluded.comment, updated_at=excluded.updated_at""",
        (submission_id, scores.get("relevance"), scores.get("quality"), scores.get("speaker"),
         comment or None, now_iso()),
    )


def average_score(row) -> float | None:
    vals = [row[k] for k, _ in config.CRITERIA if row[k] is not None]
    return round(sum(vals) / len(vals), 2) if vals else None


def _norm_title(title) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def duplicate_map(conn) -> dict:
    """{submission_id: [other submission ids]} for submissions sharing a speaker email or a title."""
    keys = {}  # key -> set of submission ids
    for r in conn.execute("SELECT submission_id, email FROM speakers WHERE email IS NOT NULL"):
        keys.setdefault(("email", r["email"].strip().lower()), set()).add(r["submission_id"])
    for r in conn.execute("SELECT id, title FROM submissions WHERE title IS NOT NULL"):
        t = _norm_title(r["title"])
        if t:
            keys.setdefault(("title", t), set()).add(r["id"])
    result = {}
    for ids in keys.values():
        if len(ids) > 1:
            for i in ids:
                result.setdefault(i, set()).update(ids - {i})
    return {k: sorted(v) for k, v in result.items()}


def list_submissions(conn, *, q="", tag="", status="", expertise="", slot="", backup="", sort="received") -> list:
    where, params = [], []
    if q:
        like = f"%{q}%"
        id_match = "s.id = ? OR " if q.lstrip("#").isdigit() else ""
        if id_match:
            params.append(int(q.lstrip("#")))
        where.append(f"""({id_match}s.title LIKE ? OR s.abstract LIKE ? OR EXISTS (
            SELECT 1 FROM speakers sp WHERE sp.submission_id = s.id AND
            (sp.first_name || ' ' || sp.last_name LIKE ? OR sp.organisation LIKE ? OR sp.email LIKE ?)))""")
        params += [like] * 5
    if tag:
        where.append("EXISTS (SELECT 1 FROM tags t WHERE t.submission_id = s.id AND t.tag = ?)")
        params.append(tag)
    if status:
        where.append("s.status = ?")
        params.append(status)
    if expertise:
        where.append("s.expertise = ?")
        params.append(expertise)
    if slot:
        where.append("s.slot_length = ?")
        params.append(slot)
    if backup in ("yes", "no"):
        where.append("s.backup = ?")
        params.append(1 if backup == "yes" else 0)
    sql = """SELECT s.*, r.relevance, r.quality, r.speaker, r.comment AS rating_comment,
             (SELECT group_concat(first_name || ' ' || last_name, ', ') FROM
                (SELECT first_name, last_name FROM speakers WHERE submission_id = s.id ORDER BY position)) AS speaker_names,
             (SELECT organisation FROM speakers WHERE submission_id = s.id AND position = 1) AS organisation,
             (SELECT group_concat(tag, ', ') FROM tags WHERE submission_id = s.id) AS tag_list
             FROM submissions s LEFT JOIN ratings r ON r.submission_id = s.id"""
    if where:
        sql += " WHERE " + " AND ".join(where)
    rows = [dict(r) for r in conn.execute(sql, params)]
    dups = duplicate_map(conn)
    for r in rows:
        r["score"] = average_score(r)
        r["duplicates"] = dups.get(r["id"], [])
    if sort == "score":
        rows.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0)))
    elif sort == "title":
        rows.sort(key=lambda r: (r["title"] or "").lower())
    elif sort == "speaker":
        rows.sort(key=lambda r: (r["speaker_names"] or "").lower())
    else:
        rows.sort(key=lambda r: r["received_at"] or "", reverse=True)
    return rows


def get_submission(conn, submission_id: int):
    row = conn.execute(
        """SELECT s.*, r.relevance, r.quality, r.speaker, r.comment AS rating_comment
           FROM submissions s LEFT JOIN ratings r ON r.submission_id = s.id WHERE s.id = ?""",
        (submission_id,),
    ).fetchone()
    if row is None:
        return None
    sub = dict(row)
    sub["score"] = average_score(sub)
    sub["warnings"] = json.loads(sub["warnings"]) if sub["warnings"] else []
    sub["speakers"] = [dict(r) for r in conn.execute(
        "SELECT * FROM speakers WHERE submission_id=? ORDER BY position", (submission_id,))]
    sub["tags"] = [r["tag"] for r in conn.execute("SELECT tag FROM tags WHERE submission_id=? ORDER BY tag", (submission_id,))]
    dups = duplicate_map(conn).get(submission_id, [])
    sub["duplicates"] = [dict(r) for r in conn.execute(
        f"SELECT id, title, received_at FROM submissions WHERE id IN ({','.join('?' * len(dups)) or 'NULL'})", dups)]
    return sub


def filter_options(conn) -> dict:
    col = lambda sql: [r[0] for r in conn.execute(sql)]
    return {
        "tags": col("SELECT DISTINCT tag FROM tags ORDER BY tag"),
        "expertise": col("SELECT DISTINCT expertise FROM submissions WHERE expertise IS NOT NULL ORDER BY expertise"),
        "slots": col("SELECT DISTINCT slot_length FROM submissions WHERE slot_length IS NOT NULL ORDER BY slot_length"),
    }
