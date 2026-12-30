"""Build a reproducible installation ZIP from a small explicit file list."""

import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent


def build(destination):
    manifest = ET.parse(ROOT / "addon.xml").getroot()
    addon = manifest.attrib["id"]
    filename = f"{addon}-{manifest.attrib['version']}.zip"
    # Local research scripts may live beside the runtime modules.
    files = [
        "addon.xml", "main.py", "LICENSE", "resources/settings.xml",
        "movies/__init__.py", "movies/api.py", "movies/catalog.py",
        "movies/library.py", "movies/storage.py", "movies/nodes.py", "movies/viewer.py",
    ]
    files.extend(p.relative_to(ROOT).as_posix()
                 for p in ROOT.glob("resources/language/resource.language.*/strings.po"))
    destination.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination / filename, "w") as archive:
        for path in sorted(files):
            info = ZipInfo(f"{addon}/{path}")
            info.external_attr = 0o100644 << 16
            info.create_system = 3
            archive.writestr(info, (ROOT / path).read_bytes(), compress_type=ZIP_DEFLATED)
    return destination / filename


if __name__ == "__main__":
    print(build(ROOT / "dist"))
