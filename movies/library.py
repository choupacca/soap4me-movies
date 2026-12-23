"""Kodi 22 library integration. The scanner reads only the committed sample."""

import json

import xbmc
import xbmcgui
import xbmcplugin

from .catalog import title
from .storage import Problem

ROOT = "plugin://plugin.video.soap4.me.movies/"
LIBRARY = ROOT + "library/"


def source(profile):
    return LIBRARY + profile["scope"] + "/"


def rpc(method, **params):
    request = dict(jsonrpc="2.0", id=1, method=method, params=params)
    reply = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
    if "result" not in reply:
        raise Problem(30018)
    return reply["result"]


def existing(profile):
    if xbmc.getCondVisibility("Library.IsScanningVideo"):
        raise Problem(30020)
    result = rpc("VideoLibrary.GetMovies", properties=["file", "title", "uniqueid"],
                 filter=dict(field="path", operator="startswith", value=LIBRARY))
    records = result.get("movies", [])
    for record in records:
        if not profile or not record["file"].startswith(source(profile) + "?id="):
            raise Problem(30019)
    return records


def check_grouping(records):
    # Kodi may fold a new movie into an unrelated local copy by title and year.
    total = rpc("VideoLibrary.GetMovies", limits={"end": 1})["limits"]["total"]
    if total > len(records):
        mode = rpc("Settings.GetSettingValue", setting="videolibrary.similarvideoaction")
        if mode["value"] != 0:
            raise Problem(30021)


def scan(profile, sample, russian, records):
    path = source(profile)
    for record in records:
        mid = record.get("uniqueid", {}).get("soap4me")
        if mid not in sample or record["file"] != path + "?id=" + mid:
            raise Problem(30019)
        movie = sample[mid]
        label = title(movie, russian)
        if record["title"] != label and record["title"] == title(movie, not russian):
            # A normal scan skips known paths. Preserve manually edited titles.
            current = rpc("VideoLibrary.GetMovieDetails", movieid=record["movieid"],
                          properties=["file", "title", "uniqueid"])["moviedetails"]
            if all(current[k] == record[k] for k in ("file", "uniqueid", "title")):
                rpc("VideoLibrary.SetMovieDetails", movieid=record["movieid"], title=label)
    rpc("VideoLibrary.SetSourceContent", path=path, content="movies",
        scraperid="metadata.local", scanrecursive=False, usedirectorynames=False,
        noupdate=True, refresh=True)


def item(mid, movie, russian, url):
    label = title(movie, russian)
    result = xbmcgui.ListItem(label=label, path=url, offscreen=True)
    result.setProperty("IsPlayable", "true")
    info = result.getVideoInfoTag()
    info.setMediaType("movie")
    info.setUniqueID(mid, "soap4me", True)
    info.setTitle(label)
    for key, setter in (("title_original", info.setOriginalTitle), ("year", info.setYear),
                        ("plot", info.setPlot), ("genres", info.setGenres),
                        ("countries", info.setCountries), ("directors", info.setDirectors),
                        ("duration", info.setDuration), ("set", info.setSet)):
        if movie.get(key):
            setter(movie[key])
    if movie.get("poster"):
        result.setArt({"poster": movie["poster"], "thumb": movie["poster"]})
    if movie.get("actors"):
        info.setCast([xbmc.Actor(name) for name in movie["actors"]])
    default = True
    for service in ("imdb", "kinopoisk", "soap"):
        if service in movie:
            score, votes = movie[service]
            info.setRating(score, votes, service, default)
            default = False
    return result


def listing(handle, path, rows, russian):
    xbmcplugin.setContent(handle, "movies")
    for mid, movie in rows.items():
        url = path + "?id=" + mid
        xbmcplugin.addDirectoryItem(handle, url, item(mid, movie, russian, url), False)
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
