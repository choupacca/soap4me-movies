"""Normalize only static data. Never retain entire movie responses."""

import re
import time
from urllib.parse import urlsplit

from .api import positive
from .storage import Problem, Temporary

HOUR = 3600


def text(value):
    return value.strip() if isinstance(value, str) else ""


def names(value):
    if not isinstance(value, list):
        value = value.split(",") if isinstance(value, str) else [value]
    return list(dict.fromkeys(filter(None, (
        text(v.get("name") if isinstance(v, dict) else v) for v in value))))


def duration(value):
    if positive(value):
        return positive(value)
    value = text(value).lower()
    if re.fullmatch(r"\d{1,2}:[0-5]\d(?::[0-5]\d)?", value):
        parts = [int(x) for x in value.split(":")]
        return sum(n * scale for n, scale in zip(parts, (3600, 60, 1)))
    match = re.fullmatch(r"(?:(\d{1,2})\s*[чh]\.?)?\s*(?:(\d{1,3})\s*[мm]\.?)?", value)
    if match:
        hours, minutes = match.groups("0")
        return int(hours) * 3600 + int(minutes) * 60


def web_url(value, poster=False):
    value = text(value)
    try:
        parts = urlsplit(value)
        if (parts.scheme in ("https", "http") and parts.hostname and parts.username is None
                and "|" not in value and not any(c.isspace() for c in value)
                and not (poster and (parts.query or parts.fragment))):
            return value
    except ValueError:
        pass
    return ""


def uhd(raw):
    flag = str(raw.get("4k")).lower()
    labels = {q.upper() for q in names(raw.get("qualities"))}
    if flag in ("true", "1") or labels & {"4K", "UHD", "2160P"}:
        return True
    if flag in ("false", "0") or (labels and labels <= {"SD", "HD", "FHD", "720P", "1080P"}):
        return False


def metadata(raw):
    movie = {k: text(raw.get(k)) for k in ("title", "title_original", "title_ru")}
    for key in ("genres", "countries", "actors", "directors"):
        movie[key] = names(raw.get(key))
    movie["plot"] = text(raw.get("description_ru")) or text(raw.get("description"))
    movie["duration"] = duration(raw.get("runtime"))
    year = positive(raw.get("year"))
    if year and 1000 <= year <= 9999:
        movie["year"] = year
    covers = raw.get("covers")
    if isinstance(covers, dict):
        movie["poster"] = web_url(covers.get("big"), True) or web_url(covers.get("small"), True)
    franchise = raw.get("franchise")
    movie["set"] = text(franchise.get("name") if isinstance(franchise, dict) else franchise)
    for service in ("imdb", "kinopoisk", "soap"):
        try:
            score = float(str(raw.get(service + "_rating")).replace(",", "."))
        except ValueError:
            continue
        if 0 < score <= 10:
            movie[service] = [score, positive(raw.get(service + "_votes")) or 0]
    return {k: v for k, v in movie.items() if v}


def title(movie, russian):
    order = ("title_ru", "title", "title_original") if russian else ("title", "title_original", "title_ru")
    return next((movie[k] for k in order if movie.get(k)), "")


def normalize(rows):
    if not isinstance(rows, list):
        raise Temporary(30016)
    catalog = {}
    for raw in rows:
        mid = positive(raw.get("id")) if isinstance(raw, dict) else None
        if mid and str(mid) not in catalog:
            item = metadata(raw)
            if title(item, False):
                catalog[str(mid)] = dict(item, uhd=uhd(raw))
    if not catalog:
        raise Temporary(30016)
    return catalog


def verify_profile(client, store, profile):
    profiles, selected = client.family()
    if selected != profile["fid"]:
        store.put("verified", False)
        raise Problem(30017)
    name = profiles.get(selected)
    if profile.get("name") != name:
        profile["name"] = name
        store.put("profile", profile)
    store.put("verified", True)


def prepare(client, store, profile):
    """Expand the old snapshot on manual sync only. Never fetch individual cards."""
    cached = store.get("catalog", {})
    rows = cached.get("rows")  # Full list cached by the ten-movie build.
    updated = cached.get("at", 0)
    warning = None
    try:
        verify_profile(client, store, profile)
        if not cached or time.time() - updated >= HOUR:
            rows = normalize(client.catalog())
            updated = time.time()
    except Temporary as exc:
        if not cached or not store.get("verified"):
            raise
        warning = exc.args[0]

    if rows is not None:
        # Keep previous cards even when an ID disappears from the service.
        for mid, movie in store.get("sample", {}).items():
            movie.pop("checked", None)
            store.save_movie(mid, movie)
        store.put("sample", {})
        for mid, card in rows.items():
            previous = store.movie(mid) or {}
            merged = {**previous, **card}
            if merged != previous:
                store.save_movie(mid, merged)
        store.put("catalog", {"at": updated, "count": len(rows)})
    return warning
