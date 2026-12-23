"""Kodi plugin entry point for actions, offline scans and playback."""

import sys
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

from movies import library
from movies.api import Client, account_id
from movies.catalog import metadata, prepare, verify_profile, web_url
from movies.storage import Problem, storage

NAME = "Soap4.me Movies"


def log(event):
    xbmc.log(f"[{NAME}] {event}", xbmc.LOGINFO)


def choose(client, store, strings):
    profiles, current = client.family()
    choices = {0: strings(30008), **profiles}
    ids = list(choices)
    index = xbmcgui.Dialog().select(strings(30003), list(choices.values()),
                                  preselect=ids.index(current))
    if index < 0:
        return
    fid = ids[index]
    previous = store.get("profile")
    changed = not previous or (previous["account"], previous["fid"]) != (client.account, fid)
    if changed:
        # Never change the server profile if this library is already bound.
        library.existing(None)
    if fid != current:
        store.put("verified", False)
        client.switch(fid)
    if changed:
        previous = dict(account=client.account, fid=fid, scope=uuid.uuid4().hex)
        store.reset_catalog()
    store.put("profile", dict(previous, name=profiles.get(fid)))
    store.put("verified", True)
    xbmcgui.Dialog().notification(NAME, strings(30022))


class Startup(xbmc.Player):
    """Observe Kodi events briefly. Never control or retry playback."""

    def __init__(self):
        super().__init__()
        self.started = time.monotonic()
        self.done = False

    def event(self, stage):
        log(f"player={stage} ms={int((time.monotonic() - self.started) * 1000)}")

    def onPlayBackStarted(self):
        self.event("started")

    def onAVStarted(self):
        self.event("av")
        self.done = True

    def onPlayBackError(self):
        self.event("error")
        self.done = True

    def onPlayBackStopped(self):
        self.done = True

    def observe(self):
        monitor = xbmc.Monitor()
        while not self.done and not monitor.waitForAbort(0.25):
            if time.monotonic() - self.started >= 15:
                self.event("observation-ended")
                break


def play(handle, mid, movie, url, russian, addon):
    result = library.item(mid, movie, russian, url)
    hls = url.split("?", 1)[0].split("#", 1)[0].lower().endswith(".m3u8")
    mode = addon.getSettingInt("playback")
    use_isa = mode in (0, 1) and hls and xbmc.getCondVisibility("System.AddonIsEnabled(inputstream.adaptive)")
    if use_isa:
        result.setMimeType("application/vnd.apple.mpegurl")
        result.setContentLookup(False)
        result.setProperty("inputstream", "inputstream.adaptive")
        result.setProperty("inputstream.adaptive.stream_selection_type",
                           "ask-quality" if mode == 1 else "adaptive")
        if mode == 0:
            limit = {1: "720p", 2: "1080p", 3: "4K"}.get(addon.getSettingInt("resolution"))
            if limit:
                result.setProperty("inputstream.adaptive.chooser_resolution_max", limit)
    log(f"handoff hls_suffix={hls} adaptive={use_isa} uhd_hint={movie.get('uhd')}")
    observer = Startup()
    xbmcplugin.setResolvedUrl(handle, True, result)
    try:
        observer.observe()
    except Exception:
        log("player=observation-unavailable")


def main(argv):
    addon = xbmcaddon.Addon()
    strings = addon.getLocalizedString
    path, handle, query = argv[:3]
    handle = int(handle)
    params = parse_qs(query.lstrip("?"), keep_blank_values=True)
    mid = params.get("id", [None])[0]
    action = params.get("kodi_action", [""])[0]
    resolve = action == "check_exists" or (mid and not action)
    try:
        if int(xbmc.getInfoLabel("System.BuildVersion").split(".")[0]) < 22:
            raise Problem(30018)
        if path == library.ROOT and not params:
            for route, label in (("sync/", 30009), ("settings/", 30010)):
                button = xbmcgui.ListItem(label=strings(label), offscreen=True)
                button.setProperty("IsPlayable", "false")
                xbmcplugin.addDirectoryItem(handle, path + route, button, False)
            xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
            return
        if path == library.ROOT + "settings/" and not params:
            addon.openSettings()
            return

        directory = Path(xbmcvfs.translatePath(addon.getAddonInfo("profile")))
        russian = addon.getSettingInt("language") == 1
        login = addon.getSettingString("login").strip()
        password = addon.getSettingString("password")
        listing = path.startswith(library.LIBRARY) and (not mid or action)
        status = path == library.ROOT + "status/" and not params
        with storage(directory, write=not (listing or status)) as store:
            profile = store.get("profile")
            if listing:
                valid = profile and path == library.source(profile)
                movie = store.movie(mid) if valid and mid else None
                if action == "check_exists":
                    xbmcplugin.setResolvedUrl(handle, bool(movie), xbmcgui.ListItem(offscreen=True))
                elif action == "refresh_info" and movie:
                    library.listing(handle, path, [(mid, movie)], russian)
                elif not params and valid:
                    total = store.count()
                    if not total:
                        xbmcplugin.endOfDirectory(handle, succeeded=False)
                        return
                    started = time.monotonic()
                    library.listing(handle, path, store.movies(), russian, total)
                    log(f"listing ms={int(1000 * (time.monotonic() - started))}")
                else:
                    xbmcplugin.endOfDirectory(handle, succeeded=False)
                return

            if status:
                if profile and profile["account"] != account_id(login):
                    raise Problem(30017)
                xbmcgui.Dialog().ok(strings(30007), library.status(store, directory, profile, strings))
                return

            agent = f"Kodi: {addon.getAddonInfo('id')} v{addon.getAddonInfo('version')}"
            client = Client(store, login, password, log, agent)
            if path == library.ROOT + "profile/" and not params:
                choose(client, store, strings)
                return
            if not profile or profile["account"] != client.account:
                raise Problem(30017)
            if path == library.ROOT + "sync/" and not params:
                started = time.monotonic()
                existing = library.existing(profile)
                library.check_grouping(existing)
                warning = prepare(client, store, profile)
                if existing and store.get("russian") != russian:
                    library.update_titles(profile, store, russian)
                store.put("russian", russian)
                total = store.count()
            elif path == library.source(profile) and params == {"id": [mid]}:
                movie = store.movie(mid)
                if not movie or not store.get("verified"):
                    raise Problem(30017)
                verify_profile(client, store, profile)
                detail = client.description(int(mid))
                url = web_url(detail.get("stream_url"))
                if not url:
                    raise Problem(30023)
                # Reuse the playback response without caching the stream or personal state.
                enriched = store.enrich(mid, movie, metadata(detail))
            elif path.startswith(library.LIBRARY):
                raise Problem(30017)
            else:
                raise Problem(30016)

        # Commit before Kodi calls back into the plugin from the scan queue.
        if mid:
            play(handle, mid, enriched, url, russian, addon)
        else:
            library.scan(profile)
            elapsed = int(1000 * (time.monotonic() - started))
            log(f"sync queued={total} existing={existing} api_requests={client.requests} ms={elapsed}")
            if warning:
                xbmcgui.Dialog().ok(NAME, strings(warning) + " " + strings(30025))
            xbmcgui.Dialog().notification(NAME, strings(30024).format(total))
    except Exception as exc:
        code = exc.args[0] if isinstance(exc, Problem) else 30026
        log(f"failed code={code}")
        if handle >= 0:
            if resolve:
                xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem(offscreen=True))
            else:
                xbmcplugin.endOfDirectory(handle, succeeded=False)
        if not action:
            values = exc.args[1:] if isinstance(exc, Problem) else ()
            xbmcgui.Dialog().ok(NAME, strings(code).format(*values))


if __name__ == "__main__":
    main(sys.argv)
