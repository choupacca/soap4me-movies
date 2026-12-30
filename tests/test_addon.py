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

from movies import api, catalog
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


class ScanStub:
    def waitForAbort(self, seconds):
        return True

    def abortRequested(self):
        return False


kodi = SimpleNamespace(Player=object, Monitor=ScanStub, Actor=str, LOGINFO=1)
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
            "id": "plugin.video.soap4.me.movies", "version": "0.2.0~beta.2", "profile": directory.name
        }.get
        self.addon.getSettingBool.return_value = False
        self.addon.getSettingInt.return_value = 0
        self.credentials = dict(login="private-login", password="private-password")
        self.addon.getSettingString.side_effect = self.credentials.get
        self.dialog = Mock()
        self.dialog.select.return_value = 0
        main.xbmcgui.Dialog.return_value = self.dialog
        main.xbmcplugin.reset_mock()
        main.xbmcplugin.addDirectoryItems.side_effect = self.receive_batch
        kodi.getInfoLabel = Mock(return_value="22.0-RC2")
        kodi.log = Mock()
        kodi.getCondVisibility = Mock(return_value=False)
        kodi.Monitor = Mock()
        kodi.Monitor.return_value.abortRequested.return_value = False
        kodi.executeJSONRPC = self.rpc
        self.requests = []
        self.queue = []
        self.calls = []
        self.records = []
        self.sets = []
        self.foreign = 0
        self.group = 2
        self.clock = 1800000000
        for stub in (patch.object(HTTPSHandler, "https_open", self.http),
                     patch("socket.getaddrinfo", side_effect=AssertionError("network")),
                     patch("socket.socket.connect", side_effect=AssertionError("network")),
                     patch("time.time", side_effect=lambda: self.clock)):
            stub.start()
            self.addCleanup(stub.stop)

    @staticmethod
    def receive_batch(handle, items, total):
        for url, card, folder in items:
            main.xbmcplugin.addDirectoryItem(handle, url, card, folder)
        return True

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
                prefix = params["filter"]["value"]
                rows = [r for r in self.records if r["file"].startswith(prefix)]
                result = {"movies": rows, "limits": {"total": len(rows)}}
            else:
                result = {"limits": {"total": len(self.records) + self.foreign}}
        elif method == "VideoLibrary.GetMovieSets":
            result = {"sets": self.sets}
        elif method == "Settings.GetSettingValue":
            result = {"value": self.group}
        elif method == "VideoLibrary.GetMovieDetails":
            result = {"moviedetails": next(r for r in self.records if r["movieid"] == params["movieid"])}
        elif method == "VideoLibrary.SetMovieDetails":
            next(r for r in self.records if r["movieid"] == params["movieid"]).update(params)
        elif method != "VideoLibrary.SetSourceContent":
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
        self.run_url(ROOT + "sync/", FAMILY, rows, FAMILY, *extra)
        method, args = self.calls[-1]
        self.assertEqual(method, "VideoLibrary.SetSourceContent")
        self.path = args["path"]
        self.url = self.path + "?id=1"

    def state(self, key):
        with storage(self.directory) as store:
            return store.get(key)

    def movies(self):
        with storage(self.directory) as store:
            return dict(store.movies())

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
                         ["/auth/", "/family/", "/family/", "/movies/", "/family/"])
        self.assertEqual(self.requests[0].data, b"login=private-login&password=private-password")
        self.assertEqual(self.requests[-1].get_header("X-api-token"), "private-token")
        self.assertEqual(self.requests[-1].get_header("Cookie"), "sid=cookie-secret")
        self.assertEqual(self.calls[-1][1], dict(path=self.path, content="movies",
                         scraperid="metadata.local", refresh=True, noupdate=True,
                         scanrecursive=False, usedirectorynames=False))
        self.run_url(self.path)
        calls = main.xbmcplugin.addDirectoryItem.call_args_list
        self.assertEqual(len(calls), len(MOVIES))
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
        self.assertEqual(len(self.requests), 5)

    def test_whole_catalog_is_stable_across_expiry(self):
        self.sync()
        ids = list(self.movies())
        self.assertEqual(ids, [str(m["id"]) for m in MOVIES])
        self.clock += 3599
        self.run_url(ROOT + "sync/", FAMILY, MOVIES, FAMILY)
        self.clock += 1
        self.run_url(ROOT + "sync/", FAMILY, list(reversed(MOVIES)), FAMILY)
        self.assertEqual(list(self.movies()), ids)
        self.assertEqual(self.calls[-1][1]["path"], self.path)
        self.assertEqual(len(self.requests), 11)

    def test_catalog_with_plot_and_empty_cast_reuses_playback(self):
        rows = [dict(m, actors=[], genres=[]) for m in MOVIES]
        self.sync(rows)
        self.assertEqual(len(self.requests), 5)
        self.run_url(self.url, FAMILY, DETAIL)
        self.clock += 3600
        self.run_url(ROOT + "sync/", FAMILY, rows, FAMILY)
        self.assertEqual(len(self.requests), 10)
        self.assertEqual(self.movies()["1"]["actors"], ["Actor"])
        self.assertNotIn("actors", self.movies()["2"])
        self.run_url(self.url + "&kodi_action=refresh_info")
        main.xbmcplugin.addDirectoryItem.call_args.args[2].tag.setCast.assert_called_with(["Actor"])
        for data in (str(self.state("catalog")), str(self.movies())):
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
        self.assertEqual(len(self.requests), 5)

    def test_language_updates_only_matching_record(self):
        self.sync()
        self.addon.getSettingInt.return_value = 1
        self.records = [dict(movieid=42, title="Movie 1", file=self.url, uniqueid={"soap4me": "1"})]
        self.run_url(ROOT + "sync/", FAMILY, MOVIES, FAMILY)
        self.assertIn(("VideoLibrary.SetMovieDetails", dict(movieid=42, title="Фильм 1")), self.calls)
        self.records[0]["title"] = "Custom"
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY, MOVIES, FAMILY)
        self.assertNotIn("VideoLibrary.SetMovieDetails", dict(self.calls))

    def test_foreign_library_and_automatic_versions(self):
        self.select()
        self.foreign = 1
        self.run_url(ROOT + "sync/")
        self.error(30021)
        self.assertEqual(len(self.requests), 2)
        self.group = 0
        self.run_url(ROOT + "sync/", FAMILY, MOVIES, FAMILY)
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
        self.assertEqual(len(self.requests), 6)

    def test_switch_and_unset_require_confirmation_and_new_scope(self):
        self.sync()
        self.dialog.select.return_value = 1
        self.run_url(ROOT + "profile/", FAMILY, {"ok": "1"}, SELECTED)
        self.assertEqual(self.requests[-2].data, b"fid=7")
        self.assertEqual(self.state("profile")["fid"], 7)
        self.assertFalse(self.movies())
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
        self.assertEqual(len(self.requests), 6)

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
            self.assertEqual(self.movies()["1"]["title"], "Movie 1")
            self.assertTrue(self.dialog.ok.called)

    def test_retry_after_stops_catalog_update_and_survives_invocation(self):
        self.sync()
        self.clock += 3600
        self.run_url(ROOT + "sync/", FAMILY, (429, {}, {"Retry-After": "123"}))
        self.assertEqual(len(self.movies()), len(MOVIES))
        self.clock += 122
        self.run_url(self.url)
        self.error(30015)
        self.assertEqual(len(self.requests), 7)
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
        self.assertEqual(len(self.requests), 8)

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
        self.run_url(ROOT + "sync/", LOGIN, FAMILY, MOVIES, FAMILY)
        self.assertEqual(self.requests[2].full_url, api.BASE + "/auth/")
        self.assertFalse(self.requests[2].has_header("X-api-token"))
        self.assertEqual(len(self.requests), 6)

    def test_missing_rpc_never_attempts_global_scan(self):
        self.select()
        kodi.executeJSONRPC = Mock(return_value='{"error":{"code":-32601}}')
        self.run_url(ROOT + "sync/")
        self.error(30018)
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(kodi.executeJSONRPC.call_count, 1)

    def test_denied_description_preserves_session_and_catalog(self):
        self.sync([dict(m, actors=[]) for m in MOVIES])
        self.run_url(self.url, FAMILY, (403, {}, {}))
        self.error(30013)
        self.assertEqual(len(self.movies()), len(MOVIES))
        self.assertEqual(self.state("session")["token"], LOGIN["token"])
        self.assertEqual(len(self.requests), 7)

    def test_changed_movie_id_is_not_overwritten(self):
        self.sync()
        self.records = [dict(movieid=42, title="Movie 1", file=self.url, uniqueid={"soap4me": "2"})]
        self.addon.getSettingInt.return_value = 1
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY, MOVIES, FAMILY)
        self.error(30019)
        self.assertNotIn("VideoLibrary.SetMovieDetails", dict(self.calls))
        self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))

    def test_payload_cannot_select_unlisted_movie_or_send_form(self):
        self.sync()
        for suffix in ("&id=2", "&kodi_action=play", "&fid=1"):
            self.run_url(self.url + suffix)
        self.assertEqual(len(self.requests), 5)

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
        self.run_url(ROOT + "sync/", SELECTED, MOVIES, SELECTED)
        self.assertFalse(self.dialog.ok.called)
        self.assertEqual(self.calls[-1][0], "VideoLibrary.SetSourceContent")
        self.assertEqual(len(self.requests), 7)

    def test_kodi_client_identity_and_form_encoding(self):
        from urllib.parse import parse_qs

        self.credentials.update(login="alex+тест@example.invalid", password=" Пароль&=+% ")
        self.run_url(ROOT + "profile/", dict(LOGIN, ok="1"), FAMILY)
        req = self.requests[0]
        self.assertEqual(req.get_header("User-agent"), "Kodi: plugin.video.soap4.me.movies v0.2.0~beta.2")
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

    def test_upgrade_refreshes_unverified_trial_list_only_on_manual_sync(self):
        self.select()
        path = library.source(self.state("profile"))
        original_rows = catalog.normalize([dict(m, actors=[]) for m in MOVIES])
        old = {k: dict(v, actors=["Original cast"], checked=self.clock)
               for k, v in list(original_rows.items())[:10]}
        with storage(self.directory, write=True) as db:
            db.put("catalog", {"at": self.clock, "rows": original_rows})
            db.put("sample", old)
        self.run_url(path)
        self.assertEqual(main.xbmcplugin.addDirectoryItem.call_count, 10)
        previous = [call.args[1] for call in main.xbmcplugin.addDirectoryItem.call_args_list]
        self.records = [dict(movieid=int(mid), title=row["title"], file=path + "?id=" + mid,
                             uniqueid={"soap4me": mid}) for mid, row in old.items()]
        self.run_url(ROOT + "sync/", FAMILY, [dict(m, actors=[]) for m in MOVIES], FAMILY)
        self.assertEqual(self.calls[-1][1]["path"], path)
        self.assertEqual(self.state("catalog"), {"count": 20, "at": self.clock})
        self.assertFalse(self.state("sample"))
        self.assertEqual(self.movies()["2"]["actors"], ["Original cast"])
        main.xbmcplugin.reset_mock()
        self.run_url(path)
        urls = [call.args[1] for call in main.xbmcplugin.addDirectoryItem.call_args_list]
        self.assertTrue(set(previous).issubset(urls))
        self.assertEqual(len(set(urls)), 20)
        self.assertEqual(len(self.requests), 5)
        self.assertNotIn("VideoLibrary.SetMovieDetails", dict(self.calls))

    def test_actual_status_comes_from_scoped_kodi_count_even_while_scanning(self):
        from datetime import datetime

        self.dialog.select.return_value = 1
        self.run_url(ROOT + "profile/", LOGIN, SELECTED)
        self.run_url(ROOT + "sync/", SELECTED, MOVIES, SELECTED)
        path = library.source(self.state("profile"))
        self.records = [{"file": path + "?id=" + str(i)} for i in range(1, 5)]
        self.records += [{"file": library.LIBRARY + "other/?id=5"}, {"file": "local.mkv"}]
        self.clock += 120
        kodi.getCondVisibility.return_value = True
        self.addon.getLocalizedString.side_effect = lambda n: {
            30031: "profile {}", 30032: "catalog {}", 30033: "Kodi {}",
            30034: "size {:.2f}", 30035: "updated {}", 30040: "scanning"
        }.get(n, str(n))
        self.run_url(ROOT + "status/")
        text = self.dialog.textviewer.call_args.args[1]
        stamp = datetime.fromtimestamp(self.clock - 120).strftime("%Y-%m-%d %H:%M")
        size = (self.directory / "movies.db").stat().st_size / (1024 * 1024)
        self.assertEqual(text.splitlines(), ["profile Viewer", "catalog 20    •    Kodi 4",
                                            f"size {size:.2f}", "updated " + stamp, "scanning"])
        self.assertEqual(self.calls[-1], ("VideoLibrary.GetMovies", {
            "limits": {"end": 1}, "filter": {"field": "path", "operator": "startswith", "value": path}
        }))
        self.assertEqual(len(self.requests), 5)

    def test_status_is_offline_before_login_and_handles_rpc_error(self):
        self.run_url(ROOT + "status/")
        self.assertTrue(self.dialog.textviewer.called)
        self.assertEqual(self.requests, [])
        self.assertEqual(self.calls, [])
        self.dialog.textviewer.reset_mock()
        self.select()
        kodi.executeJSONRPC = Mock(return_value='{"error":{"code":-32601}}')
        self.addon.getLocalizedString.side_effect = lambda n: "{}" if n == 30033 else str(n)
        self.run_url(ROOT + "status/")
        self.assertIn("30039", self.dialog.textviewer.call_args.args[1])
        self.assertEqual(len(self.requests), 2)
        self.credentials["login"] = "other"
        self.run_url(ROOT + "status/")
        self.error(30017)

    def test_new_movies_added_disappeared_retained_no_status_or_date_writes(self):
        self.sync()
        self.clock += 3600
        self.run_url(ROOT + "sync/", FAMILY, [film(99), film(99), film(15)], FAMILY)
        self.assertEqual(self.state("catalog")["count"], 2)
        self.assertEqual(len(self.movies()), 21)
        self.assertIn("99", self.movies())
        self.run_url(self.url + "&kodi_action=check_exists")
        self.assertTrue(main.xbmcplugin.setResolvedUrl.call_args.args[1])
        self.run_url(self.path)
        self.assertEqual(main.xbmcplugin.addDirectoryItem.call_count, 21)
        for call in main.xbmcplugin.addDirectoryItem.call_args_list:
            self.assertFalse(call.args[2].tag.setDateAdded.called)
            self.assertFalse(call.args[2].tag.setPlaycount.called)
        self.assertEqual(set(dict(self.calls)), {"VideoLibrary.GetMovies", "VideoLibrary.GetMovieSets",
                                                "VideoLibrary.SetSourceContent"})
        self.assertEqual([r.get_method() for r in self.requests], ["POST"] + ["GET"] * 7)

    def test_stale_data_keeps_timestamp_and_does_not_repeat_requests(self):
        self.sync()
        initial = self.state("catalog")
        self.clock += 3700
        self.run_url(ROOT + "sync/", FAMILY, [])
        self.assertEqual(self.state("catalog"), initial)
        self.assertEqual(len(self.movies()), 20)
        self.assertIn("sync queued=20 existing=0 api_requests=2", str(kodi.log.call_args_list))

    def test_full_scan_and_playback_scale_without_extra_http(self):
        self.sync([film(i) for i in range(1, 10001)])
        self.assertEqual(self.state("catalog")["count"], 10000)
        seen = set()

        def collect(handle, batch, total):
            self.assertEqual(len(batch), 100)
            self.assertEqual(total, 10000)
            seen.update(url for url, item, folder in batch)
            return True

        with patch.object(library, "xbmcplugin", Mock(addDirectoryItems=collect)), \
                patch.object(library, "item", lambda *args: None):
            self.run_url(self.path)
        self.assertEqual(len(seen), 10000)
        self.assertEqual(len(self.requests), 5)
        self.run_url(self.path + "?id=10000", FAMILY, DETAIL)
        self.assertTrue(main.xbmcplugin.setResolvedUrl.call_args.args[1])
        self.assertEqual(len(self.requests), 7)

    def test_explicit_isa_modes_and_resolution_are_per_item(self):
        self.sync()
        kodi.getCondVisibility.return_value = True
        for mode, resolution, selector, cap in [
                (0, 0, "adaptive", None), (0, 1, "adaptive", "720p"),
                (0, 2, "adaptive", "1080p"), (0, 3, "adaptive", "4K"),
                (1, 2, "ask-quality", None), (2, 1, None, None)]:
            self.addon.getSettingInt.side_effect = {
                "language": 0, "playback": mode, "resolution": resolution
            }.get
            self.run_url(self.url, FAMILY, DETAIL)
            props = dict(call.args for call in main.xbmcplugin.setResolvedUrl.call_args.args[2].setProperty.call_args_list)
            self.assertEqual(props.get("inputstream.adaptive.stream_selection_type"), selector)
            self.assertEqual(props.get("inputstream.adaptive.chooser_resolution_max"), cap)
            self.assertEqual("inputstream" in props, bool(selector))
        self.assertEqual(len(self.requests), 17)

    def test_non_hls_stays_native_even_if_isa_is_enabled(self):
        self.sync()
        kodi.getCondVisibility.return_value = True
        self.run_url(self.url, FAMILY, {"stream_url": "https://media.invalid/movie.mp4"})
        self.assertFalse(main.xbmcplugin.setResolvedUrl.call_args.args[2].setMimeType.called)

    def test_scanner_cancellation_stops_at_batch_boundary(self):
        self.sync([film(i) for i in range(1, 202)])
        main.xbmcplugin.addDirectoryItems.side_effect = [True, False]
        self.run_url(self.path)
        self.assertEqual(main.xbmcplugin.addDirectoryItems.call_count, 2)
        main.xbmcplugin.endOfDirectory.assert_called_once_with(91, succeeded=False, cacheToDisc=False)
        self.assertEqual(len(self.requests), 5)

    def test_repeat_sync_refreshes_only_required_kodi_fields(self):
        self.sync()
        self.records = [dict(file=self.path + "?id=" + str(i)) for i in range(1, 21)]
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY, MOVIES, FAMILY)
        for method, params in self.calls:
            if method == "VideoLibrary.GetMovies":
                if "properties" in params:
                    self.assertEqual(params["properties"], main.viewer.FIELDS)
                else:
                    self.assertEqual(params["limits"], {"end": 1})
        self.assertIn("sync queued=20 existing=20 api_requests=3", str(kodi.log.call_args_list))

    def test_upgrade_allows_playback_before_first_full_sync(self):
        self.select()
        path = library.source(self.state("profile"))
        with storage(self.directory, write=True) as db:
            db.put("sample", {"1": {"title": "Original"}})
            db.put("catalog", {"at": self.clock, "rows": catalog.normalize(MOVIES)})
        self.run_url(path + "?id=1", FAMILY, DETAIL)
        self.assertTrue(main.xbmcplugin.setResolvedUrl.call_args.args[1])
        self.assertEqual(len(self.movies()), 1)
        self.assertEqual(self.state("sample")["1"]["actors"], ["Actor"])
        self.assertNotIn("stream_url", self.state("sample")["1"])

    def test_database_failure_rolls_back_partial_catalog(self):
        self.sync()
        self.clock += 3600
        with self.assertRaises(OSError):
            with storage(self.directory, write=True) as db:
                db.save_movie("99", {"title": "New"})
                db.put("catalog", {"at": self.clock, "count": 21})
                raise OSError()
        self.assertEqual(len(self.movies()), 20)
        self.assertEqual(self.state("catalog")["at"], self.clock - 3600)

    def import_setup(self):
        self.select()
        self.path = library.source(self.state("profile"))
        self.addon.getLocalizedString.side_effect = lambda key: {
            30064: "Downloading {}", 30065: "{} of {}"
        }.get(key, str(key))
        self.progress = Mock()
        main.xbmcgui.DialogProgress.return_value = self.progress
        self.progress.iscanceled.return_value = False
        kodi.Monitor.return_value.waitForAbort.return_value = False
        self.rows = [dict(id=str(n), title=f"Film {n}", year="2000", franchise="Cycle",
                          covers={"big": f"http://images.invalid/{n}.jpg",
                                  "small": f"http://images.invalid/{n}_small.jpg"})
                     for n in range(1, 4)]
        self.details = [dict(id=n, actors=[], genres=[], description_ru=None,
                             description=f"English {n}", start_from=123, stream_url=STREAM,
                             covers={"big": f"https://images.invalid/{n}.jpg",
                                     "small": f"https://images.invalid/{n}_small.jpg"})
                        for n in range(1, 4)]

    def test_realistic_catalog_first_import_and_local_rebuild(self):
        self.import_setup()
        self.rows[0].update(title="One &amp; Two", title_ru="Название", countries="US. AU",
                            interests=[{"name": "A &amp; B"}], content_rating="pg13")
        self.details[0].update(description_ru="Сюжет &#039;1&#039;", actors=[{"name": "An Actor"}],
                               directors=[{"name": "A Director"}], writers=[{"name": "A Writer"}],
                               genres=[{"name": "Drama"}], imdb_id="tt0001234", kinopoisk_id="003")
        self.run_url(ROOT + "sync/", FAMILY, self.rows + [self.rows[0]], FAMILY, *self.details, FAMILY)
        self.assertEqual(self.calls[-1][0], "VideoLibrary.SetSourceContent")
        self.assertEqual([r.full_url.split("/")[-2] for r in self.requests[5:]], ["1", "2", "3", "family"])
        self.assertEqual(self.progress.update.call_count, 3)
        self.progress.close.assert_called_once()
        movies = self.movies()
        self.assertEqual(movies["1"]["description"], "English 1")
        self.assertEqual(movies["1"]["small"], "https://images.invalid/1_small.jpg")
        self.assertEqual(movies["2"]["plot"], "English 2")
        self.assertNotIn("actors", movies["2"])
        self.run_url(self.path)
        card = main.xbmcplugin.addDirectoryItem.call_args_list[0].args[2]
        self.assertEqual(card.label, "One & Two")
        card.tag.setPlot.assert_called_once_with("Сюжет '1'")
        card.tag.setGenres.assert_called_once_with(["Drama"])
        card.tag.setCast.assert_called_once_with(["An Actor"])
        card.tag.setTags.assert_called_once_with(["A & B"])
        card.tag.setWriters.assert_called_once_with(["A Writer"])
        card.tag.setDirectors.assert_called_once_with(["A Director"])
        card.tag.setCountries.assert_called_once_with(["US", "AU"])
        card.tag.setMpaa.assert_called_once_with("pg13")
        card.tag.setUniqueID.assert_any_call("tt0001234", "imdb", False)
        card.tag.setUniqueID.assert_any_call("003", "kinopoisk", False)
        card.tag.setUniqueID.assert_called_with("1", "soap4me", True)
        self.run_url(ROOT + "sync/", FAMILY, self.rows, FAMILY)
        self.assertEqual(len(self.requests), 12)
        self.assertEqual(self.calls[-1][0], "VideoLibrary.SetSourceContent")
        self.clock += 3600
        self.run_url(ROOT + "sync/", FAMILY, self.rows[1:] + [{"id": 4, "title": "New"}], FAMILY,
                     {"id": 4, "actors": [], "description": None}, FAMILY)
        self.assertEqual(len(self.requests), 17)
        self.assertTrue(self.requests[-2].full_url.endswith("/description/4/"))
        self.assertEqual(set(self.movies()), {"1", "2", "3", "4"})
        self.assertEqual(self.movies()["2"]["poster"], "https://images.invalid/2.jpg")
        self.assertNotIn("VideoLibrary.SetMovieDetails", dict(self.calls))
        for value in ("signed", "stream_url", "start_from", "media.invalid", "watched", "private-"):
            self.assertNotIn(value, str(self.movies()) + str(kodi.log.call_args_list))
        kodi.Monitor.return_value.waitForAbort.return_value = True
        self.run_url(self.path + "?id=1", FAMILY, dict(DETAIL, stream_url=STREAM + "-fresh"))
        self.assertEqual(main.xbmcplugin.setResolvedUrl.call_args.args[2].path, STREAM + "-fresh")

    def test_detail_progress_excludes_catalog_only_changes(self):
        self.import_setup()
        old = [dict(film(n), liked=False) for n in range(4, 47)]
        self.run_url(ROOT + "sync/", FAMILY, old, FAMILY)
        self.progress.create.assert_not_called()
        refreshed = [dict(row, imdb_votes=13) for row in old]
        self.requests.clear()
        self.run_url(ROOT + "sync/", FAMILY, refreshed + self.rows, FAMILY, *self.details, FAMILY)
        self.progress.create.assert_called_once_with(main.NAME, "Downloading 3")
        self.assertEqual([call.args for call in self.progress.update.call_args_list],
                         [(33, "1 of 3"), (66, "2 of 3"), (100, "3 of 3")])
        self.assertEqual([r.full_url.split("/")[-2] for r in self.requests],
                         ["family", "movies", "family", "1", "2", "3", "family"])
        self.assertEqual(len(self.movies()), 46)
        self.assertEqual(self.movies()["4"]["imdb"][1], 13)
        self.assertEqual(self.state("last_sync"), dict(at=self.clock, new=3, updated=43,
                         added=0, removed=0, watched=0, skipped=0, requests=7))

    def test_cancelled_detail_import_resumes_after_expiry_and_reorder(self):
        self.import_setup()
        self.progress.iscanceled.side_effect = [False, False, True]
        self.run_url(ROOT + "sync/", FAMILY, self.rows, FAMILY, self.details[0])
        self.error(30066)
        self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))
        self.assertFalse(self.movies())
        with storage(self.directory) as db:
            self.assertEqual(db.pending(), ["2", "3"])
            self.assertNotIn("signed", str(db.db.execute("SELECT data,download FROM incoming").fetchall()))
        self.run_url(self.path)
        main.xbmcplugin.addDirectoryItem.assert_not_called()
        self.progress.iscanceled.side_effect = None
        self.progress.update.reset_mock()
        self.clock += 3600
        self.run_url(ROOT + "sync/", FAMILY, [self.rows[2], self.rows[0]], FAMILY, self.details[2], FAMILY)
        self.progress.update.assert_called_once_with(100, "1 of 1")
        self.assertEqual(set(self.movies()), {"1", "3"})
        self.assertEqual(len(self.requests), 11)
        self.assertTrue(self.requests[-2].full_url.endswith("/description/3/"))

    def test_detail_errors_and_rate_limit_keep_last_checkpoint(self):
        self.import_setup()
        self.run_url(ROOT + "sync/", FAMILY, self.rows, FAMILY, self.details[0],
                     (429, {}, {"Retry-After": "75"}))
        self.error(30015)
        self.run_url(ROOT + "sync/")
        self.error(30015)
        self.assertEqual(len(self.requests), 7)
        self.clock += 75
        for response, code in [(TimeoutError(), 30014), ((403, {}, {}), 30013),
                               ({"id": 3, "actors": []}, 30016), ({"id": 2}, 30016),
                               ({"actors": []}, 30016), ({"id": 2, "actors": {}}, 30016),
                               ((401, {}, {}), 30012)]:
            self.run_url(ROOT + "sync/", FAMILY, self.rows, FAMILY, response)
            self.error(code)
            self.assertTrue(self.requests[-1].full_url.endswith("/description/2/"))
            self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))
        self.assertFalse(self.state("session"))
        self.run_url(ROOT + "sync/", LOGIN, FAMILY, self.rows, FAMILY, *self.details[1:], FAMILY)
        self.assertEqual(len(self.movies()), 3)
        self.assertEqual(self.calls[-1][0], "VideoLibrary.SetSourceContent")

    def test_import_404_keeps_only_missing_film_pending(self):
        self.import_setup()
        self.run_url(ROOT + "sync/", FAMILY, self.rows, FAMILY, self.details[0],
                     (404, {}, {}), self.details[2], FAMILY)
        self.assertIn("30068", self.dialog.ok.call_args.args[1])
        self.assertEqual(self.state("last_sync")["skipped"], 1)
        self.assertEqual(self.state("last_sync")["new"], 2)
        self.assertEqual([call.args[0] for call in self.progress.update.call_args_list], [33, 66, 100])
        self.assertEqual(set(self.movies()), {"1", "3"})
        self.run_url(ROOT + "sync/", FAMILY, self.rows, FAMILY, self.details[1], FAMILY)
        self.assertEqual(len(self.movies()), 3)
        self.assertTrue(self.requests[-2].full_url.endswith("/description/2/"))

    def test_expired_session_mid_import_stops_until_next_manual_sync(self):
        self.import_setup()
        with storage(self.directory, write=True) as db:
            db.put("session", dict(db.get("session"), until=self.clock + 2))
        def tick(seconds):
            self.clock += seconds
            return False
        kodi.Monitor.return_value.waitForAbort.side_effect = tick
        self.run_url(ROOT + "sync/", FAMILY, self.rows, FAMILY, self.details[0])
        self.error(30069)
        self.assertEqual(len(self.requests), 6)
        self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))
        self.run_url(ROOT + "sync/", LOGIN, FAMILY, self.rows, FAMILY, *self.details[1:], FAMILY)
        self.assertEqual(len(self.movies()), 3)
        self.assertEqual(self.requests[6].full_url, api.BASE + "/auth/")

    def test_import_expiry_message_formats_in_both_languages(self):
        import re

        self.import_setup()
        for lang in ("en_gb", "ru_ru"):
            with self.subTest(lang=lang):
                folder = Path(main.__file__).parent / "resources" / "language"
                po = (folder / ("resource.language." + lang) / "strings.po").read_text("utf-8")
                messages = {int(key): local or english for key, english, local in
                            re.findall(r'msgctxt "#(\d+)"\nmsgid "(.*)"\nmsgstr "(.*)"', po)}
                self.addon.getLocalizedString.side_effect = messages.__getitem__
                with storage(self.directory, write=True) as db:
                    db.put("session", dict(db.get("session"), until=self.clock + 1))
                def tick(seconds):
                    self.clock += seconds
                    return False
                kodi.Monitor.return_value.waitForAbort.side_effect = tick
                replies = [FAMILY, self.rows, FAMILY]
                self.run_url(ROOT + "sync/", *replies)
                self.dialog.ok.assert_called_with(main.NAME, messages[30069])
                self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))

    def test_interruption_after_last_download_refreshes_without_new_details(self):
        self.import_setup()
        self.progress.iscanceled.side_effect = [False, False, True]
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY, self.details[0])
        self.error(30066)
        self.assertFalse(self.movies())
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY)
        self.assertEqual(len(self.movies()), 1)
        self.assertEqual(len(self.requests), 9)

    def test_profile_verification_during_long_import_and_profile_reset(self):
        self.import_setup()
        with patch("time.monotonic", side_effect=lambda: self.clock):
            def wait(seconds):
                self.clock += 301
                return False
            kodi.Monitor.return_value.waitForAbort.side_effect = wait
            self.run_url(ROOT + "sync/", FAMILY, self.rows, FAMILY, self.details[0], SELECTED)
        self.error(30017)
        self.assertFalse(self.state("verified"))
        self.assertFalse(self.movies())
        self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))
        self.dialog.select.return_value = 1
        self.run_url(ROOT + "profile/", SELECTED)
        with storage(self.directory) as db:
            self.assertEqual(db.batch_size(), 0)

    def test_previously_scanned_movies_remain_available_during_interruption(self):
        self.import_setup()
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY, self.details[0], FAMILY)
        self.clock += 3600
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY, self.rows, FAMILY, self.details[1], TimeoutError())
        self.error(30014)
        self.run_url(self.path)
        self.assertEqual(main.xbmcplugin.addDirectoryItem.call_count, 1)
        self.assertEqual(set(self.movies()), {"1"})
        self.run_url(ROOT + "sync/", TimeoutError())
        self.error(30014)
        self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))
        self.run_url(ROOT + "sync/", FAMILY, self.rows, FAMILY, self.details[2], FAMILY)
        self.assertEqual(len(self.movies()), 3)

    def test_set_poster_uses_first_release_and_skips_existing_or_mixed_sets(self):
        self.import_setup()
        self.rows[1]["year"] = "1999"
        self.rows[2]["year"] = "1999"
        self.run_url(ROOT + "sync/", FAMILY, self.rows[::-1], FAMILY, *self.details[::-1], FAMILY)
        self.run_url(self.path)
        for args in main.xbmcplugin.addDirectoryItem.call_args_list:
            art = args.args[2].setArt.call_args.args[0]
            self.assertEqual(art["set.poster"], "https://images.invalid/2.jpg")
            self.assertEqual(art["poster"], art["thumb"])
        self.sets = [{"setid": 88, "title": "Cycle"}]
        self.run_url(self.path)
        item = main.xbmcplugin.addDirectoryItem.call_args.args[2]
        self.assertNotIn("set.poster", item.setArt.call_args.args[0])
        self.sets = []
        self.foreign = 1
        self.run_url(self.path)
        item = main.xbmcplugin.addDirectoryItem.call_args.args[2]
        self.assertNotIn("set.poster", item.setArt.call_args.args[0])
        self.assertEqual(len(self.requests), 9)

    def test_short_import_rejects_profile_mismatch_and_refetches_on_resume(self):
        self.import_setup()
        wrong = dict(self.details[0], description_ru="Other viewer", imdb_id="tt0999999")
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY, wrong, SELECTED)
        self.error(30017)
        self.assertFalse(self.state("verified"))
        self.assertFalse(self.movies())
        self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))
        with storage(self.directory) as db:
            self.assertEqual(db.pending(), ["1"])
            self.assertNotIn("Other viewer", str(db.db.execute("SELECT * FROM incoming").fetchall()))
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY, self.details[0], FAMILY)
        card = self.movies()["1"]
        self.assertEqual(card["title"], "Film 1")
        self.assertEqual(card["plot"], "English 1")
        self.assertNotIn("imdb_id", card)
        self.assertTrue(self.requests[-2].full_url.endswith("/description/1/"))

    def test_mismatch_discards_only_downloads_since_last_matching_check(self):
        self.import_setup()
        def step(seconds):
            self.clock += 301
            return False
        with patch("time.monotonic", side_effect=lambda: self.clock):
            kodi.Monitor.return_value.waitForAbort.side_effect = step
            wrong = dict(self.details[1], description_ru="Other viewer")
            self.run_url(ROOT + "sync/", FAMILY, self.rows + [dict(self.rows[2], id=4)], FAMILY,
                         self.details[0], FAMILY, wrong, self.details[2], SELECTED)
        self.error(30017)
        self.assertFalse(self.movies())
        with storage(self.directory) as db:
            self.assertEqual(db.pending(), ["2", "3", "4"])
        self.run_url(ROOT + "sync/", FAMILY, self.rows + [dict(self.rows[2], id=4)], FAMILY, *self.details[1:], dict(self.details[2], id=4), FAMILY)
        self.assertEqual([r.full_url.split("/")[-2] for r in self.requests[-5:]],
                         ["family", "2", "3", "4", "family"])
        self.assertEqual(self.movies()["2"]["plot"], "English 2")

    def test_unavailable_final_check_defers_publication_without_losing_progress(self):
        self.import_setup()
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY, self.details[0], TimeoutError())
        self.error(30014)
        self.assertFalse(self.movies())
        self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))
        self.run_url(ROOT + "sync/", TimeoutError())
        self.assertFalse(self.movies())
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY)
        self.assertEqual(self.movies()["1"]["plot"], "English 1")
        self.assertEqual(sum("/description/" in r.full_url for r in self.requests), 1)

    def test_cancelled_mixed_catalog_keeps_the_published_listing_unchanged(self):
        self.import_setup()
        self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        self.clock += 3600
        self.calls.clear()
        self.progress.iscanceled.return_value = True
        self.run_url(ROOT + "sync/", FAMILY,
                     [dict(film(1), title="Updated"), film(2), self.rows[2]], FAMILY)
        self.error(30066)
        self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))
        self.run_url(self.path)
        main.xbmcplugin.addDirectoryItem.assert_called_once()
        self.assertEqual(main.xbmcplugin.addDirectoryItem.call_args.args[2].label, "Movie 1")
        self.run_url(self.path + "?id=2&kodi_action=check_exists")
        self.assertFalse(main.xbmcplugin.setResolvedUrl.call_args.args[1])
        self.progress.iscanceled.return_value = False
        self.run_url(ROOT + "sync/", FAMILY, [dict(film(1), title="Updated"), film(2), self.rows[2]], FAMILY, self.details[2], FAMILY)
        self.assertEqual(set(self.movies()), {"1", "2", "3"})
        self.assertEqual(self.movies()["1"]["title"], "Updated")

    def test_complete_row_after_expiry_keeps_richer_staged_details(self):
        self.import_setup()
        self.progress.iscanceled.side_effect = [False, False, True]
        detail = dict(self.details[0], imdb_id="tt0000123", kinopoisk_id="003")
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY, detail)
        self.error(30066)
        self.clock += 3600
        self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        card = self.movies()["1"]
        self.assertEqual(card["imdb_id"], "tt0000123")
        self.assertEqual(card["kinopoisk_id"], "003")
        self.assertEqual(card["title"], "Movie 1")
        self.assertEqual(card["description"], "English 1")
        self.assertEqual(len(self.requests), 9)

    def test_plot_priority_across_import_refresh_and_playback(self):
        self.import_setup()
        self.rows[0]["description_ru"] = "Русский"
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:2], FAMILY, *self.details[:2], FAMILY)
        self.assertEqual(self.movies()["1"]["plot"], "Русский")
        self.clock += 3600
        self.run_url(ROOT + "sync/", FAMILY, [dict(self.rows[0], description_ru=None,
                                                    description="New English"), self.rows[1]], FAMILY)
        card = self.movies()["1"]
        self.assertEqual((card["description"], card["description_ru"]), ("New English", "Русский"))
        self.assertEqual(card["plot"], "Русский")
        kodi.Monitor.return_value.waitForAbort.return_value = True
        self.run_url(self.path + "?id=2", FAMILY, dict(self.details[1], description_ru="Перевод"))
        played = main.xbmcplugin.setResolvedUrl.call_args.args[2]
        played.tag.setPlot.assert_called_once_with("Перевод")
        self.assertEqual(self.movies()["2"]["plot"], "Перевод")
        self.run_url(self.path + "?id=2&kodi_action=refresh_info")
        main.xbmcplugin.addDirectoryItem.call_args.args[2].tag.setPlot.assert_called_with("Перевод")

    def test_shutdown_during_last_request_prevents_publication_and_scan(self):
        self.import_setup()
        monitor = kodi.Monitor.return_value
        def abort_in_request(handler, req):
            if "/description/" in req.full_url:
                monitor.abortRequested.return_value = True
            return self.http(req)
        with patch.object(HTTPSHandler, "https_open", abort_in_request):
            self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY, self.details[0])
        self.assertFalse(self.movies())
        self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))
        monitor.abortRequested.return_value = False
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY)
        self.assertEqual(self.movies()["1"]["plot"], "English 1")

    def test_shutdown_after_publication_stops_scan_request(self):
        self.import_setup()
        kodi.Monitor.return_value.abortRequested.side_effect = [False, True]
        self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        self.assertEqual(set(self.movies()), {"1"})
        self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))

    def test_login_change_keeps_local_scanner_callbacks_but_blocks_playback(self):
        self.sync([film(1)])
        self.credentials["login"] = "different"
        self.run_url(self.path)
        self.run_url(self.url + "&kodi_action=refresh_info")
        self.assertEqual(main.xbmcplugin.addDirectoryItem.call_count, 2)
        self.run_url(self.url + "&kodi_action=check_exists")
        self.assertTrue(main.xbmcplugin.setResolvedUrl.call_args.args[1])
        self.run_url(self.url)
        self.error(30017)
        self.run_url(ROOT + "status/")
        self.error(30017)
        self.assertEqual(len(self.requests), 5)

    def test_upgrade_preserves_published_cards_and_refetches_unverified_legacy_rows(self):
        self.import_setup()
        old = {"title": "Original", "description": "Original text", "plot": "Старый перевод"}
        with storage(self.directory, write=True) as db:
            # The first metadata build marked unverified details ready even on mismatch.
            db.db.execute("PRAGMA user_version=0")
            db.db.execute("DROP TABLE incoming")
            db.db.execute("CREATE TABLE incoming(mid TEXT PRIMARY KEY, data TEXT NOT NULL, "
                          "ready INTEGER NOT NULL DEFAULT 0)")
            db.db.execute("INSERT INTO movies VALUES ('1',?)", (json.dumps(old),))
            db.db.execute("INSERT INTO incoming VALUES ('2',?,1)",
                          (json.dumps(dict(old, imdb_id="tt0000123")),))
            db.db.execute("INSERT INTO incoming VALUES ('3',?,0)", (json.dumps(old),))
            db.put("catalog", {"at": self.clock, "count": 3})
            db.put("verified", False)
        rows = [dict(m, description="New English") for m in self.rows[:2]]
        self.run_url(ROOT + "sync/", FAMILY, rows, FAMILY, self.details[1], FAMILY)
        self.assertEqual(self.calls[-1][1]["path"], self.path)
        self.assertEqual([r.full_url.split("/")[-2] for r in self.requests[2:]],
                         ["family", "movies", "family", "2", "family"])
        cards = self.movies()
        self.assertEqual(set(cards), {"1", "2"})
        self.assertEqual(cards["1"]["plot"], "Старый перевод")
        self.assertEqual(cards["1"]["description"], "New English")
        self.assertNotIn("imdb_id", cards["2"])
        self.assertEqual(cards["2"]["plot"], "English 2")

    def test_interim_upgrade_drops_unverified_catalog_once_even_if_profile_now_matches(self):
        self.import_setup()
        with storage(self.directory, write=True) as db:
            # The second schema checked downloads but trusted the original catalog row.
            db.db.execute("PRAGMA user_version=0")
            db.stage("99", {"title": "B-only catalog", "complete": True})
            db.put("catalog", {"at": self.clock, "count": 1})
        self.progress.iscanceled.side_effect = [False, False, True]
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY, self.details[0])
        self.error(30066)
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY)
        self.assertEqual(set(self.movies()), {"1"})
        self.assertEqual(self.movies()["1"]["plot"], "English 1")
        self.assertEqual(len(self.requests), 9)

    def test_upgrade_without_unfinished_import_refreshes_only_catalog(self):
        self.sync()
        with storage(self.directory, write=True) as db:
            db.db.execute("PRAGMA user_version=0")
        self.run_url(ROOT + "sync/", FAMILY, MOVIES, FAMILY)
        self.assertEqual(self.calls[-1][1]["path"], self.path)
        self.assertEqual(len(self.movies()), len(MOVIES))
        self.assertEqual(len(self.requests), 8)

    def test_catalog_profile_change_prevents_staging_and_forces_fresh_fetch(self):
        self.import_setup()
        rows = [dict(film(1), title="B-only catalog"), self.rows[1]]
        self.run_url(ROOT + "sync/", FAMILY, rows, SELECTED)
        self.error(30017)
        self.assertFalse(self.state("verified"))
        self.assertFalse(self.state("catalog"))
        self.assertFalse(self.movies())
        self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))
        with storage(self.directory) as db:
            self.assertEqual(db.batch_size(), 0)
        self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        self.assertEqual(set(self.movies()), {"1"})
        self.assertEqual(self.movies()["1"]["title"], "Movie 1")
        self.assertEqual(len(self.requests), 8)

    def test_timeout_after_refresh_keeps_old_snapshot_and_expired_timestamp(self):
        self.sync([film(1)])
        old = self.state("catalog")
        self.clock += 3600
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY, [film(2)], TimeoutError())
        self.error(30014)
        self.assertEqual(self.state("catalog"), old)
        self.assertEqual(set(self.movies()), {"1"})
        self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))
        self.run_url(ROOT + "sync/", FAMILY, [film(3)], FAMILY)
        self.assertEqual(set(self.movies()), {"1", "3"})
        self.assertEqual(self.state("catalog")["at"], self.clock)

    def test_abort_during_final_profile_check_skips_scan_and_reuses_download(self):
        self.import_setup()
        monitor = kodi.Monitor.return_value
        monitor.abortRequested.side_effect = [False, True]
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY, self.details[0], FAMILY)
        self.assertFalse(self.movies())
        self.assertNotIn("VideoLibrary.SetSourceContent", dict(self.calls))
        monitor.abortRequested.side_effect = None
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY)
        self.assertEqual(len(self.movies()), 1)
        self.assertEqual(len(self.requests), 10)

    def test_profile_change_seen_in_picker_discards_unconfirmed_download(self):
        self.import_setup()
        self.progress.iscanceled.side_effect = [False, False, True]
        self.run_url(ROOT + "sync/", FAMILY, self.rows[:1], FAMILY, self.details[0])
        self.error(30066)
        self.dialog.select.return_value = -1
        self.run_url(ROOT + "profile/", SELECTED)
        self.assertFalse(self.state("verified"))
        with storage(self.directory) as db:
            self.assertEqual(db.pending(), ["1"])

    def local_record(self, n=1, **overrides):
        record = dict(movieid=n + 100, file=self.path + "?id=" + str(n),
                      uniqueid={"soap4me": str(n)}, title=f"Movie {n}",
                      tag=["My tag"], playcount=0, resume={"position": 0.0})
        return {**record, **overrides}

    def updates(self):
        return [args for method, args in self.calls if method == "VideoLibrary.SetMovieDetails"]

    def test_summary_combines_both_passes_and_reuses_localized_counts_in_status(self):
        self.sync([dict(film(1), liked=False)])
        self.records = [self.local_record()]
        self.addon.getSettingBool.side_effect = lambda name: name == "watched"
        self.addon.getLocalizedString.side_effect = lambda n: {
            30077: "Results", 30078: "Last sync {}", 30079: "new {} updated {}",
            30080: "+{} -{}", 30081: "watched {} requests {}"
        }.get(n, str(n))
        def finished():
            self.records.append(self.local_record(2, resume={"position": 123}))
            return True
        with patch.object(main.viewer.ScanMonitor, "wait", side_effect=finished):
            self.run_url(ROOT + "sync/", FAMILY, MOVIES[:2], FAMILY)
        lines = "new 1 updated 0\n+2 -0\nwatched 1 requests 3"
        self.dialog.ok.assert_called_with("Results", lines)
        self.run_url(ROOT + "status/")
        status = self.dialog.textviewer.call_args.args[1]
        self.assertIn("Last sync ", status)
        self.assertTrue(status.endswith(lines))
        self.assertEqual(len(self.requests), 8)
        self.run_url(ROOT + "sync/", FAMILY, [dict(film(1), liked=False), film(2)], FAMILY)
        self.dialog.ok.assert_called_with("Results", "new 0 updated 0\n+0 -1\nwatched 0 requests 3")
        self.run_url(ROOT + "sync/", FAMILY, [dict(film(1), liked=False), film(2)], FAMILY)
        self.dialog.ok.assert_called_with("Results", "new 0 updated 0\n+0 -0\nwatched 0 requests 3")

    def test_summary_counts_only_successful_changes_and_includes_login(self):
        self.import_setup()
        self.records = [self.local_record(tag=[main.viewer.TAG]), self.local_record(2)]
        with storage(self.directory, write=True) as db:
            db.put("session", None)
        self.run_url(ROOT + "sync/", LOGIN, FAMILY, MOVIES[:2], FAMILY)
        self.assertEqual(self.state("last_sync"), dict(at=self.clock, new=2, updated=0,
                         added=1, removed=0, watched=0, skipped=0, requests=4))
        self.run_url(ROOT + "sync/", FAMILY, [dict(row, liked=False) for row in MOVIES[:2]], FAMILY)
        self.assertEqual(self.state("last_sync")["removed"], 1)
        self.assertIn(main.viewer.TAG, self.records[0]["tag"])

    def test_failed_cancelled_or_stale_sync_preserves_summary_and_profile_reset_clears_it(self):
        self.import_setup()
        row = dict(film(1), liked=False)
        self.run_url(ROOT + "sync/", FAMILY, [row], FAMILY)
        previous = self.state("last_sync")
        self.assertEqual(previous["new"], 1)
        self.clock += 60
        self.run_url(ROOT + "sync/", TimeoutError())
        self.assertEqual(self.state("last_sync"), previous)
        self.progress.iscanceled.return_value = True
        self.run_url(ROOT + "sync/", FAMILY, self.rows, FAMILY)
        self.error(30066)
        self.assertEqual(self.state("last_sync"), previous)
        with patch.object(main.viewer.ScanMonitor, "wait", return_value=False):
            self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        self.assertEqual(self.state("last_sync"), previous)
        self.dialog.select.return_value = 1
        self.run_url(ROOT + "profile/", SELECTED)
        self.assertIsNone(self.state("last_sync"))

    def test_existing_movies_one_way_import_and_immediate_refresh(self):
        self.sync(MOVIES[:3])
        self.addon.getSettingBool.side_effect = lambda name: name == "watched"
        self.records = [self.local_record(), self.local_record(2, playcount=4),
                        self.local_record(3, resume={"position": 120.5})]
        self.run_url(ROOT + "sync/", FAMILY, MOVIES[:3], FAMILY)
        tag = ["My tag", "Soap4.me Favorites"]
        self.assertEqual(self.updates(), [dict(movieid=101, playcount=1, tag=tag),
                                          dict(movieid=102, tag=tag), dict(movieid=103, tag=tag)])
        self.assertEqual([r.full_url.split("/")[-2] for r in self.requests[-3:]],
                         ["family", "movies", "family"])
        self.assertEqual(len([r for r in self.requests if r.get_method() == "POST"]), 1)
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY, MOVIES[:3], FAMILY)
        self.assertFalse(self.updates())
        self.assertNotIn("VideoLibrary.GetMovieDetails", dict(self.calls))
        self.assertEqual(self.records[2]["resume"], {"position": 120.5})
        self.assertEqual(self.records[1]["playcount"], 4)

    def test_local_unwatch_survives_until_new_remote_watch_and_unlike_keeps_tags(self):
        self.sync([film(1)])
        self.addon.getSettingBool.side_effect = lambda name: name == "watched"
        self.records = [self.local_record()]
        self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        self.records[0]["playcount"] = 0
        self.records[0]["tag"].append("Handmade")
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        self.assertFalse(self.updates())
        self.run_url(ROOT + "sync/", FAMILY, [dict(film(1), watched=False, liked="0")], FAMILY)
        self.assertEqual(self.updates(), [dict(movieid=101, tag=["My tag", "Handmade"])])
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY, [dict(film(1), watched="1", liked=0)], FAMILY)
        self.assertEqual(self.updates(), [dict(movieid=101, playcount=1)])
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY, [dict(film(1), watched=False, liked=False)], FAMILY)
        self.assertFalse(self.updates())
        self.assertEqual(self.records[0]["playcount"], 1)

    def test_watch_import_opt_in_and_preexisting_tag_is_preserved(self):
        self.sync([film(1)])
        self.records = [self.local_record(tag=[main.viewer.TAG])]
        self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        self.run_url(ROOT + "sync/", FAMILY, [dict(film(1), liked=False)], FAMILY)
        self.assertFalse(self.updates())
        self.addon.getSettingBool.side_effect = lambda name: name == "watched"
        self.run_url(ROOT + "sync/", FAMILY, [dict(film(1), liked=False)], FAMILY)
        self.assertEqual(self.updates(), [dict(movieid=101, playcount=1)])

    def test_unknown_flags_stale_data_and_wrong_profile_do_not_reconcile(self):
        self.sync([film(1)])
        self.records = [self.local_record()]
        self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        before = self.state("viewer_marks")
        self.calls.clear()
        for bad in (None, "no", 2, [], {}):
            self.run_url(ROOT + "sync/", FAMILY, [dict(film(1), liked=bad, watched=bad)], FAMILY)
        self.run_url(ROOT + "sync/", TimeoutError())
        self.run_url(ROOT + "sync/", FAMILY, [dict(film(1), liked=False)], SELECTED)
        self.assertFalse(self.updates())
        self.assertEqual(self.state("viewer_marks"), before)
        self.records.clear()
        self.dialog.select.return_value = 1
        self.run_url(ROOT + "profile/", SELECTED)
        self.assertFalse(self.state("viewer_marks"))

    def test_recheck_movie_identity_tags_and_progress_before_writing(self):
        self.sync(MOVIES[:3])
        self.addon.getSettingBool.side_effect = lambda name: name == "watched"
        self.records = [self.local_record(), self.local_record(2), self.local_record(3)]
        def altered(raw):
            req = json.loads(raw)
            if req["method"] == "VideoLibrary.GetMovieDetails":
                self.records[0].update(file="file:///foreign.mkv")
                self.records[1].update(uniqueid={"soap4me": "456"})
                self.records[2].update(tag=["Changed"], resume={"position": 900})
            return self.rpc(raw)
        kodi.executeJSONRPC = altered
        self.run_url(ROOT + "sync/", FAMILY, MOVIES[:3], FAMILY)
        self.assertEqual(self.updates(), [dict(movieid=103, tag=["Changed", main.viewer.TAG])])
        self.assertEqual(set(self.state("viewer_marks")), {"3"})

    def test_bad_json_after_success_keeps_tag_ownership_and_manual_unwatch(self):
        self.sync(MOVIES[:2])
        self.records = [self.local_record(), self.local_record(2)]
        self.addon.getSettingBool.side_effect = lambda name: name == "watched"

        def broken(raw):
            req = json.loads(raw)
            if req["method"] == "VideoLibrary.GetMovieDetails" and req["params"]["movieid"] == 102:
                return "{"
            return self.rpc(raw)

        kodi.executeJSONRPC = broken
        self.run_url(ROOT + "sync/", FAMILY, MOVIES[:2], FAMILY)
        self.error(30018)
        self.assertEqual(self.records[0]["playcount"], 1)
        self.records[0]["playcount"] = 0
        kodi.executeJSONRPC = self.rpc
        self.run_url(ROOT + "sync/", FAMILY, MOVIES[:2], FAMILY)
        self.assertEqual([r["playcount"] for r in self.records], [0, 1])
        self.run_url(ROOT + "sync/", FAMILY, [dict(r, liked=False) for r in MOVIES[:2]], FAMILY)
        self.assertEqual([r["tag"] for r in self.records], [["My tag"], ["My tag"]])

    def test_process_exit_inside_kodi_write_preserves_tag_and_manual_unwatch(self):
        import subprocess

        self.sync(MOVIES[:2])
        # Persist only the simulated Kodi record. The child exits before the RPC returns.
        child = """
import json, os, sys
from pathlib import Path
sys.path[:0] = sys.argv[1:3]
import test_addon as fx
case = fx.PluginTests()
case.setUp()
case.directory = Path(sys.argv[3])
fx.main.xbmcvfs.translatePath.return_value = str(case.directory)
case.path = fx.library.source(case.state('profile'))
case.records = [case.local_record(), case.local_record(2)]
case.addon.getSettingBool.side_effect = lambda key: key == 'watched'
def stop(raw):
    answer = case.rpc(raw)
    if json.loads(raw)['method'] == 'VideoLibrary.SetMovieDetails':
        (case.directory / 'kodi.json').write_text(json.dumps(case.records))
        os._exit(99)
    return answer
fx.kodi.executeJSONRPC = stop
case.run_url(fx.ROOT + 'sync/', fx.FAMILY, fx.MOVIES[:2], fx.FAMILY)
"""
        result = subprocess.run([sys.executable, "-I", "-c", child, str(Path(main.__file__).parent),
                                 str(Path(__file__).parent), str(self.directory)], timeout=20)
        self.assertEqual(result.returncode, 99)
        self.records = json.loads((self.directory / "kodi.json").read_text())
        self.assertEqual(self.records[0]["playcount"], 1)
        self.assertIn(main.viewer.TAG, self.records[0]["tag"])
        self.records[0]["playcount"] = 0
        self.addon.getSettingBool.side_effect = lambda key: key == "watched"
        self.run_url(ROOT + "sync/", FAMILY, MOVIES[:2], FAMILY)
        self.assertEqual([r["playcount"] for r in self.records], [0, 1])
        self.run_url(ROOT + "sync/", FAMILY, [dict(r, liked=False) for r in MOVIES[:2]], FAMILY)
        self.assertEqual([r["tag"] for r in self.records], [["My tag"], ["My tag"]])

    def test_lost_watch_reply_preserves_preexisting_tag_and_manual_unwatch(self):
        self.sync([film(1)])
        self.records = [self.local_record(tag=[main.viewer.TAG])]
        self.addon.getSettingBool.side_effect = lambda name: name == "watched"

        def lost_reply(raw):
            answer = self.rpc(raw)
            return "{" if json.loads(raw)["method"] == "VideoLibrary.SetMovieDetails" else answer

        kodi.executeJSONRPC = lost_reply
        self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        self.error(30018)
        self.assertEqual(self.updates(), [dict(movieid=101, playcount=1)])
        self.records[0]["playcount"] = 0
        kodi.executeJSONRPC = self.rpc
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY, [dict(film(1), liked=False)], FAMILY)
        self.assertFalse(self.updates())
        with storage(self.directory) as db:
            self.assertFalse(db.viewer_writes())

    def test_pending_writes_do_not_follow_replaced_ids_or_profile_resets(self):
        self.sync(MOVIES[:2])
        with storage(self.directory, write=True) as db:
            for mid in ("1", "2"):
                db.start_viewer_write(mid, 100 + int(mid), {"tag": [], "playcount": 1})
        self.records = [self.local_record(movieid=201, tag=[main.viewer.TAG])]
        self.addon.getSettingBool.side_effect = lambda name: name == "watched"
        self.run_url(ROOT + "sync/", FAMILY, [dict(film(1), liked=False)], FAMILY)
        self.assertEqual(self.updates(), [dict(movieid=201, playcount=1)])
        with storage(self.directory, write=True) as db:
            self.assertEqual(set(db.viewer_writes()), {"2"})
            db.reset_catalog()
            self.assertFalse(db.viewer_writes())

    def test_empty_rpc_error_after_write_keeps_tag_ownership_and_manual_unwatch(self):
        self.sync([film(1)])
        self.records = [self.local_record()]
        self.addon.getSettingBool.side_effect = lambda name: name == "watched"

        def damaged(raw):
            answer = self.rpc(raw)
            if json.loads(raw)["method"] == "VideoLibrary.SetMovieDetails":
                return json.dumps({"jsonrpc": "2.0", "id": 1, "error": {}})
            return answer

        kodi.executeJSONRPC = damaged
        self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        self.error(30018)
        self.assertEqual(self.records[0]["playcount"], 1)
        self.assertIn(main.viewer.TAG, self.records[0]["tag"])
        self.records[0]["playcount"] = 0
        kodi.executeJSONRPC = self.rpc
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY, [dict(film(1), liked=False)], FAMILY)
        self.assertEqual(self.updates(), [dict(movieid=101, tag=["My tag"])])
        self.assertEqual(self.records[0]["playcount"], 0)
        self.assertEqual(self.state("last_sync")["requests"], 3)
        with storage(self.directory) as db:
            self.assertFalse(db.viewer_writes())

    def test_malformed_or_mismatched_errors_are_not_confirmed_rejections(self):
        error = {"code": -32602, "message": "Invalid params"}
        response = {"jsonrpc": "2.0", "id": 1, "error": error}
        for change in ({"error": {"code": -32602}}, {"error": {"message": "Invalid params"}},
                       {"error": dict(error, code=True)}, {"error": dict(error, code="-32602")},
                       {"error": dict(error, message=1)}, {"error": dict(error, message=" ")},
                       {"id": 2}, {"id": True}, {"jsonrpc": "1.0"}, {"result": "OK"}):
            with self.subTest(change=change):
                kodi.executeJSONRPC = Mock(return_value=json.dumps({**response, **change}))
                with self.assertRaises(library.Problem) as exc:
                    library.rpc("VideoLibrary.SetMovieDetails", movieid=101, playcount=1)
                self.assertNotIsInstance(exc.exception, library.RpcRejected)
                self.assertEqual(exc.exception.args, (30018,))

    def test_explicit_rejection_retries_watch_on_next_manual_sync(self):
        self.sync([film(1)])
        self.records = [self.local_record()]
        self.addon.getSettingBool.side_effect = lambda name: name == "watched"

        def reject(raw):
            if json.loads(raw)["method"] == "VideoLibrary.SetMovieDetails":
                return json.dumps({"jsonrpc": "2.0", "id": 1,
                                   "error": {"code": -32602, "message": "Invalid params", "data": {}}})
            return self.rpc(raw)

        kodi.executeJSONRPC = reject
        self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        self.error(30018)
        kodi.executeJSONRPC = self.rpc
        self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        self.assertEqual(self.updates(), [dict(movieid=101, tag=["My tag", main.viewer.TAG], playcount=1)])

    def test_partial_scan_keeps_successes_and_previous_summary_until_manual_retry(self):
        self.sync([dict(film(1), liked=False)])
        old = self.state("last_sync")
        self.assertIsNotNone(old)
        self.records = [self.local_record()]
        rows = [dict(film(1), liked=False), film(2), film(3)]
        self.clock += 60
        self.dialog.ok.reset_mock()

        def partial():
            self.records.append(self.local_record(2))
            return True

        with patch.object(main.viewer.ScanMonitor, "wait", side_effect=partial):
            self.run_url(ROOT + "sync/", FAMILY, rows, FAMILY)
        self.assertIn(main.viewer.TAG, self.records[1]["tag"])
        self.assertEqual(self.state("last_sync"), old)
        self.dialog.ok.assert_not_called()
        self.dialog.notification.assert_called_with(main.NAME, "30076")
        self.assertEqual(len(self.requests), 8)
        self.assertEqual(set(self.state("viewer_marks")), {"1", "2"})
        self.records.append(self.local_record(3))
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY, rows, FAMILY)
        self.assertEqual(self.updates(), [dict(movieid=103, tag=["My tag", main.viewer.TAG])])
        self.assertEqual(self.state("last_sync")["added"], 1)
        self.assertEqual(len(self.requests), 11)

    def test_post_scan_applies_new_ids_without_lock_or_http(self):
        self.import_setup()
        self.addon.getSettingBool.side_effect = lambda name: name == "watched"
        def finished():
            with storage(self.directory, write=True) as db:
                self.assertEqual(db.count(), 2)
            self.records = [self.local_record(), self.local_record(2)]
            return True
        with patch.object(main.viewer.ScanMonitor, "wait", side_effect=finished):
            self.run_url(ROOT + "sync/", FAMILY, MOVIES[:2], FAMILY)
        self.assertEqual(len(self.updates()), 2)
        self.assertEqual(self.state("last_sync"), dict(at=self.clock, new=2, updated=0,
                         added=2, removed=0, watched=2, skipped=0, requests=3))
        self.assertEqual(len(self.requests), 5)
        self.assertTrue(all(rec["playcount"] == 1 for rec in self.records))
        self.assertFalse(any("liked" in m or "watched" in m for m in self.movies().values()))
        self.assertFalse(any(method.startswith("Favourites") for method, _ in self.calls))

    def test_late_scan_callback_cannot_apply_superseded_sync(self):
        self.import_setup()
        def finished():
            with storage(self.directory, write=True) as db:
                db.put("sync_id", "newer")
            self.records = [self.local_record()]
            return True
        with patch.object(main.viewer.ScanMonitor, "wait", side_effect=finished):
            self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        self.assertFalse(self.updates())
        self.assertIsNone(self.state("last_sync"))
        self.dialog.ok.assert_not_called()

    def test_video_scan_observer_ignores_music_and_exits_on_abort(self):
        monitor = main.viewer.ScanMonitor()
        monitor.onScanFinished("music")
        self.assertFalse(monitor.finished)
        self.assertFalse(monitor.wait())
        monitor.onScanStarted("video")
        monitor.onScanFinished("video")
        self.assertTrue(monitor.wait())

    def test_failed_local_write_can_be_retried_without_repeating_acknowledged_marks(self):
        self.sync(MOVIES[:2])
        self.records = [self.local_record(), self.local_record(2)]
        def fail_second(raw):
            req = json.loads(raw)
            if req["method"] == "VideoLibrary.SetMovieDetails" and req["params"]["movieid"] == 102:
                return json.dumps({"jsonrpc": "2.0", "id": 1,
                                   "error": {"code": -32602, "message": "Invalid params"}})
            return self.rpc(raw)
        kodi.executeJSONRPC = fail_second
        self.run_url(ROOT + "sync/", FAMILY, MOVIES[:2], FAMILY)
        self.error(30018)
        self.assertEqual(set(self.state("viewer_marks")), {"1"})
        self.assertIsNone(self.state("last_sync"))
        kodi.executeJSONRPC = self.rpc
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY, MOVIES[:2], FAMILY)
        self.assertEqual(self.updates(), [dict(movieid=102, tag=["My tag", main.viewer.TAG])])

    def test_sync_installs_and_removes_categories_without_network_on_removal(self):
        import xml.etree.ElementTree as ET
        self.import_setup()
        self.addon.getSettingBool.side_effect = lambda name: name == "categories"
        profile = self.directory / "profile"
        paths = {"special://profile/": str(profile), "special://database/": str(profile / "Database")}
        video = profile / "library" / "video"
        vfs = Mock()
        vfs.translatePath.side_effect = lambda key: paths.get(key, str(self.directory))
        stock = (["movies", "tvshows", "musicvideos"], ["files.xml", "addons.xml", "playlists.xml"])
        vfs.listdir.side_effect = lambda path: stock if path == main.nodes.STOCK else ([], ["index.xml"])
        vfs.File.return_value.readBytes.return_value = b"<node/>"
        with patch.object(main.nodes, "xbmcvfs", vfs):
            self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
            self.assertTrue((video / "tvshows/index.xml").exists())
            path = video / "movies/soap4me-watchlist.xml"
            before = path.stat().st_mtime_ns
            xml = ET.parse(path)
            self.assertEqual(xml.findtext("label"), "Soap4.me Watchlist")
            self.assertEqual([(r.get("field"), r.findtext("value")) for r in xml.findall("rule")],
                             [("path", library.LIBRARY), ("tag", main.viewer.TAG), ("playcount", "0")])
            self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
            self.assertEqual(path.stat().st_mtime_ns, before)
            favorites = video / "movies/soap4me-favorites.xml"
            self.assertEqual(len(ET.parse(favorites).findall("rule")), 2)
            favorites.write_text("Edited")
            self.run_url(ROOT + "remove-nodes/")
            self.addon.setSettingBool.assert_called_once_with("categories", False)
            self.assertFalse(path.exists())
            self.assertEqual(favorites.read_text(), "Edited")
            self.assertTrue((video / "files.xml").exists())
            self.assertEqual(len(self.requests), 8)
            self.error(30073)

    def test_incomplete_stock_copy_and_shared_profile_leave_no_partial_menu(self):
        profile = self.directory / "profile"
        vfs = Mock()
        vfs.translatePath.side_effect = [str(profile), str(profile / "Database")]
        vfs.listdir.return_value = ([], ["index.xml"])
        vfs.File.return_value.readBytes.return_value = b"<node/>"
        with patch.object(main.nodes, "xbmcvfs", vfs):
            with self.assertRaises(OSError):
                main.nodes.update(True)
            self.assertFalse((profile / "library/video").exists())
            vfs.translatePath.side_effect = [str(profile), str(self.directory / "Database")]
            with self.assertRaises(OSError):
                main.nodes.update(True)
            self.assertFalse((profile / "library/video").exists())

    def test_unknown_progress_does_not_consume_watched_mark(self):
        self.sync([film(1)])
        self.addon.getSettingBool.side_effect = lambda name: name == "watched"
        self.records = [self.local_record(resume={}, tag=[])]
        self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        self.assertEqual(self.updates(), [dict(movieid=101, tag=[main.viewer.TAG])])
        self.records[0]["resume"] = {"position": 0}
        self.calls.clear()
        self.run_url(ROOT + "sync/", FAMILY, [dict(film(1), liked=0)], FAMILY)
        self.assertEqual(self.updates(), [dict(movieid=101, tag=[], playcount=1)])

    def test_login_change_during_catalog_fetch_stops_viewer_import(self):
        self.sync([film(1)])
        self.records = [self.local_record()]
        def change_login(handler, req):
            if req.full_url.endswith("/movies/"):
                self.credentials["login"] = "other"
            return self.http(req)
        with patch.object(HTTPSHandler, "https_open", change_login):
            self.run_url(ROOT + "sync/", FAMILY, [film(1)], FAMILY)
        self.error(30017)
        self.assertFalse(self.updates())
