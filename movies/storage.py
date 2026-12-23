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


@contextmanager
def storage(directory, write=False):
    directory.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(directory / "movies.db"), timeout=1, isolation_level=None)
    try:
        try:
            db.execute("CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT)")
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
