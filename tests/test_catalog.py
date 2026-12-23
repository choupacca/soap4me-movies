import unittest
from email.utils import formatdate
from unittest.mock import patch

from movies import api, catalog


class DataTests(unittest.TestCase):
    def test_unknown_uhd_separate_from_explicit_flags(self):
        self.assertIsNone(catalog.uhd({}))
        self.assertIsNone(catalog.uhd({"qualities": ["unknown"]}))
        self.assertTrue(catalog.uhd({"qualities": ["HD", "UHD"]}))
        self.assertFalse(catalog.uhd({"qualities": ["SD", "HD", "FHD"]}))
        self.assertTrue(catalog.uhd({"4k": "1"}))
        self.assertFalse(catalog.uhd({"4k": "0"}))

    def test_sparse_catalog_skips_duplicates_and_unusable_rows(self):
        rows = [None, {}, {"id": 0}, {"id": 9}, {"id": "09", "title": "A"},
                {"id": 9, "title": "B"}, {"id": 10, "title_ru": "В"}]
        data = catalog.normalize(rows)
        self.assertEqual(catalog.sample(data), ["9", "10"])
        self.assertEqual(data["9"]["title"], "A")

    def test_title_preference_and_original_are_independent(self):
        movie = {"title_original": "Original", "title_ru": "Фильм"}
        self.assertEqual(catalog.title(movie, False), "Original")
        movie["title"] = "English"
        self.assertEqual(catalog.title(movie, False), "English")
        self.assertEqual(catalog.title(movie, True), "Фильм")
        self.assertEqual(catalog.title({"title": "Only"}, True), "Only")

    def test_no_fictional_metadata_or_unsafe_posters(self):
        self.assertEqual(catalog.metadata(dict(year=1, countries=[{}], imdb_rating="nan",
                         soap_rating=11, covers={"big": "https://cdn.invalid/file?signature=x"},
                         runtime="?", count=999)), {})
        self.assertEqual(catalog.duration("01:00:12"), 3612)
        self.assertEqual(catalog.duration(1234), 1234)
        self.assertEqual(catalog.duration("90м"), 5400)

    def test_no_protocol_options_or_credentials(self):
        for url in ("file:///x", "https://u:p@host/x", "http://[", "plugin://other/",
                    "https://x/a|User-Agent=private", "https://ex ample.org"):
            self.assertFalse(catalog.web_url(url))

    @patch("time.time", return_value=1800000000)
    def test_retry_after_accepts_http_date_and_invalid_header(self, clock):
        self.assertEqual(api.retry_time(formatdate(clock() + 120, usegmt=True)), clock() + 120)
        self.assertEqual(api.retry_time("broken"), clock() + 60)
