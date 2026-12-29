import re
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import build


class PackagingTests(unittest.TestCase):
    def test_settings_and_localization(self):
        settings = ET.parse(build.ROOT / "resources/settings.xml")
        labels = {item.attrib["label"] for item in settings.iter() if "label" in item.attrib}
        labels.update(str(i) for i in range(30000, 30050))
        labels.update(str(i) for i in range(30064, 30077))
        for language in ("en_gb", "ru_ru"):
            po = build.ROOT / "resources/language" / ("resource.language." + language) / "strings.po"
            data = po.read_text(encoding="utf-8")
            self.assertEqual(set(re.findall(r'msgctxt "#(\d+)"', data)), labels)
            self.assertNotIn("\\u", data)
        self.assertEqual(settings.find(".//setting[@id='language']/default").text, "0")

    def test_reproducible_zip_with_one_addon_and_no_state(self):
        with tempfile.TemporaryDirectory() as temp:
            path = build.build(Path(temp))
            original = path.read_bytes()
            self.assertEqual(original, build.build(Path(temp)).read_bytes())
            with ZipFile(path) as archive:
                self.assertIsNone(archive.testzip())
                prefix = "plugin.video.soap4.me.movies/"
                self.assertTrue(all(name.startswith(prefix) for name in archive.namelist()))
                manifest = ET.fromstring(archive.read(prefix + "addon.xml"))
                self.assertEqual(manifest.attrib["version"], "0.2.0~beta.1")
                self.assertEqual(manifest.attrib["id"] + "/", prefix)
                extension = manifest.find("extension[@point='xbmc.python.pluginsource']")
                self.assertEqual(extension.find("medialibraryscanpath[@content='movies']").text, "library/")
                self.assertIn(prefix + extension.attrib["library"], archive.namelist())
                self.assertIn(prefix + "LICENSE", archive.namelist())
                for name in archive.namelist():
                    self.assertNotRegex(name, r"tests/|\.pyc$|\.db$|\.git/")

    def test_local_research_modules_stay_out_of_installation_zip(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            baseline = build.build(root).read_bytes()
            for name in ("addon.xml", "LICENSE", "main.py"):
                shutil.copyfile(build.ROOT / name, root / name)
            for name in ("movies", "resources"):
                shutil.copytree(build.ROOT / name, root / name)
            (root / "movies" / "probe.py").write_text("# local experiment")
            (root / "movies" / "response.json").write_text("{}")
            with patch.object(build, "ROOT", root):
                self.assertEqual(build.build(root).read_bytes(), baseline)

    def test_settings_offer_local_status_and_playback_modes(self):
        settings = ET.parse(build.ROOT / "resources/settings.xml")
        self.assertEqual(settings.find(".//setting[@id='status']/data").text,
                         "RunPlugin(plugin://plugin.video.soap4.me.movies/status/)")
        self.assertEqual(settings.find(".//setting[@id='playback']/default").text, "0")
        self.assertEqual(settings.find(".//setting[@id='resolution']/default").text, "0")
        dependency = settings.find(".//setting[@id='resolution']//dependency")
        self.assertEqual((dependency.get("setting"), dependency.text), ("playback", "0"))
