"""Notices, drafts, subscriptions and what was read, in SQLite.

A notice is never edited: a change in the same event ("closed", then "one lane")
is a new notice with the same `event`, so the history stays visible.
"""
import json
import sqlite3
import threading
import zlib

SCHEMA = """
CREATE TABLE IF NOT EXISTS notices (
    id INTEGER PRIMARY KEY, event INTEGER, section TEXT NOT NULL, km_from REAL, km_to REAL,
    status TEXT NOT NULL, text TEXT NOT NULL, source TEXT NOT NULL, url TEXT NOT NULL,
    published_at REAL NOT NULL, expires_at REAL NOT NULL, confirmed_at REAL NOT NULL,
    withdrawn REAL NOT NULL DEFAULT 0,  -- when
    extra TEXT NOT NULL DEFAULT '{}');  -- who says it, whether it was published by itself and what is known of the case
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY, key TEXT UNIQUE NOT NULL, source TEXT NOT NULL, url TEXT NOT NULL,
    title TEXT NOT NULL, text TEXT NOT NULL, published_at REAL NOT NULL,
    suggestion TEXT NOT NULL DEFAULT '{}', open INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS subscriptions (
    chat INTEGER NOT NULL, trip TEXT NOT NULL, PRIMARY KEY (chat, trip));
CREATE TABLE IF NOT EXISTS deliveries (
    notice INTEGER NOT NULL, chat INTEGER NOT NULL, result TEXT NOT NULL, PRIMARY KEY (notice, chat));
CREATE TABLE IF NOT EXISTS told (  -- bulletins that quote a trip
    bulletin TEXT NOT NULL, chat INTEGER NOT NULL, PRIMARY KEY (bulletin, chat));
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY, chat INTEGER NOT NULL, trip TEXT NOT NULL, stop INTEGER NOT NULL,
    kind TEXT NOT NULL, at REAL NOT NULL, hidden INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS signs (  -- how a traveller found the road of a notice
    event INTEGER NOT NULL, chat INTEGER NOT NULL, kind TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY (event, chat));
CREATE TABLE IF NOT EXISTS departures (
    chat INTEGER NOT NULL, trip TEXT NOT NULL, leave_at REAL NOT NULL, until REAL NOT NULL,
    write_at REAL NOT NULL, written INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (chat, trip));
CREATE TABLE IF NOT EXISTS articles (  -- what the media say about the roads: facts and links, not their texts
    key TEXT PRIMARY KEY, outlet TEXT NOT NULL, title TEXT NOT NULL, at REAL NOT NULL, claims TEXT NOT NULL, marks TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settled (  -- what was done with each claim of an article
    article TEXT NOT NULL, number INTEGER NOT NULL, notice INTEGER, draft INTEGER, PRIMARY KEY (article, number));
CREATE TABLE IF NOT EXISTS editors (chat INTEGER PRIMARY KEY, name TEXT NOT NULL, since REAL NOT NULL);
CREATE TABLE IF NOT EXISTS kept (name TEXT PRIMARY KEY, read_at REAL NOT NULL, value BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS readings (
    id INTEGER PRIMARY KEY, source TEXT NOT NULL, at REAL NOT NULL, seconds REAL NOT NULL, error TEXT);
"""


# voices: who says it. auto: nobody reviewed it. working: people are clearing the road. vague: only the stretch is known.
# near: how the place is called. placed: who gave the exact one. notes: what else whoever goes there has to know, and who
# says it. adds: it only completes the notice before, which came out at `since`. kinds: the cause, more exactly. flow: how
# cars go by when it is not in one lane
EXTRA = ("voices", "auto", "working", "vague", "causes", "sites", "codes", "near", "placed", "notes", "adds", "since", "kinds", "flow")


class Store:
    def __init__(self, path):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._db.executescript(SCHEMA)
            if "extra" not in {row["name"] for row in self._db.execute("PRAGMA table_info(notices)")}:  # a base from before
                self._db.execute("ALTER TABLE notices ADD COLUMN extra TEXT NOT NULL DEFAULT '{}'")

    def clear_notices(self):
        """Start a replay from zero, keeping the subscriptions."""
        with self._lock, self._db:
            for table in ("notices", "drafts", "deliveries", "reports", "signs", "departures", "settled"):
                self._db.execute(f"DELETE FROM {table}")

    def close(self):
        with self._lock:
            self._db.close()

    def _read(self, sql, *values):
        with self._lock:
            return [dict(row) for row in self._db.execute(sql, values)]

    def _write(self, sql, *values):
        with self._lock, self._db:
            return self._db.execute(sql, values)

    # Notices

    def _notices(self, sql, *values):
        """Each one with its `voices`, the media that say it, and `auto`, whether nobody reviewed it."""
        return [{"voices": [], "auto": False, "working": False, "vague": False, "causes": [], "sites": [], "codes": [], "near": "", "placed": "", "notes": [], "adds": False, "since": None, "kinds": [], "flow": "", **json.loads(row.pop("extra")), **row}
                for row in self._read(sql, *values)]

    def add_notice(self, notice, event=None):
        with self._lock, self._db:
            columns = ("section", "km_from", "km_to", "status", "text", "source", "url",
                       "published_at", "expires_at", "confirmed_at")
            extra = json.dumps({key: notice[key] for key in EXTRA if notice.get(key)}, ensure_ascii=False)
            new = self._db.execute(
                f"INSERT INTO notices (event, extra, {', '.join(columns)}) VALUES (?, ?{', ?' * len(columns)})",
                (event, extra, *(notice[c] for c in columns))).lastrowid
            if event is None:
                self._db.execute("UPDATE notices SET event = id WHERE id = ?", (new,))
        return self.notice(new)

    def notice(self, notice_id):
        return next(iter(self._notices("SELECT * FROM notices WHERE id = ?", notice_id)), None)

    def back(self, notice_id, voices):
        """Others say the same: only the list of who says it changes."""
        with self._lock, self._db:
            extra = json.loads(self._db.execute("SELECT extra FROM notices WHERE id = ?", (notice_id,)).fetchone()["extra"])
            self._db.execute("UPDATE notices SET extra = ? WHERE id = ?", (json.dumps({**extra, "voices": voices}, ensure_ascii=False), notice_id))

    def mark(self):
        """It changes when there is something new to think about: what somebody says of a road, or a notice."""
        return tuple(self._read("SELECT (SELECT MAX(rowid) FROM articles WHERE claims != '[]') AS said, (SELECT MAX(id) FROM notices) AS last, "
                                "(SELECT SUM(withdrawn) FROM notices) AS gone, (SELECT read_at FROM kept WHERE name = 'alone') AS alone")[0].values())

    def withdraw(self, notice_id, now):
        self._write("UPDATE notices SET withdrawn = ? WHERE id = ?", now, notice_id)

    def changed_since(self, moment):
        """Every notice published or withdrawn since then, also the withdrawn ones."""
        return self._notices("SELECT * FROM notices WHERE max(confirmed_at, withdrawn) >= ?", moment)

    def before(self, notice):
        """The notices of the same event that this one replaces, the oldest first."""
        return self._notices("SELECT * FROM notices WHERE event = ? AND NOT withdrawn AND (published_at, id) < (?, ?) "
                          "ORDER BY published_at, id", notice["event"], notice["published_at"], notice["id"])

    def events(self):
        """Notices of each event, newest first: [[latest, ..., first], ...]."""
        events = {}
        for row in self._notices("SELECT * FROM notices WHERE NOT withdrawn "
                                 "ORDER BY published_at DESC, id DESC"):
            events.setdefault(row["event"], []).append(row)
        return list(events.values())

    # What was read, so that a restart does not begin from nothing, and how each reading went

    def keep(self, name, read_at, value):
        self._write("INSERT OR REPLACE INTO kept VALUES (?, ?, ?)", name, read_at,
                    zlib.compress(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()))

    def kept(self, name):
        """(when it was read, the value), or (None, None)."""
        for row in self._read("SELECT read_at, value FROM kept WHERE name = ?", name):
            return row["read_at"], json.loads(zlib.decompress(row["value"]))
        return None, None

    def add_reading(self, source, at, seconds, error=None):
        self._write("INSERT INTO readings (source, at, seconds, error) VALUES (?, ?, ?, ?)", source, at, seconds, error)

    def readings(self, since):
        """{source: {"readings": how many, "failed": how many, "seconds": the usual time of a good one}}"""
        return {row["source"]: {"readings": row["n"], "failed": row["failed"], "seconds": row["seconds"] and round(row["seconds"], 1)}
                for row in self._read("SELECT source, COUNT(*) AS n, SUM(error IS NOT NULL) AS failed, "
                                      "AVG(CASE WHEN error IS NULL THEN seconds END) AS seconds "
                                      "FROM readings WHERE at > ? GROUP BY source", since)}

    def drop_readings(self, before):
        self._write("DELETE FROM readings WHERE at <= ?", before)

    def ready(self):
        """Whether the database answers and can be written."""
        try:
            self._write("DELETE FROM readings WHERE id < 0")
            return True
        except sqlite3.Error:
            return False

    # Drafts: what the readers found, waiting for the editor

    def add_draft(self, key, source, url, title, text, published_at, suggestion=None):
        self._write("INSERT OR IGNORE INTO drafts (key, source, url, title, text, published_at, suggestion) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    key, source, url, title, text, published_at, json.dumps(suggestion or {}))
        return self.draft(key)

    def draft(self, key):
        """A draft by its key or its number, also if it is closed."""
        for row in self._read("SELECT * FROM drafts WHERE key = ? OR id = ?", key, key):
            return {**row, "suggestion": json.loads(row["suggestion"])}
        return None

    def change_draft(self, draft_id, title, text, published_at, suggestion):
        self._write("UPDATE drafts SET title = ?, text = ?, published_at = ?, suggestion = ? WHERE id = ?",
                    title, text, published_at, json.dumps(suggestion), draft_id)

    def has_draft(self, key):
        return bool(self._read("SELECT 1 FROM drafts WHERE key = ?", key))

    def open_drafts(self):
        rows = self._read("SELECT * FROM drafts WHERE open ORDER BY published_at DESC")
        return [{**row, "suggestion": json.loads(row["suggestion"])} for row in rows]

    def close_draft(self, draft_id):
        self._write("UPDATE drafts SET open = 0 WHERE id = ?", draft_id)

    # What the media say, and what was done with it

    def add_article(self, article):
        self._write("INSERT OR IGNORE INTO articles VALUES (?, ?, ?, ?, ?, ?)", article["key"], article["outlet"], article["title"],
                    article["at"], json.dumps(article["claims"], ensure_ascii=False), json.dumps(article["marks"]))

    def has_article(self, key):
        return bool(self._read("SELECT 1 FROM articles WHERE key = ?", key))

    def articles(self, since):
        """The ones that say something about a road."""
        return [{**row, "claims": json.loads(row["claims"]), "marks": json.loads(row["marks"])}
                for row in self._read("SELECT * FROM articles WHERE at > ? AND claims != '[]' ORDER BY at", since)]

    def evidence(self, event, since):
        """What every source said of a case: [(outlet, claim), ...]"""
        return [(row["outlet"], json.loads(row["claims"])[row["number"]]) for row in self._read(
            "SELECT a.outlet, a.claims, s.number FROM settled s JOIN articles a ON a.key = s.article JOIN notices n ON n.id = s.notice "
            "WHERE n.event = ? AND a.at > ? ORDER BY a.at", event, since)]

    def drop_articles(self, before):
        self._write("DELETE FROM articles WHERE at <= ?", before)
        self._write("DELETE FROM settled WHERE article NOT IN (SELECT key FROM articles)")

    def settle(self, claims, notice=None, draft=None):
        """These claims, [(article, number), ...], are already in a notice or wait for the editor in a draft. Without
        either, there is nothing to do with them."""
        with self._lock, self._db:
            self._db.executemany("INSERT INTO settled VALUES (?, ?, ?, ?) ON CONFLICT (article, number) DO UPDATE SET "
                                 "notice = coalesce(excluded.notice, notice), draft = coalesce(excluded.draft, draft)",
                                 [(*claim, notice, draft) for claim in claims])

    def settled(self):
        return {(row["article"], row["number"]): row for row in self._read("SELECT * FROM settled")}

    # Who can publish from Telegram

    def add_editor(self, chat, name, now):
        self._write("INSERT OR REPLACE INTO editors VALUES (?, ?, ?)", chat, name, now)

    def editors(self):
        return self._read("SELECT * FROM editors ORDER BY since")

    def drop_editor(self, chat):
        self._write("DELETE FROM editors WHERE chat = ?", chat)

    # Reports of travellers

    def add_report(self, chat, trip, stop, kind, at):
        """The newest report of a person replaces the previous one of that trip."""
        with self._lock, self._db:
            self._db.execute("DELETE FROM reports WHERE chat = ? AND trip = ?", (chat, trip))
            self._db.execute("INSERT INTO reports (chat, trip, stop, kind, at) VALUES (?, ?, ?, ?, ?)",
                             (chat, trip, stop, kind, at))

    def last_report(self, chat):
        return self._read("SELECT MAX(at) AS at FROM reports WHERE chat = ?", chat)[0]["at"]

    def reports_since(self, moment):
        """Without the chat: nobody else needs to know who said it."""
        return self._read("SELECT id, trip, stop, kind, at FROM reports WHERE at > ? AND NOT hidden", moment)

    def hide_reports(self, ids):
        marks = ", ".join("?" * len(ids))
        self._write(f"UPDATE reports SET hidden = 1 WHERE id IN ({marks})", *ids)

    def add_sign(self, event, chat, kind, at):
        """How somebody found the road of a notice. The newest answer of a person replaces the one before."""
        self._write("INSERT OR REPLACE INTO signs VALUES (?, ?, ?, ?)", event, chat, kind, at)

    def signs(self, event, since):
        """Without the chat: nobody else needs to know who said it."""
        return self._read("SELECT kind, at FROM signs WHERE event = ? AND at > ?", event, since)

    def drop_signs(self, before):
        self._write("DELETE FROM signs WHERE at <= ?", before)

    def drop_reports(self, before):
        self._write("DELETE FROM reports WHERE at <= ?", before)

    # Subscriptions

    def toggle(self, chat, trip):
        if self._write("DELETE FROM subscriptions WHERE chat = ? AND trip = ?", chat, trip).rowcount:
            return False
        self._write("INSERT INTO subscriptions VALUES (?, ?)", chat, trip)
        return True

    def trips_of(self, chat):
        return {row["trip"] for row in self._read("SELECT trip FROM subscriptions WHERE chat = ?", chat)}

    def subscribers(self, trips):
        marks = ", ".join("?" * len(trips))
        return [row["chat"] for row in self._read(
            f"SELECT DISTINCT chat FROM subscriptions WHERE trip IN ({marks})", *trips)]

    def followers(self, now):
        """{trip: [chat, ...]} of who follows it or has not arrived yet."""
        found = {}
        for row in self._read("SELECT trip, chat FROM subscriptions UNION SELECT trip, chat FROM departures WHERE until > ?", now):
            found.setdefault(row["trip"], []).append(row["chat"])
        return found

    def claim_told(self, bulletin, chat):
        """True only the first time that a bulletin goes to a person."""
        return bool(self._write("INSERT OR IGNORE INTO told VALUES (?, ?)", bulletin, chat).rowcount)

    def untold(self, bulletin, chat):
        """It did not arrive: in a moment it is tried again."""
        self._write("DELETE FROM told WHERE bulletin = ? AND chat = ?", bulletin, chat)

    def forget(self, chat):
        """Delete everything known about a person."""
        with self._lock, self._db:
            for table in ("subscriptions", "deliveries", "told", "reports", "signs", "departures", "editors"):
                self._db.execute(f"DELETE FROM {table} WHERE chat = ?", (chat,))

    # Departures: who asked for a message before leaving, one for each trip. They are deleted when it ends.

    def add_departure(self, chat, trip, leave_at, until, write_at, written=False):
        self._write("INSERT OR REPLACE INTO departures VALUES (?, ?, ?, ?, ?, ?)", chat, trip, leave_at, until, write_at, written)

    def drop_departure(self, chat, trip, leave_at):
        return bool(self._write("DELETE FROM departures WHERE chat = ? AND trip = ? AND leave_at = ?", chat, trip, leave_at).rowcount)

    def departures_of(self, chat, now):
        return self._read("SELECT * FROM departures WHERE chat = ? AND until > ? ORDER BY leave_at", chat, now)

    def travellers(self, trips, now):
        """Who has not arrived yet and takes one of these trips."""
        marks = ", ".join("?" * len(trips))
        return [row["chat"] for row in self._read(
            f"SELECT DISTINCT chat FROM departures WHERE until > ? AND trip IN ({marks})", now, *trips)]

    def to_write(self, now):
        return self._read("SELECT * FROM departures WHERE NOT written AND write_at <= ? ORDER BY leave_at", now)

    def mark_written(self, departure, written=True):
        """True only for the first one that marks it, so nobody gets the same message twice."""
        return bool(self._write("UPDATE departures SET written = ? WHERE chat = ? AND trip = ? AND leave_at = ? AND written != ?",
                                written, departure["chat"], departure["trip"], departure["leave_at"], written).rowcount)

    def drop_arrived(self, now):
        self._write("DELETE FROM departures WHERE until <= ? AND written", now)

    def claim_delivery(self, notice_id, chat):
        """True only the first time, so nobody gets the same notice twice."""
        return bool(self._write("INSERT OR IGNORE INTO deliveries VALUES (?, ?, 'sending')",
                                notice_id, chat).rowcount)

    def delivery_result(self, notice_id, chat, result):
        self._write("UPDATE deliveries SET result = ? WHERE notice = ? AND chat = ?", result, notice_id, chat)

    def undelivered(self, now):
        """(notice, chat) of what a failure of the network stopped, while it is still the news."""
        return [(row["notice"], row["chat"]) for row in self._read(
            "SELECT d.notice, d.chat FROM deliveries d JOIN notices n ON n.id = d.notice WHERE d.result = 'failed' "
            "AND NOT n.withdrawn AND n.expires_at > ? AND NOT EXISTS (SELECT 1 FROM notices later WHERE later.event = n.event "
            "AND NOT later.withdrawn AND (later.published_at, later.id) > (n.published_at, n.id))", now)]

    def reclaim_delivery(self, notice_id, chat):
        return bool(self._write("UPDATE deliveries SET result = 'sending' WHERE notice = ? AND chat = ? AND result = 'failed'",
                                notice_id, chat).rowcount)

    def reached(self, notice_id):
        """Who received a notice."""
        return [row["chat"] for row in self._read(
            "SELECT chat FROM deliveries WHERE notice = ? AND result = 'sent'", notice_id)]

    def delivery_counts(self):
        counts = {}
        for row in self._read("SELECT notice, result, COUNT(*) AS n FROM deliveries GROUP BY notice, result"):
            counts.setdefault(row["notice"], {})[row["result"]] = row["n"]
        return counts
