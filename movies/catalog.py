"""Keep verified viewer flags separate from static movie data."""

import re
import time
from html import unescape
from urllib.parse import urlsplit

from .api import positive
from .storage import Problem, Temporary, with_plot


def text(value):
    return value.strip() if isinstance(value, str) else ""


def label(value):
    return unescape(text(value))


def names(value):
    if not isinstance(value, list):
        value = value.split(",") if isinstance(value, str) else [value]
    return list(dict.fromkeys(filter(None, (
        label(v.get("name") if isinstance(v, dict) else v) for v in value))))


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
    movie = {k: label(raw.get(k)) for k in ("title", "title_original", "title_ru")}
    for key in ("genres", "actors", "directors", "writers", "interests"):
        movie[key] = names(raw.get(key))
    countries = raw.get("countries")
    if isinstance(countries, str):
        countries = re.sub(r"(?<=[A-Z])\. (?=[A-Z]{2}\b)", ", ", countries)
    aliases = {"us": "US", "США": "US", "ca": "CA"}
    movie["countries"] = list(dict.fromkeys(aliases.get(c, c) for c in names(countries)))
    movie["content_rating"] = label(raw.get("content_rating"))
    for key, pattern in (("imdb_id", r"tt[0-9]+"), ("kinopoisk_id", r"[0-9]+")):
        value = text(raw.get(key))
        if re.fullmatch(pattern, value):
            movie[key] = value
    movie["description"] = label(raw.get("description"))
    movie["description_ru"] = label(raw.get("description_ru"))
    movie["duration"] = duration(raw.get("runtime"))
    year = positive(raw.get("year"))
    if year and 1000 <= year <= 9999:
        movie["year"] = year
    covers = raw.get("covers")
    if isinstance(covers, dict):
        movie["small"] = web_url(covers.get("small"), True)
        movie["poster"] = web_url(covers.get("big"), True) or movie["small"]
    franchise = raw.get("franchise")
    movie["set"] = label(franchise.get("name") if isinstance(franchise, dict) else franchise)
    for service in ("imdb", "kinopoisk", "soap"):
        try:
            score = float(str(raw.get(service + "_rating")).replace(",", "."))
        except ValueError:
            continue
        if 0 < score <= 10:
            movie[service] = [score, positive(raw.get(service + "_votes")) or 0]
    return with_plot({k: v for k, v in movie.items() if v})


def detail_metadata(mid, raw):
    """Require a matching card. Empty optional values are legitimate."""
    if positive(raw.get("id")) != int(mid):
        raise Problem(30016)
    fields = {"description_ru": str, "description": str, "actors": list, "genres": list}
    if not fields.keys() & raw.keys() or any(
            raw.get(k) is not None and not isinstance(raw[k], kind) for k, kind in fields.items()):
        raise Problem(30016)
    return metadata(raw)


def title(movie, russian):
    order = ("title_ru", "title", "title_original") if russian else ("title", "title_original", "title_ru")
    return next((movie[k] for k in order if movie.get(k)), "")


def flag(value):
    # Unknown, missing and malformed fields must never clear a mark.
    if isinstance(value, bool):
        return value
    if isinstance(value, (str, int)) and str(value) in ("0", "1"):
        return str(value) == "1"
    return None


def normalize(rows, marks=None):
    if not isinstance(rows, list):
        raise Temporary(30016)
    catalog = {}
    for raw in rows:
        mid = positive(raw.get("id")) if isinstance(raw, dict) else None
        if mid and str(mid) not in catalog:
            item = metadata(raw)
            if title(item, False):
                # Avoid redundant requests if a catalog already includes detail fields.
                if item.get("plot") and all(isinstance(raw.get(k), list)
                                            for k in ("actors", "directors", "genres")):
                    item["complete"] = True
                catalog[str(mid)] = dict(item, uhd=uhd(raw))
                if marks is not None:
                    pair = (flag(raw.get("liked")), flag(raw.get("watched")))
                    if pair != (None, None):
                        marks[str(mid)] = pair
    if not catalog:
        raise Temporary(30016)
    return catalog


def verify_profile(client, store, profile):
    profiles, selected = client.family()
    store.check_downloads(selected == profile["fid"])
    if selected != profile["fid"]:
        store.put("verified", False)
        raise Problem(30017)
    name = profiles.get(selected)
    if profile.get("name") != name:
        profile["name"] = name
        store.put("profile", profile)
    store.put("verified", True)


def prepare(client, store, profile, marks=None):
    """Refresh on every manual sync. Preserve the last snapshot on outages."""
    fresh = {}
    try:
        verify_profile(client, store, profile)
        rows = normalize(client.catalog(), fresh)
    except Temporary as exc:
        if not store.get("catalog") or not store.get("verified"):
            raise
        return exc.args[0]

    verify_profile(client, store, profile)
    if marks is not None:
        marks.update(fresh)
    for mid, movie in store.get("sample", {}).items():
        movie.pop("checked", None)
        store.save_movie(mid, movie)
    store.put("sample", {})
    store.restart_batch()
    for mid, card in rows.items():
        store.stage(mid, with_plot(card))
    store.put("catalog", {"at": time.time(), "count": len(rows)})
