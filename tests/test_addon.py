"""Offline plugin invocations with real urllib handlers and real temporary storage."""

import io
import json
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.request import HTTPSHandler
from urllib.response import addinfourl

from movies import api
from movies.storage import storage


class Item:
    def __init__(self, label="", path="", offscreen=False):
        self.label = label
        self.path = path
        self.tag = Mock()
        self.getVideoInfoTag = lambda: self.tag
        self.setProperty = Mock()
        self.setArt = Mock()
        self.setContentLookup = Mock()
        self.setMimeType = Mock()


kodi = SimpleNamespace(Player=object, Actor=str, LOGINFO=1)
modules = dict(xbmc=kodi, xbmcaddon=Mock(), xbmcgui=Mock(ListItem=Item),
               xbmcplugin=Mock(), xbmcvfs=Mock())
with patch.dict(sys.modules, modules):
    import main
    from movies import library

ROOT = library.ROOT
FAMILY = {"family": [{"fid": "7", "name": "Viewer"}], "selected": None}
SELECTED = dict(FAMILY, selected={"fid": 7})
LOGIN = {"ok": 1, "token": "private-token"}
STREAM = "https://media.invalid/video.m3u8?secret=signed"
DETAIL = {"stream_url": STREAM, "actors": [{"name": "Actor"}], "start_from": 123}


def film(n):
    return dict(id=n, title=f"Movie {n}", title_ru=f"Фильм {n}", title_original="Original",
                year="2021", genres=["Fantasy"], countries="UK, US", actors=["A", "B"],
                directors=[{"name": "D"}], description_ru="Plot", franchise="Cycle",
                runtime="2ч 10м", imdb_rating="7,5", imdb_votes="12", soap_rating=9,
                kinopoisk_rating=8, covers={"big": "https://images.invalid/a.jpg"},
                watched=True, liked=True, start_from=987, stream_url=STREAM, **{"4k": n <= 9})


MOVIES = [film(i) for i in range(1, 21)]


class PluginTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        main.xbmcvfs.translatePath.return_value = directory.name
        self.addon = Mock()
        main.xbmcaddon.Addon.return_value = self.addon
        self.addon.getLocalizedString.side_effect = str
        self.addon.getAddonInfo.side_effect = {
            "id": "plugin.video.soap4.me.movies", "version": "0.1.0", "profile": directory.name
        }.get
        self.addon.getSettingInt.return_value = 0
        self.addon.getSettingBool.return_value = False
        self.credentials = dict(login="private-login", password="private-password")
        self.addon.getSettingString.side_effect = self.credentials.get
        self.dialog = Mock()
        self.dialog.select.return_value = 0
        main.xbmcgui.Dialog.return_value = self.dialog
        main.xbmcplugin.reset_mock()
        kodi.getInfoLabel = Mock(return_value="22.0-RC2")
        kodi.log = Mock()
        kodi.getCondVisibility = Mock(return_value=False)
        kodi.Monitor = Mock()
        kodi.executeJSONRPC = self.rpc
        self.requests = []
        self.queue = []
        self.calls = []
        self.records = []
        self.foreign = 0
        self.group = 2
        self.clock = 1800000000
        for stub in (patch.object(HTTPSHandler, "https_open", self.http),
                     patch("socket.getaddrinfo", side_effect=AssertionError("network")),
                     patch("socket.socket.connect", side_effect=AssertionError("network")),
                     patch("time.time", side_effect=lambda: self.clock)):
            stub.start()
            self.addCleanup(stub.stop)

    def http(self, req):
        self.requests.append(req)
        reply = self.queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        code, data, headers = reply if isinstance(reply, tuple) else (200, reply, {})
        if data == LOGIN:
            headers = {"Set-Cookie": "sid=cookie-secret; Path=/; Secure"}
        msg = Message()
        for key, value in headers.items():
            msg[key] = value
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        response = addinfourl(io.BytesIO(body), msg, req.full_url, code)
        response.msg = "synthetic"
        return response

    def rpc(self, raw):
        request = json.loads(raw)
        method, params = request["method"], request["params"]
        self.calls.append((method, params))
        result = "OK"
        if method == "VideoLibrary.GetMovies":
            if "filter" in params:
                result = {"movies": self.records}
            else:
                result = {"limits": {"total": len(self.records) + self.foreign}}
        elif method == "Settings.GetSettingValue":
            result = {"value": self.group}
        elif method == "VideoLibrary.GetMovieDetails":
            result = {"moviedetails": self.records[0]}
        elif method not in ("VideoLibrary.SetSourceContent", "VideoLibrary.SetMovieDetails"):
            raise AssertionError(method)
        return json.dumps({"result": result})

    def run_url(self, url, *replies):
        self.queue.extend(replies)
        path, sep, options = url.partition("?")
        main.main([path, "91" if path.startswith(library.LIBRARY) or path == ROOT else "-1",
                   sep + options])
        self.assertEqual(self.queue, [])
        self.assertNotIn("failed code=30026", str(kodi.log.call_args_list))

    def select(self):
        self.run_url(ROOT + "profile/", LOGIN, FAMILY)
        self.assertFalse(self.dialog.ok.called)

    def sync(self, rows=MOVIES, *extra):
        self.select()
        self.run_url(ROOT + "sync/", FAMILY, rows, *extra)
        method, args = self.calls[-1]
        self.assertEqual(method, "VideoLibrary.SetSourceContent")
        self.path = args["path"]
        self.url = self.path + "?id=1"

    def state(self, key):
        with storage(self.directory) as store:
            return store.get(key)

    def error(self, code):
        self.assertEqual(self.dialog.ok.call_args.args[1], str(code))

    def test_root_settings_and_kodi_version(self):
        self.run_url(ROOT)
        self.assertEqual(main.xbmcplugin.addDirectoryItem.call_count, 2)
        self.run_url(ROOT + "settings/")
        self.addon.openSettings.assert_called_once()
        kodi.getInfoLabel.return_value = "21.2"
        self.run_url(ROOT + "profile/")
        self.error(30018)
        self.assertFalse(self.requests)

    def test_entry_session_catalog_and_scanner(self):
        self.sync()
        self.assertEqual([r.full_url[len(api.BASE):] for r in self.requests],
                         ["/auth/", "/family/", "/family/", "/movies/"])
        self.assertEqual(self.requests[0].data, b"login=private-login&password=private-password")
        self.assertEqual(self.requests[-1].get_header("X-api-token"), "private-token")
        self.assertEqual(self.requests[-1].get_header("Cookie"), "sid=cookie-secret")
        self.assertEqual(self.calls[-1][1], dict(path=self.path, content="movies",
                         scraperid="metadata.local", refresh=True, noupdate=True,
                         scanrecursive=False, usedirectorynames=False))
        self.run_url(self.path)
        calls = main.xbmcplugin.addDirectoryItem.call_args_list
        self.assertEqual(len(calls), 10)
        self.assertEqual(calls[0].args[1], self.url)
        item = calls[0].args[2]
        self.assertEqual(item.label, "Movie 1")
        item.tag.setUniqueID.assert_called_with("1", "soap4me", True)
        item.tag.setOriginalTitle.assert_called_with("Original")
        item.tag.setDuration.assert_called_with(7800)
        item.tag.setCast.assert_called_with(["A", "B"])
        item.tag.setDirectors.assert_called_with(["D"])
        item.tag.setCountries.assert_called_with(["UK", "US"])
        item.tag.setGenres.assert_called_with(["Fantasy"])
        item.tag.setSet.assert_called_with("Cycle")
        item.tag.setYear.assert_called_with(2021)
        item.tag.setPlot.assert_called_with("Plot")
        item.tag.setRating.assert_any_call(7.5, 12, "imdb", True)
        self.assertEqual(item.tag.setRating.call_count, 3)
        self.assertTrue(item.setArt.called)
        self.assertFalse(item.tag.setPlaycount.called)
        self.assertEqual(len(self.requests), 4)

    def test_sample_is_balanced_and_stable_across_expiry(self):
        self.sync()
        ids = list(self.state("sample"))
        self.assertEqual(ids, ["1", "2", "3", "4", "5", "10", "11", "12", "13", "14"])
        self.clock += 3599
        self.run_url(ROOT + "sync/", FAMILY)
        self.clock += 1
        self.run_url(ROOT + "sync/", FAMILY, list(reversed(MOVIES)))
        self.assertEqual(list(self.state("sample")), ids)
        self.assertEqual(self.calls[-1][1]["path"], self.path)
        self.assertEqual(len(self.requests), 7)

    def test_sparse_only_ten_descriptions_with_negative_cache(self):
        rows = [dict(m, actors=[], genres=[]) for m in MOVIES]
        self.sync(rows, *([DETAIL] * 10))
        self.run_url(ROOT + "sync/", FAMILY)
        self.assertEqual(len(self.requests), 15)
        self.assertEqual(self.state("sample")["1"]["actors"], ["Actor"])
        for key in ("catalog", "sample"):
            data = str(self.state(key))
            for private in ("signed", "stream_url", "start_from", "watched", "liked", "private-"):
                self.assertNotIn(private, data)

    def test_scan_refresh_and_check_exists_are_offline(self):
        self.sync()
        self.run_url(self.url + "&kodi_action=check_exists")
        self.assertTrue(main.xbmcplugin.setResolvedUrl.call_args.args[1])
        self.run_url(self.path + "?id=888&kodi_action=check_exists")
        self.assertFalse(main.xbmcplugin.setResolvedUrl.call_args.args[1])
        self.run_url(self.url + "&kodi_action=refresh_info")
        self.assertEqual(main.xbmcplugin.addDirectoryItem.call_count, 1)
        self.assertEqual(len(self.requests), 4)

    def test_language_updates_only_matching_record(self):
        self.sync()
        self.addon.getSettingInt.return_value = 1
        self.records = [dict(movieid=42, title="Movie 1", file=self.url, uniqueid={"soap4me": "1"})]
        self.run_url(ROOT + "sync/", FAMILY)
        self.assertIn(("VideoLibrary.SetMovieDetails", dict(movieid=42, title="Фильм 1")), self.calls)
        self.records[0]["title"] = "Custom"
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY)
        self.assertNotIn("VideoLibrary.SetMovieDetails", dict(self.calls))

    def test_foreign_library_and_automatic_versions(self):
        self.select()
        self.foreign = 1
        self.run_url(ROOT + "sync/")
        self.error(30021)
        self.assertEqual(len(self.requests), 2)
        self.group = 0
        self.run_url(ROOT + "sync/", FAMILY, MOVIES)
        self.assertEqual(self.calls[-1][0], "VideoLibrary.SetSourceContent")

    def test_foreign_scope_never_switched_or_updated(self):
        self.sync()
        self.records = [dict(file=self.url)]
        self.dialog.select.return_value = 1
        self.run_url(ROOT + "profile/", FAMILY)
        self.error(30019)
        self.assertEqual(self.state("profile")["fid"], 0)
        self.records = [dict(file=library.LIBRARY + "another/?id=1")]
        self.run_url(ROOT + "sync/")
        self.error(30019)
        self.assertEqual(len(self.requests), 5)

    def test_switch_and_unset_require_confirmation_and_new_scope(self):
        self.sync()
        self.dialog.select.return_value = 1
        self.run_url(ROOT + "profile/", FAMILY, {"ok": "1"}, SELECTED)
        self.assertEqual(self.requests[-2].data, b"fid=7")
        self.assertEqual(self.state("profile")["fid"], 7)
        self.assertFalse(self.state("sample"))
        self.run_url(self.url)
        self.error(30017)
        self.dialog.select.return_value = 0
        self.run_url(ROOT + "profile/", SELECTED, {"ok": 1}, FAMILY)
        self.assertEqual(self.requests[-2].data, b"")
        self.assertTrue(self.requests[-2].full_url.endswith("/family/unset"))
        self.assertNotEqual(library.source(self.state("profile")), self.path)

    def test_uncertain_switch_blocks_play_and_stale_sync(self):
        self.sync()
        self.dialog.select.return_value = 1
        self.run_url(ROOT + "profile/", FAMILY, {"ok": 1}, TimeoutError())
        self.run_url(self.url)
        self.error(30017)
        self.run_url(ROOT + "sync/", TimeoutError())
        self.error(30014)
        self.assertFalse(self.state("verified"))

    def test_changed_profile_or_account_blocks_stream(self):
        self.sync()
        self.run_url(self.url, SELECTED)
        self.error(30017)
        self.assertFalse(main.xbmcplugin.setResolvedUrl.call_args.args[1])
        self.credentials["login"] = "someone-else"
        self.run_url(ROOT + "sync/")
        self.error(30017)
        self.assertEqual(len(self.requests), 5)

    def test_broken_family_response_is_not_no_profile(self):
        self.run_url(ROOT + "profile/", LOGIN, {"family": []})
        self.error(30016)
        self.assertIsNone(self.state("profile"))
        self.run_url(ROOT + "profile/", {"family": [], "selected": {"fid": 7}})
        self.error(30016)

    def test_temporary_failure_reuses_last_snapshot(self):
        self.sync()
        self.clock += 3601
        for replies in [(TimeoutError(),), (FAMILY, (503, {}, {})), (FAMILY, b"{")]:
            self.run_url(ROOT + "sync/", *replies)
            self.assertEqual(self.calls[-1][0], "VideoLibrary.SetSourceContent")
            self.assertEqual(self.state("sample")["1"]["title"], "Movie 1")
            self.assertTrue(self.dialog.ok.called)

    def test_retry_after_stops_enrichment_and_survives_invocation(self):
        self.sync([dict(m, actors=[]) for m in MOVIES], (429, {}, {"Retry-After": "123"}))
        self.clock += 122
        self.run_url(self.url)
        self.error(30015)
        self.assertEqual(len(self.requests), 5)
        self.clock += 1
        self.run_url(self.url, FAMILY, DETAIL)
        self.assertTrue(main.xbmcplugin.setResolvedUrl.call_args.args[1])

    def test_401_invalidates_without_retry_403_keeps_session(self):
        self.sync()
        self.run_url(self.url, FAMILY, (403, {}, {}))
        self.error(30013)
        self.assertTrue(self.state("session"))
        self.run_url(self.url, (401, {}, {}))
        self.error(30012)
        self.assertFalse(self.state("session"))
        self.assertEqual(len(self.requests), 7)

    def test_login_throttle_and_no_redirects(self):
        self.run_url(ROOT + "profile/", (302, {}, {"Location": "https://other.invalid"}))
        self.error(30016)
        self.run_url(ROOT + "profile/", {"ok": 0})
        self.error(30027)
        self.run_url(ROOT + "profile/")
        self.error(30028)
        self.assertEqual(len(self.requests), 2)

    def test_play_fresh_stream_optional_isa_and_safe_logs(self):
        self.sync()
        self.run_url(self.url, FAMILY, DETAIL)
        item = main.xbmcplugin.setResolvedUrl.call_args.args[2]
        self.assertEqual(item.path, STREAM)
        self.assertFalse(item.setMimeType.called)
        self.addon.getSettingBool.return_value = True
        kodi.getCondVisibility.return_value = True
        self.run_url(self.url, FAMILY, {"stream_url": STREAM + "-new"})
        item = main.xbmcplugin.setResolvedUrl.call_args.args[2]
        item.setProperty.assert_any_call("inputstream", "inputstream.adaptive")
        item.setContentLookup.assert_called_with(False)
        self.assertEqual(item.path, STREAM + "-new")
        self.run_url(self.url, TimeoutError(STREAM))
        logs = str(kodi.log.call_args_list)
        for secret in ("private-", "cookie-secret", "signed", "media.invalid", "https://"):
            self.assertNotIn(secret, logs)
        self.assertIn("api=description status=200 ms=", logs)
        self.assertEqual([r.data for r in self.requests if r.get_method() == "POST"],
                         [b"login=private-login&password=private-password"])

    def test_invalid_movie_and_url_rejected(self):
        self.sync()
        self.run_url(self.path + "?id=77")
        self.error(30017)
        self.run_url(self.url, FAMILY, {"stream_url": STREAM + "|Cookie=private"})
        self.error(30023)
        self.run_url(self.url, FAMILY, dict(DETAIL, id=22))
        self.error(30016)
        self.assertFalse(main.xbmcplugin.setResolvedUrl.call_args.args[1])

    def test_expired_session_is_replaced_once(self):
        self.run_url(ROOT + "profile/", dict(LOGIN, till=self.clock + 10), FAMILY)
        self.clock += 10
        self.run_url(ROOT + "sync/", LOGIN, FAMILY, MOVIES)
        self.assertEqual(self.requests[2].full_url, api.BASE + "/auth/")
        self.assertFalse(self.requests[2].has_header("X-api-token"))
        self.assertEqual(len(self.requests), 5)

    def test_missing_rpc_never_attempts_global_scan(self):
        self.select()
        kodi.executeJSONRPC = Mock(return_value='{"error":{"code":-32601}}')
        self.run_url(ROOT + "sync/")
        self.error(30018)
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(kodi.executeJSONRPC.call_count, 1)

    def test_unauthorized_optional_description_preserves_session_and_stops(self):
        self.sync([dict(m, actors=[]) for m in MOVIES], (403, {}, {}))
        self.assertEqual(len(self.state("sample")), 10)
        self.assertEqual(self.state("session")["token"], LOGIN["token"])
        self.assertEqual(len(self.requests), 5)

    def test_changed_movie_id_is_not_overwritten(self):
        self.sync()
        self.records = [dict(movieid=42, title="Movie 1", file=self.url, uniqueid={"soap4me": "2"})]
        self.addon.getSettingInt.return_value = 1
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY)
        self.error(30019)
        self.assertNotIn("VideoLibrary.SetMovieDetails", dict(self.calls))
        self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))

    def test_payload_cannot_select_unlisted_movie_or_send_form(self):
        self.sync()
        for suffix in ("&id=2", "&kodi_action=play", "&fid=1"):
            self.run_url(self.url + suffix)
        self.assertEqual(len(self.requests), 4)

    def test_diagnostics_callbacks(self):
        monitor = main.Startup()
        monitor.onPlayBackStarted()
        monitor.onAVStarted()
        self.assertTrue(monitor.done)
        logs = str(kodi.log.call_args_list)
        self.assertIn("player=started", logs)
        self.assertIn("player=av", logs)
        self.assertFalse(self.requests)

    def test_boolean_success_login_and_switch_then_sync(self):
        self.dialog.select.return_value = 1
        self.run_url(ROOT + "profile/", dict(LOGIN, ok=True), FAMILY, {"ok": True}, SELECTED)
        self.assertEqual(self.state("profile")["fid"], 7)
        self.run_url(ROOT + "sync/", SELECTED, MOVIES)
        self.assertFalse(self.dialog.ok.called)
        self.assertEqual(self.calls[-1][0], "VideoLibrary.SetSourceContent")
        self.assertEqual(len(self.requests), 6)

    def test_kodi_client_identity_and_form_encoding(self):
        from urllib.parse import parse_qs

        self.credentials.update(login="alex+тест@example.invalid", password=" Пароль&=+% ")
        self.run_url(ROOT + "profile/", dict(LOGIN, ok="1"), FAMILY)
        req = self.requests[0]
        self.assertEqual(req.get_header("User-agent"), "Kodi: plugin.video.soap4.me.movies v0.1.0")
        self.assertEqual(req.get_header("Content-type"), "application/x-www-form-urlencoded")
        self.assertEqual(parse_qs(req.data.decode()), {k: [v] for k, v in self.credentials.items()})
        self.assertNotIn("Пароль", str(kodi.log.call_args_list))

    def test_sign_in_failure_reports_only_safe_reason(self):
        self.addon.getLocalizedString.side_effect = lambda n: str(n) + " {}"
        for reply, code, reason in [
                ((401, {}, {}), 30027, "HTTP 401"),
                ((403, {}, {}), 30027, "HTTP 403"),
                ({"ok": False}, 30027, "ok=0"),
                ({"ok": "0", "token": "private-token"}, 30027, "ok=0"),
                ({"ok": "private-value", "error": "private-detail"}, 30029, "ok"),
                ({"ok": True, "token": " "}, 30029, "token"),
                (b"private-not-json", 30029, "JSON"),
                (dict(LOGIN, till=self.clock - 1), 30030, "till")]:
            with self.subTest(reason=reason):
                self.run_url(ROOT + "profile/", reply)
                self.assertEqual(self.dialog.ok.call_args.args[1], f"{code} {reason}")
                self.assertIsNone(self.state("session"))
                self.assertIsNone(self.state("profile"))
                self.assertNotIn("private-", str(self.dialog.mock_calls) + str(kodi.log.mock_calls))
                self.clock += 60
        self.dialog.select.assert_not_called()
        self.assertEqual(len(self.requests), 8)

    def test_login_pause_counts_down_without_extending_or_repeating(self):
        self.addon.getLocalizedString.side_effect = lambda n: str(n) + " {}"
        self.run_url(ROOT + "profile/", {"ok": 0})
        self.clock += 12.5
        self.run_url(ROOT + "profile/")
        self.assertEqual(self.dialog.ok.call_args.args[1], "30028 48")
        self.assertEqual(len(self.requests), 1)
        self.clock += 47.5
        self.run_url(ROOT + "profile/", LOGIN, FAMILY)
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(self.state("profile")["fid"], 0)

    def test_login_pause_is_per_account_but_rate_limit_covers_all(self):
        self.run_url(ROOT + "profile/", (403, {}, {}))
        self.credentials["login"] = "other"
        self.run_url(ROOT + "profile/", (429, {}, {"Retry-After": "120"}))
        self.error(30015)
        self.clock += 61
        self.credentials["login"] = "private-login"
        self.run_url(ROOT + "profile/")
        self.error(30015)
        self.assertEqual(len(self.requests), 2)
        self.clock += 59
        self.run_url(ROOT + "profile/", LOGIN, FAMILY)
        self.assertEqual(self.state("profile")["fid"], 0)

    def test_switch_false_does_not_confirm_or_start_sync(self):
        self.dialog.select.return_value = 1
        self.run_url(ROOT + "profile/", LOGIN, FAMILY, {"ok": False})
        self.error(30017)
        self.assertIsNone(self.state("profile"))
        self.run_url(ROOT + "sync/")
        self.error(30017)
        self.assertEqual(len(self.requests), 3)
