"""Offline catalog workload. Run with python3 -m tests.benchmark 10000."""

import json
import sys
import tempfile
import time
from pathlib import Path

from movies.catalog import HOUR, prepare
from movies.storage import storage


class Fixture:
    def __init__(self, size):
        self.calls = 0
        self.payload = json.dumps([
            dict(id=i, title=f"Movie {i}", title_original=f"Original {i}", title_ru=f"Фильм {i}",
                 year=2025, description_ru="Описание фильма. " * 25, genres=["Drama", "Adventure"],
                 countries=["UK"], actors=[{"name": f"Actor {n}"} for n in range(10)],
                 directors=["Director"], runtime=7200, imdb_rating=7.1, imdb_votes=1000,
                 covers={"big": f"https://example.invalid/{i}.jpg"}, watched=True, start_from=123)
            for i in range(1, size + 1)
        ], ensure_ascii=False).encode()

    def family(self):
        self.calls += 1
        return {}, 0

    def catalog(self):
        self.calls += 1
        return json.loads(self.payload)


def run(directory, size):
    fixture = Fixture(size)
    print(f"{size} movies, synthetic JSON {len(fixture.payload) / 2**20:.2f} MiB")
    for phase in ("cold", "warm", "expired"):
        fixture.calls = 0
        start = time.perf_counter()
        with storage(directory, write=True) as db:
            if phase == "expired":
                db.put("catalog", dict(db.get("catalog"), at=time.time() - HOUR))
            prepare(fixture, db, {"fid": 0})
            db.publish()
        ready = time.perf_counter()
        with storage(directory) as db:
            assert sum(1 for _ in db.movies()) == size
        elapsed = time.perf_counter() - ready
        mb = (directory / "movies.db").stat().st_size / 2**20
        print(f"{phase}: calls={fixture.calls} prepare={ready-start:.3f}s "
              f"read={elapsed:.3f}s SQLite={mb:.2f} MiB")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp), int(sys.argv[1]) if len(sys.argv) > 1 else 10000)
