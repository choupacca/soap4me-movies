"""Kodi 22 library integration. The scanner reads only the committed catalog."""

import json
from datetime import datetime
from itertools import islice

import xbmc
import xbmcgui
import xbmcplugin

from .catalog import title
from .storage import Problem

ROOT = "plugin://plugin.video.soap4.me.movies/"
LIBRARY = ROOT + "library/"


def source(profile):
    return LIBRARY + profile["scope"] + "/"


class RpcRejected(Problem):
    """Kodi explicitly rejected the request, so it can be retried on the next sync."""


def rpc(method, **params):
    request = dict(jsonrpc="2.0", id=1, method=method, params=params)
    raw = xbmc.executeJSONRPC(json.dumps(request))
    try:
        reply = json.loads(raw)
    except (ValueError, TypeError):
        raise Problem(30018) from None
    if not isinstance(reply, dict):
        raise Problem(30018)
    if "error" in reply:
        # Only a complete rejection for this request can clear the recovery entry.
        error = reply["error"]
        if ("result" not in reply and reply.get("jsonrpc") == request["jsonrpc"]
                and type(reply.get("id")) is int and reply["id"] == request["id"]
                and isinstance(error, dict) and type(error.get("code")) is int
                and isinstance(error.get("message"), str) and error["message"].strip()):
            raise RpcRejected(30018)
        raise Problem(30018)
    result = reply.get("result")
    if method in ("VideoLibrary.SetMovieDetails", "VideoLibrary.SetSourceContent"):
        if result != "OK":
            raise Problem(30018)
    elif not isinstance(result, dict):
        raise Problem(30018)
    elif method == "VideoLibrary.GetMovieDetails" and not isinstance(result.get("moviedetails"), dict):
        raise Problem(30018)
    return result


def movie_count(prefix=None):
    params = {"limits": {"end": 1}}
    if prefix:
        params["filter"] = dict(field="path", operator="startswith", value=prefix)
    return rpc("VideoLibrary.GetMovies", **params)["limits"]["total"]


def existing(profile):
    if xbmc.getCondVisibility("Library.IsScanningVideo"):
        raise Problem(30020)
    # Check source ownership before requesting individual viewer fields.
    count = movie_count(LIBRARY)
    if count and (not profile or movie_count(source(profile)) != count):
        raise Problem(30019)
    return count


def check_grouping(count):
    # Kodi may fold a new movie into an unrelated local copy by title and year.
    if movie_count() > count:
        mode = rpc("Settings.GetSettingValue", setting="videolibrary.similarvideoaction")
        if mode["value"] != 0:
            raise Problem(30021)


def update_titles(profile, store, russian):
    path = source(profile)
    result = rpc("VideoLibrary.GetMovies", properties=["file", "title", "uniqueid"],
                 filter=dict(field="path", operator="startswith", value=path))
    records = result.get("movies", [])
    changes = []
    for record in records:
        mid = record.get("uniqueid", {}).get("soap4me")
        movie = store.movie(mid) if isinstance(mid, str) else None
        if not movie or record["file"] != path + "?id=" + mid:
            raise Problem(30019)
        label = title(movie, russian)
        if record["title"] != label and record["title"] == title(movie, not russian):
            changes.append((record, label))
    # A normal scan skips known paths. Preserve manually edited titles.
    for record, label in changes:
        current = rpc("VideoLibrary.GetMovieDetails", movieid=record["movieid"],
                      properties=["file", "title", "uniqueid"])["moviedetails"]
        if all(current[k] == record[k] for k in ("file", "uniqueid", "title")):
            rpc("VideoLibrary.SetMovieDetails", movieid=record["movieid"], title=label)


def scan(profile):
    rpc("VideoLibrary.SetSourceContent", path=source(profile), content="movies",
        scraperid="metadata.local", scanrecursive=False, usedirectorynames=False,
        noupdate=True, refresh=True)


def sync_summary(result, strings):
    lines = [
        strings(30079).format(result["new"], result["updated"]),
        strings(30080).format(result["added"], result["removed"]),
        strings(30081).format(result["watched"], result["requests"]),
    ]
    if result["skipped"]:
        lines.append(strings(30068).format(result["skipped"]))
    return "\n".join(lines)


def status(store, directory, profile, strings):
    """Report Kodi's actual scoped count, including while its scan is running."""
    catalog = store.get("catalog", {})
    count = catalog.get("count", len(catalog.get("rows", {})))
    updated = (datetime.fromtimestamp(catalog["at"]).strftime("%Y-%m-%d %H:%M")
               if catalog.get("at") else strings(30036))
    size = (directory / "movies.db").stat().st_size / (1024 * 1024)
    if not profile:
        name, imported = strings(30037), 0
    else:
        name = (profile.get("name") or f"#{profile['fid']}") if profile["fid"] else strings(30008)
        if not store.get("verified"):
            name += " " + strings(30038)
        try:
            imported = movie_count(source(profile))
        except (Problem, KeyError):
            imported = strings(30039)
    lines = [
        strings(30031).format(name),
        strings(30032).format(count) + "    •    " + strings(30033).format(imported),
        strings(30034).format(size),
        strings(30035).format(updated),
    ]
    if xbmc.getCondVisibility("Library.IsScanningVideo"):
        lines.append(strings(30040))
    result = store.get("last_sync")
    if result:
        stamp = datetime.fromtimestamp(result["at"]).strftime("%Y-%m-%d %H:%M")
        lines.extend(["", strings(30078).format(stamp), sync_summary(result, strings)])
    return "\n".join(lines)


def scan_rows(store, path):
    """Pass set.poster to the native scanner only when creating a new set."""
    first = {}
    for mid, movie in store.movies():
        name = movie.get("set")
        if name and movie.get("poster"):
            candidate = (movie.get("year", 10000), int(mid), movie["poster"])
            first[name] = min(first.get(name, candidate), candidate)
    if first:
        try:
            if movie_count() != movie_count(path):
                first.clear()  # A mixed library may contain a renamed or shared set.
            else:
                sets = rpc("VideoLibrary.GetMovieSets", properties=["title"])
                for entry in sets.get("sets", []):
                    first.pop(entry["title"], None)
        except (Problem, KeyError, AttributeError, TypeError, ValueError):
            first.clear()
    for mid, movie in store.movies():
        name = movie.get("set")
        if name in first:
            movie["set_poster"] = first[name][2]
        yield mid, movie


def item(mid, movie, russian, url):
    label = title(movie, russian)
    result = xbmcgui.ListItem(label=label, path=url, offscreen=True)
    result.setProperty("IsPlayable", "true")
    info = result.getVideoInfoTag()
    info.setMediaType("movie")
    for service in ("imdb", "kinopoisk"):
        if movie.get(service + "_id"):
            info.setUniqueID(movie[service + "_id"], service, False)
    info.setUniqueID(mid, "soap4me", True)
    info.setTitle(label)
    for key, setter in (("title_original", info.setOriginalTitle), ("year", info.setYear),
                        ("plot", info.setPlot), ("genres", info.setGenres),
                        ("countries", info.setCountries), ("directors", info.setDirectors),
                        ("writers", info.setWriters), ("interests", info.setTags),
                        ("content_rating", info.setMpaa),
                        ("duration", info.setDuration), ("set", info.setSet)):
        if movie.get(key):
            setter(movie[key])
    art = {}
    if movie.get("poster"):
        art.update(poster=movie["poster"], thumb=movie["poster"])
    if movie.get("set_poster"):
        art["set.poster"] = movie["set_poster"]
    if art:
        result.setArt(art)
    if movie.get("actors"):
        info.setCast([xbmc.Actor(name) for name in movie["actors"]])
    default = True
    for service in ("imdb", "kinopoisk", "soap"):
        if service in movie:
            score, votes = movie[service]
            info.setRating(score, votes, service, default)
            default = False
    return result


def listing(handle, path, rows, russian, total=1):
    """Send bounded batches to Kodi and stop as soon as the scanner cancels."""
    xbmcplugin.setContent(handle, "movies")
    rows = iter(rows)
    while True:
        batch = []
        for mid, movie in islice(rows, 100):
            url = path + "?id=" + mid
            batch.append((url, item(mid, movie, russian, url), False))
        if not batch:
            break
        if not xbmcplugin.addDirectoryItems(handle, batch, total):
            xbmcplugin.endOfDirectory(handle, succeeded=False, cacheToDisc=False)
            return
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
