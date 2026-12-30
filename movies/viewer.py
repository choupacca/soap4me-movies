"""One-way import into verified Kodi movie records. No Soap4.me writes."""

import xbmc
import xbmcgui

from . import library
from .storage import Problem

TAG = "Soap4.me Favorites"
FIELDS = ["file", "uniqueid", "tag", "playcount", "resume"]


class ScanMonitor(xbmc.Monitor):
    """Live only during manual sync, without holding the SQLite writer lock."""
    finished = False
    started = False

    def onScanStarted(self, library):
        if library == "video":
            self.started = True

    def onScanFinished(self, library):
        if library == "video":
            self.finished = True

    def wait(self):
        # Allow a queued scan to start, including a large first import.
        for second in range(1800):
            if self.finished:
                return not self.abortRequested()
            if second >= 10 and not self.started:
                return False
            if self.waitForAbort(1):
                return False
        return self.finished


def matches(record, mid, path):
    return (record.get("file") == path + "?id=" + mid
            and record.get("uniqueid", {}).get("soap4me") == mid)


def changes(record, liked, watched, prior):
    updates = {}
    tags = record.get("tag")
    if liked is not None and isinstance(tags, list):
        if liked and TAG not in tags:
            updates["tag"] = tags + [TAG]
        elif not liked and TAG in tags and prior.get("owned"):
            updates["tag"] = [t for t in tags if t != TAG]
    # Import a new server mark once. Preserve local unwatches and partial viewings.
    if (watched and not prior.get("watched") and record.get("playcount") == 0
            and record.get("resume", {}).get("position") == 0):
        updates["playcount"] = 1
    return updates


def recover(store, history, records, path):
    writes = store.viewer_writes()
    if not writes:
        return
    resolved = []
    for record in records:
        mid = record.get("uniqueid", {}).get("soap4me")
        if not isinstance(mid, str) or mid not in writes or not matches(record, mid, path):
            continue
        movieid, tag, watched = writes[mid]
        if record.get("movieid") == movieid:
            prior = history.get(mid, {})
            if prior.get("movieid") != movieid:
                prior = {"movieid": movieid}
            if tag:
                # The tag was absent before an add, or already ours before a removal.
                if not isinstance(record.get("tag"), list):
                    raise Problem(30018)
                prior["owned"] = TAG in record["tag"]
            if watched:
                # A zero count could be a manual unwatch after the interrupted write.
                prior["watched"] = True
            history[mid] = prior
        resolved.append(mid)
    store.save_viewer_marks(history, resolved)


def apply(store, profile, marks, monitor, strings, summary):
    """Return records not yet present in Kodi for a second pass after the scan."""
    path = library.source(profile)
    result = library.rpc("VideoLibrary.GetMovies", properties=FIELDS,
                         filter=dict(field="path", operator="startswith", value=path))
    history = store.get("viewer_marks", {})
    pending = marks.copy()
    records = result.get("movies", [])
    recover(store, history, records, path)
    completed = []
    progress = None
    try:
        for index, record in enumerate(records):
            if monitor.abortRequested():
                raise Problem(30066)
            mid = record.get("uniqueid", {}).get("soap4me")
            if not isinstance(mid, str) or mid not in pending or not matches(record, mid, path):
                continue
            liked, watched = pending[mid]
            movieid = record["movieid"]
            prior = history.get(mid, {})
            if prior.get("movieid") != movieid:
                prior = {"movieid": movieid}
            if changes(record, liked, watched, prior):
                if not progress and len(records) >= 100:
                    progress = xbmcgui.DialogProgressBG()
                    progress.create("Soap4.me Movies", strings(30075))
                if progress:
                    progress.update(100 * index // len(records))
                # Re-read tags and progress immediately before writing. A scan, playback
                # or a user edit may have changed the record since the bulk read.
                record = library.rpc("VideoLibrary.GetMovieDetails", movieid=movieid,
                                     properties=FIELDS)["moviedetails"]
                if record.get("movieid") != movieid or not matches(record, mid, path):
                    continue
                updates = changes(record, liked, watched, prior)
                if updates:
                    store.start_viewer_write(mid, movieid, updates)
                    try:
                        library.rpc("VideoLibrary.SetMovieDetails", movieid=movieid, **updates)
                    except library.RpcRejected:
                        completed.append(mid)
                        raise
                    completed.append(mid)
                    if "tag" in updates:
                        prior["owned"] = liked
                        summary["added" if liked else "removed"] += 1
                    if "playcount" in updates:
                        summary["watched"] += 1
            if liked is not None:
                prior["liked"] = liked
            # Unknown progress is not evidence that a positive mark was handled.
            known = (record.get("playcount", 0) > 0 or
                     (record.get("playcount") == 0 and "position" in record.get("resume", {})))
            if watched is False or (watched is True and known):
                prior["watched"] = watched
            history[mid] = prior
            if (liked and not isinstance(record.get("tag"), list)) or (watched and not prior.get("watched")):
                continue
            del pending[mid]
    finally:
        # Keep acknowledgements for successful writes if a later record fails.
        if progress:
            progress.close()
        store.save_viewer_marks(history, completed)
    return pending
