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
from movies.api import Client
from movies.catalog import prepare, web_url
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
        store.put("profile", dict(account=client.account, fid=fid, scope=uuid.uuid4().hex))
        store.put("catalog", {})
        store.put("sample", {})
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


def play(handle, mid, movie, url, russian, adaptive):
    result = library.item(mid, movie, russian, url)
    hls = url.split("?", 1)[0].split("#", 1)[0].lower().endswith(".m3u8")
    use_isa = adaptive and hls and xbmc.getCondVisibility("System.AddonIsEnabled(inputstream.adaptive)")
    if use_isa:
        result.setMimeType("application/vnd.apple.mpegurl")
        result.setContentLookup(False)
        result.setProperty("inputstream", "inputstream.adaptive")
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
        scan = path.startswith(library.LIBRARY) and (not mid or action)
        with storage(directory, write=not scan) as store:
            profile = store.get("profile")
            if scan:
                rows = store.get("sample", {})
                valid = profile and path == library.source(profile) and mid in rows
                if action == "check_exists":
                    xbmcplugin.setResolvedUrl(handle, bool(valid), xbmcgui.ListItem(offscreen=True))
                elif action == "refresh_info" and valid:
                    library.listing(handle, path, {mid: rows[mid]}, russian)
                elif not params and profile and path == library.source(profile) and rows:
                    library.listing(handle, path, rows, russian)
                else:
                    xbmcplugin.endOfDirectory(handle, succeeded=False)
                return

            agent = f"Kodi: {addon.getAddonInfo('id')} v{addon.getAddonInfo('version')}"
            client = Client(store, login, password, log, agent)
            if path == library.ROOT + "profile/" and not params:
                choose(client, store, strings)
                return
            if not profile or profile["account"] != client.account:
                raise Problem(30017)
            if path == library.ROOT + "sync/" and not params:
                records = library.existing(profile)
                library.check_grouping(records)
                rows, warning = prepare(client, store, profile)
            elif path == library.source(profile) and params == {"id": [mid]}:
                rows = store.get("sample", {})
                if mid not in rows or not store.get("verified"):
                    raise Problem(30017)
                if client.family()[1] != profile["fid"]:
                    store.put("verified", False)
                    raise Problem(30017)
                url = web_url(client.description(int(mid)).get("stream_url"))
                if not url:
                    raise Problem(30023)
            elif path.startswith(library.LIBRARY):
                raise Problem(30017)
            else:
                raise Problem(30016)

        # Commit before Kodi calls back into the plugin from the scan queue.
        if mid:
            play(handle, mid, rows[mid], url, russian, addon.getSettingBool("adaptive"))
        else:
            library.scan(profile, rows, russian, records)
            if warning:
                xbmcgui.Dialog().ok(NAME, strings(warning) + " " + strings(30025))
            xbmcgui.Dialog().notification(NAME, strings(30024).format(len(rows)))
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
