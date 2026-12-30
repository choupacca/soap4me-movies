"""Install two movie filters in the active, independent Kodi profile."""

import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

import xbmcvfs

from .library import LIBRARY
from .viewer import TAG

STOCK = "special://xbmc/system/library/video/"


def node(watchlist):
    root = ET.Element("node", type="filter", order="16" if watchlist else "15")
    root.append(ET.Comment(" Managed by plugin.video.soap4.me.movies "))
    ET.SubElement(root, "label").text = "Soap4.me Watchlist" if watchlist else TAG
    ET.SubElement(root, "icon").text = "DefaultMovies.png"
    ET.SubElement(root, "content").text = "movies"
    ET.SubElement(root, "match").text = "all"
    rules = [("path", "startswith", LIBRARY), ("tag", "is", TAG)]
    if watchlist:
        rules.append(("playcount", "is", "0"))
    for field, op, value in rules:
        rule = ET.SubElement(root, "rule", field=field, operator=op)
        ET.SubElement(rule, "value").text = value
    ET.SubElement(root, "order", direction="ascending").text = "sorttitle"
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


FILES = {"soap4me-favorites.xml": node(False), "soap4me-watchlist.xml": node(True)}


def copy_stock(url, folder):
    # Read through Kodi VFS so packaged resources also work on Android.
    dirs, files = xbmcvfs.listdir(url)
    if url == STOCK:
        if not {"movies", "tvshows", "musicvideos"}.issubset(dirs) or not {
                "addons.xml", "files.xml", "playlists.xml"}.issubset(files):
            raise OSError("Missing video menu")
    elif not (dirs or files):
        raise OSError("Missing stock categories")
    for name in files:
        if name.endswith(".xml"):
            f = xbmcvfs.File(url + name)
            try:
                data = bytes(f.readBytes())
            finally:
                f.close()
            if ET.fromstring(data).tag != "node":
                raise ValueError("Invalid node")
            (folder / name).write_bytes(data)
    for name in dirs:
        (folder / name).mkdir()
        copy_stock(url + name + "/", folder / name)


def update(enabled):
    profile = Path(xbmcvfs.translatePath("special://profile/"))
    if not profile.is_absolute() or Path(xbmcvfs.translatePath("special://database/")) != profile / "Database":
        raise OSError("Shared or unavailable profile")
    video = profile / "library" / "video"
    if video.parent.is_symlink():
        raise OSError("Redirected library")
    if not video.exists():
        if not enabled:
            return
        # A partial profile tree hides ALL default video categories. Stage it first.
        video.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=video.parent) as temp:
            tree = Path(temp) / "video"
            tree.mkdir()
            copy_stock(STOCK, tree)
            required = ("movies", "tvshows", "musicvideos")
            if video.exists() or not all((tree / d / "index.xml").is_file() for d in required):
                raise OSError("Cannot install stock categories")
            tree.rename(video)
    folder = video / "movies"
    if video.is_symlink() or folder.is_symlink() or not (folder / "index.xml").is_file():
        raise OSError("Custom library layout")
    conflict = False
    for name, content in FILES.items():
        path = folder / name
        if path.is_symlink():
            conflict = True
        elif path.exists():
            if path.read_bytes() != content:
                conflict = True
            elif not enabled:
                path.unlink()
        elif enabled:
            with path.open("xb") as f:
                f.write(content)
    if conflict:
        raise OSError("Custom category preserved")
