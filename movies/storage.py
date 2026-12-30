"""Private state in the current Kodi profile, never the Kodi library database."""

import json
import sqlite3
from contextlib import contextmanager


class Problem(Exception):
    """Localized message ID and optional safe arguments, never a server response."""


class Temporary(Problem):
    pass


def with_plot(movie):
    # Older caches kept the Russian text only in plot, with description as fallback.
    if movie.get("plot") and movie["plot"] != movie.get("description"):
        movie.setdefault("description_ru", movie["plot"])
    plot = movie.get("description_ru") or movie.get("description")
    if plot:
        movie["plot"] = plot
    return movie


def encode(movie):
    # The display plot is derived. Avoid duplicating a long text in SQLite.
    fields = {k: v for k, v in movie.items() if k != "plot"}
    return json.dumps(fields, ensure_ascii=False, separators=(",", ":"))


def merge(base, update):
    merged = {**base, **update}
    for key in ("poster", "small"):
        old, new = base.get(key, ""), update.get(key, "")
        if old.startswith("https://") and new == old.replace("https:", "http:", 1):
            merged[key] = old
    merged.pop("plot", None)
    return with_plot(merged)


class Store:
    def __init__(self, db):
        self.db = db

    def get(self, key, default=None):
        row = self.db.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self, key, value):
        self.db.execute("REPLACE INTO state VALUES (?,?)",
                        (key, json.dumps(value, ensure_ascii=False)))

    def movie(self, mid):
        row = self.db.execute("SELECT data FROM movies WHERE mid=?", (mid,)).fetchone()
        # The previous release keeps the ten imported cards in one JSON object.
        movie = json.loads(row[0]) if row else self.get("sample", {}).get(mid)
        return with_plot(movie) if movie else None

    def count(self):
        count = self.db.execute("SELECT COUNT(*) FROM movies").fetchone()[0]
        return count or len(self.get("sample", {}))

    def movies(self):
        for mid, data in self.db.execute("SELECT mid, data FROM movies"):
            yield mid, with_plot(json.loads(data))
        for mid, movie in self.get("sample", {}).items():
            yield mid, with_plot(movie)

    def save_movie(self, mid, movie):
        self.db.execute("REPLACE INTO movies VALUES (?,?)", (mid, encode(with_plot(movie))))

    def restart_batch(self):
        # Unfinished rows will be supplied by the refreshed catalog if still present.
        self.db.execute("DELETE FROM incoming WHERE ready=0")

    def batch_size(self):
        return self.db.execute("SELECT COUNT(*) FROM incoming").fetchone()[0]

    def stage(self, mid, card):
        # Include completed downloads from an interrupted run before merging a new list.
        staged = self.db.execute("SELECT data FROM incoming WHERE mid=?", (mid,)).fetchone()
        previous = with_plot(json.loads(staged[0])) if staged else self.movie(mid)
        merged = merge(previous or {}, card)
        if merged != previous:
            ready = previous is not None or bool(card.get("complete"))
            self.db.execute("REPLACE INTO incoming(mid,data,ready) VALUES (?,?,?)",
                            (mid, encode(merged), ready))

    def pending(self):
        rows = self.db.execute("SELECT mid FROM incoming WHERE ready=0 AND download IS NULL ORDER BY rowid")
        return [row[0] for row in rows]

    def finish(self, mid, extra):
        row = self.db.execute("SELECT data FROM incoming WHERE mid=?", (mid,)).fetchone()
        movie = merge(with_plot(json.loads(row[0])), extra)
        self.db.execute("UPDATE incoming SET download=? WHERE mid=?", (encode(movie), mid))

    def check_downloads(self, matched):
        # Keep the catalog row intact until a profile check covers this interval.
        if matched:
            self.db.execute("UPDATE incoming SET data=download, ready=1, download=NULL "
                            "WHERE download IS NOT NULL")
        else:
            self.db.execute("UPDATE incoming SET download=NULL WHERE download IS NOT NULL")

    def publish(self):
        new = updated = 0
        # Release pages as we go so SQLite can reuse them within this transaction.
        while True:
            rows = self.db.execute(
                "SELECT i.mid, i.data, m.data FROM incoming i LEFT JOIN movies m ON m.mid=i.mid "
                "WHERE i.ready=1 ORDER BY i.rowid LIMIT 100").fetchall()
            if not rows:
                return new, updated
            for mid, data, old in rows:
                if old is None:
                    new += 1
                else:
                    # Playback may have filled fields since the previous sync was paused.
                    previous = with_plot(json.loads(old))
                    merged = merge(previous, with_plot(json.loads(data)))
                    if merged != previous:
                        updated += 1
                    data = encode(merged)
                self.db.execute("DELETE FROM incoming WHERE mid=?", (mid,))
                self.db.execute("INSERT INTO movies(mid,data) VALUES (?,?) "
                                "ON CONFLICT(mid) DO UPDATE SET data=excluded.data", (mid, data))

    def checkpoint(self):
        # Keep each completed movie durable without exposing a partial scan.
        version = self.db.execute("PRAGMA data_version").fetchone()
        self.db.commit()
        try:
            self.db.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            raise Problem(30020) from None
        if version != self.db.execute("PRAGMA data_version").fetchone():
            # A different writer changed the snapshot or profile between transactions.
            self.db.rollback()
            raise Problem(30020)

    def viewer_writes(self):
        return {mid: (movieid, tag, watched) for mid, movieid, tag, watched in
                self.db.execute("SELECT mid,movieid,tag,watched FROM viewer_writes")}

    def start_viewer_write(self, mid, movieid, updates):
        # Kodi can commit a change even if the process never receives its reply.
        self.db.execute("REPLACE INTO viewer_writes VALUES (?,?,?,?)",
                        (mid, movieid, "tag" in updates, "playcount" in updates))
        self.checkpoint()

    def save_viewer_marks(self, history, completed):
        if not self.db.in_transaction:
            return  # Lost the writer lock during a checkpoint.
        self.put("viewer_marks", history)
        self.db.executemany("DELETE FROM viewer_writes WHERE mid=?", ((mid,) for mid in completed))

    def enrich(self, mid, movie, extra):
        enriched = merge(extra, movie)
        if enriched != movie:
            legacy = self.get("sample", {})
            if mid in legacy:
                legacy[mid] = enriched
                self.put("sample", legacy)
            else:
                self.save_movie(mid, enriched)
        return enriched

    def reset_catalog(self):
        self.db.execute("DELETE FROM movies")
        self.db.execute("DELETE FROM incoming")
        self.db.execute("DELETE FROM viewer_writes")
        self.put("viewer_marks", {})
        self.put("last_sync", None)
        self.put("catalog", {})
        self.put("sample", {})


@contextmanager
def storage(directory, write=False):
    directory.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(directory / "movies.db"), timeout=1, isolation_level=None)
    try:
        try:
            db.execute("CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS movies(mid TEXT PRIMARY KEY, data TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS incoming("
                       "mid TEXT PRIMARY KEY, data TEXT NOT NULL, ready INTEGER NOT NULL DEFAULT 0, download TEXT)")
            if write:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS viewer_writes("
                           "mid TEXT PRIMARY KEY, movieid INTEGER, tag INTEGER, watched INTEGER)")
                if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                    # Neither earlier schema verified the catalog before staging it.
                    if "download" not in {row[1] for row in db.execute("PRAGMA table_info(incoming)")}:
                        db.execute("ALTER TABLE incoming ADD COLUMN download TEXT")
                    if db.execute("DELETE FROM incoming").rowcount:
                        db.execute("DELETE FROM state WHERE key='catalog'")
                    db.execute("PRAGMA user_version=1")
        except sqlite3.OperationalError:
            raise Problem(30020) from None
        try:
            yield Store(db)
        except Problem:
            # Persist cooldowns and invalidations even when a request failed.
            db.commit()
            raise
        db.commit()
    finally:
        db.close()
