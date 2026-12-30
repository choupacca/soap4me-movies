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

from movies import library, nodes, viewer
from movies.api import Client, account_id
from movies.catalog import detail_metadata, metadata, prepare, verify_profile, web_url
from movies.storage import Problem, storage

NAME = "Soap4.me Movies"


def log(event):
    xbmc.log(f"[{NAME}] {event}", xbmc.LOGINFO)


def choose(client, store, strings):
    profiles, current = client.family()
    previous = store.get("profile")
    if previous and previous["account"] == client.account and previous["fid"] != current:
        store.check_downloads(False)
        store.put("verified", False)
    choices = {0: strings(30008), **profiles}
    ids = list(choices)
    index = xbmcgui.Dialog().select(strings(30003), list(choices.values()),
                                  preselect=ids.index(current))
    if index < 0:
        return
    fid = ids[index]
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


def download_details(client, store, profile, strings, monitor):
    """Complete only the new IDs. A cancelled sync leaves the previous scan intact."""
    pending = store.pending()
    if not pending:
        return 0
    store.checkpoint()
    total = len(pending)
    skipped = 0
    checked = time.monotonic()
    progress = xbmcgui.DialogProgress()
    progress.create(NAME, strings(30064).format(total))
    try:
        for index, mid in enumerate(pending, 1):
            if progress.iscanceled() or monitor.waitForAbort(1) or progress.iscanceled():
                raise Problem(30066)
            if time.time() >= client.until:
                raise Problem(30069)
            if time.monotonic() - checked >= 600:
                verify_profile(client, store, profile)
                checked = time.monotonic()
            try:
                detail = client.description(int(mid))
            except Problem as exc:
                if exc.args[0] != 30067:
                    raise
                # A film can disappear between the catalog and its detail request.
                skipped += 1
            else:
                store.finish(mid, detail_metadata(mid, detail))
                store.checkpoint()
            progress.update(100 * index // total, strings(30065).format(index, total))
        if monitor.abortRequested() or progress.iscanceled():
            raise Problem(30066)
        if skipped < total:
            if time.time() >= client.until:
                raise Problem(30069)
            verify_profile(client, store, profile)
            if progress.iscanceled():
                raise Problem(30066)
        return skipped
    finally:
        progress.close()


def update_nodes(enabled, strings):
    try:
        nodes.update(enabled)
        return True
    except Exception:
        # A custom or read-only profile must not prevent a movie scan.
        log("categories=unchanged-or-incomplete")
        xbmcgui.Dialog().ok(NAME, strings(30073))
        return False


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

        if path == library.ROOT + "remove-nodes/" and not params:
            addon.setSettingBool("categories", False)
            if update_nodes(False, strings):
                xbmcgui.Dialog().notification(NAME, strings(30074))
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
                    library.listing(handle, path, library.scan_rows(store, path), russian, total)
                    log(f"listing ms={int(1000 * (time.monotonic() - started))}")
                else:
                    xbmcplugin.endOfDirectory(handle, succeeded=False)
                return

            if status:
                if profile and profile["account"] != account_id(login):
                    raise Problem(30017)
                xbmcgui.Dialog().textviewer(strings(30007), library.status(store, directory, profile, strings))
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
                marks = {}
                warning = prepare(client, store, profile, marks)
                if warning and store.batch_size():
                    raise Problem(warning)
                monitor = xbmc.Monitor()
                skipped = download_details(client, store, profile, strings, monitor)
                if time.monotonic() - started >= 60:
                    # Recheck the local library after a long import.
                    existing = library.existing(profile)
                    library.check_grouping(existing)
                if monitor.abortRequested():
                    raise Problem(30066)
                if account_id(addon.getSettingString("login").strip()) != profile["account"]:
                    raise Problem(30017)
                new, updated = store.publish()
                summary = dict(new=new, updated=updated, added=0, removed=0, watched=0,
                               requests=client.requests, skipped=skipped)
                if not store.count():
                    raise Problem(30067)
                if existing and store.get("russian") != russian:
                    library.update_titles(profile, store, russian)
                store.put("russian", russian)
                total = store.count()
                generation = uuid.uuid4().hex
                store.put("sync_id", generation)
                import_watched = addon.getSettingBool("watched")
                marks = {mid: (liked, watched if import_watched else None)
                         for mid, (liked, watched) in marks.items()
                         if liked is not None or (import_watched and watched is not None)}
                if marks and existing:
                    marks = viewer.apply(store, profile, marks, monitor, strings, summary)
                # Kodi creates IDs asynchronously. Wait only for new positive marks.
                pending = {mid: pair for mid, pair in marks.items()
                           if any(pair) and store.movie(mid)}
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
            if monitor.abortRequested():
                return
            if addon.getSettingBool("categories"):
                update_nodes(True, strings)
            observer = viewer.ScanMonitor() if pending else None
            if monitor.abortRequested():
                return
            library.scan(profile)
            elapsed = int(1000 * (time.monotonic() - started))
            log(f"sync queued={total} existing={existing} api_requests={client.requests} ms={elapsed}")
            xbmcgui.Dialog().notification(NAME, strings(30024).format(total))
            if warning:
                xbmcgui.Dialog().ok(NAME, strings(warning) + " " + strings(30025))
                return
            if observer and not observer.wait():
                if not observer.abortRequested():
                    if skipped:
                        xbmcgui.Dialog().ok(NAME, strings(30068).format(skipped))
                    xbmcgui.Dialog().notification(NAME, strings(30076))
                return
            # A newer sync or a profile change can supersede this run during the scan.
            with storage(directory, write=True) as store:
                if (store.get("sync_id") != generation or store.get("profile") != profile
                        or not store.get("verified") or monitor.abortRequested()
                        or account_id(addon.getSettingString("login").strip()) != profile["account"]):
                    return
                if observer:
                    pending = viewer.apply(store, profile, pending, observer, strings, summary)
                if monitor.abortRequested():
                    return
                if not pending:
                    summary["at"] = time.time()
                    store.put("last_sync", summary)
            if pending:
                xbmcgui.Dialog().notification(NAME, strings(30076))
                return
            xbmcgui.Dialog().ok(strings(30077), library.sync_summary(summary, strings))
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
