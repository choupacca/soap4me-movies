"""Private state in the current Kodi profile, never the Kodi library database."""

import json
import sqlite3
from contextlib import contextmanager


class Problem(Exception):
    """Localized message ID and optional safe arguments, never a server response."""


class Temporary(Problem):
    pass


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
        return json.loads(row[0]) if row else self.get("sample", {}).get(mid)

    def count(self):
        count = self.db.execute("SELECT COUNT(*) FROM movies").fetchone()[0]
        return count or len(self.get("sample", {}))

    def movies(self):
        for mid, data in self.db.execute("SELECT mid, data FROM movies"):
            yield mid, json.loads(data)
        yield from self.get("sample", {}).items()

    def save_movie(self, mid, movie):
        self.db.execute("REPLACE INTO movies VALUES (?,?)",
                        (mid, json.dumps(movie, ensure_ascii=False, separators=(",", ":"))))

    def enrich(self, mid, movie, extra):
        enriched = {**extra, **movie}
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
            if write:
                db.execute("BEGIN IMMEDIATE")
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
