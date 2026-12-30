# Testing

## Offline checks

Run from the repository root with Python 3 and the standard library.

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q main.py movies tests build.py
python3 build.py
python3 -m zipfile -t dist/plugin.video.soap4.me.movies-0.2.0~beta.2.zip
python3 -m tests.benchmark 10000
git diff --check
```

Tests invoke the plugin entry point with synthetic responses and a temporary SQLite database. Kodi APIs and JSON-RPC are simulated. The HTTPS handler is replaced, and socket connections and DNS are blocked in entry-point tests. Coverage includes old snapshot migration, duplicate IDs, missing movies, immediate repeat sync, stale reads, profile changes, password encoding, 401/403/429, offline status during scans, scoped library counts, playback modes, redaction and ZIP reproducibility. The 10,000-movie path test substitutes lightweight list items. No live Soap4.me traffic or actual Kodi scans take place.

Regression tests cover profile changes during short and long imports, resuming after a mismatch or timeout, cancellation with mixed complete and sparse cards, preservation of IDs across catalog expiry and Russian plots across merges. They simulate shutdown during the last HTTP call and before the scan, upgrade an interrupted older database and exercise local scanner callbacks after a login change.

An offline migration check used temporary databases produced by both earlier builds. The `c9f056c` run left a ready description after a profile mismatch. The `d4c80ad` run retained an unverified catalog title. The updated build refetched the list, excluded the other viewer's values and preserved the original source in both cases. Tests also cover a completed import with no pending rows, a timeout immediately after a catalog refresh and a second cancellation after upgrading.

An offline regression changes the vote count on 43 cached movies and adds three films that need descriptions. The download dialog counts only those three requests and reaches 100% after the third. The summary reports three new cards, 43 updates and seven requests including the catalog and profile checks. Tests also cover both passes of mark import, unchanged repeats, profile resets, skipped descriptions, missed callbacks, stale results and offline status.

An interruption test runs the entry point in a child process. The simulated Kodi library persists a change and exits the process before returning its reply. After a manual unwatch, another sync must preserve the local choice. Removing the service favorite must remove only the imported tag. Separate tests cover malformed replies, explicit rejection, replacement records, profile reset and a scan that signals completion with only some new IDs present. The partial scan must preserve the previous report and the next sync must apply only missing marks.

## Synthetic load

The benchmark generates UTF-8 titles, a plot, ten actors, director, genres, poster URL and ratings for each film. With a confirmed session it times JSON decoding, normalization, storage and publication, then iterates the cached rows. An immediate repeat fetches the same list again. Both runs include profile checks before and after each catalog. All measurements below are from one development machine.

| Cards | JSON | SQLite | Cold prepare | Repeat prepare | Cold snapshot read |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 1.30 MiB | 1.35 MiB | 121 ms | 68 ms | 13 ms |
| 5,000 | 6.51 MiB | 6.64 MiB | 523 ms | 402 ms | 65 ms |
| 10,000 | 13.02 MiB | 13.23 MiB | 1,071 ms | 809 ms | 112 ms |

These synthetic rows already include full cards. Each run used three simulated requests, with zero description calls. The benchmark excludes network time, artwork, Kodi list construction, JSON-RPC, actual media database writes and playback. It cannot predict total sync time on Google TV.

A separate entry-point simulation started with 1,500 and 10,000 existing Kodi movies, all eligible for a favorite and a watched mark. Each run used three service requests. The first import used 3,005 and 20,005 local JSON-RPC calls respectively, including one fresh read and one combined write per changed film. Both unchanged repeats used five local calls with zero movie writes. The SQLite recovery log was empty after each successful pass.

## Offline replay of supplied responses

A separate offline check used the ten matching detail responses with their catalog rows through the add-on entry point. All ten produced Russian plots, genres, secondary IDs and HTTPS posters. Eight had cast. A second simulation used all 1,510 catalog rows with those ten details and 1,500 synthetic responses. With simulated one-second waits and zero network latency, sync used 1,516 requests including profile checks before and after the catalog, two periodic checks and a final check. It selected 173 franchise posters. Both immediate and later repeats required three calls each. With watched import enabled and simulated empty viewing history, 624 targeted local updates applied all positive flags. Subsequent unchanged syncs required no further tag or count writes. Raw responses are excluded from the repository. These measurements do not establish device performance or server quotas.

## Viewer import acceptance on Kodi 22

1. Install the ZIP over a working test library. Record a custom tag, an in-progress item, a manually favorited item and a movie watched more than once. Keep the same viewer. Do not clear the library.
2. Run sync with watched import off. Check **Movies → Categories** in Estuary. Compare **Soap4.me Favorites** to the service and **Soap4.me Watchlist** to the subset with zero local plays. Verify Kodi's own Favourites and other video categories. If necessary restart Kodi once for a menu reload.
3. Enable watched import, read the date warning and sync. Check existing counts, resume points, custom tags and manual favorites. Clear one imported watch mark locally and sync again. The same server mark must not restore it.
4. Check a future newly imported favorite after the scanner finishes. Repeat sync immediately and verify the three API calls when unchanged. Exercise category removal and recreation. Shared or custom layouts must retain their existing files.
5. The offline checks used a simulated Kodi library and the 34 stock video XML files from the pinned Kodi tree. Creating the two nodes twice preserved every original file. Removing them left exactly the originals. Test the actual skin, storage permissions, scan callbacks and the cost of the first batch of local edits on Google TV.

## Reported on Google TV

### 0.2.0 beta 2 on Kodi 22

On the same **Sony XR-55X90K** with Google TV, the tester enabled **Import watched marks** in the [published beta 2](https://github.com/choupacca/soap4me-movies/releases/tag/v0.2.0-beta.2) with an existing library.

| Check | Observation |
| --- | --- |
| First import | 457 watched marks, three API requests and no other reported changes. The tester estimated about one minute. |
| Watchlist | 104 films before import and 85 after. Only favorites with zero local plays qualify. |
| Last played | Kodi displayed the import date. The service supplied no viewing date for this import. |
| Immediate repeat | Zero imported marks, three API requests and a much faster sync. |
| Manual unwatch | After **Mark as unwatched** in Kodi, the next sync left that movie unwatched. |

The tester has yet to compare both summary displays, verify the progress counter with a mix of catalog updates and new films, or check a newly scanned favorite. The interrupted-write recovery and partial scan warning were added after this build and have only been tested offline.

### 0.2.0 beta 1 on Kodi 22

The tester used a **Sony XR-55X90K** running Google TV with Kodi 22, kept the existing library and left **Import watched marks** off. Manual sync added three films and preserved existing resume points. Both Soap4.me categories appeared. Adding and removing a favorite on the website was reflected in Kodi after sync. Watchlist showed favorites with zero local plays. Marking one as watched in Kodi removed it from Watchlist and kept it in Favorites.

The tester recalled a progress total of about 46. The published beta included catalog-only changes in that total. The exact changes on this device are unknown.

### Full metadata build on Kodi 22

The tester used the ZIP built from `27efe08`. These are manual observations from one installation. The subsequent packaging safeguard, session-expiry message and review fixes have offline coverage only.

| Check | Observation |
| --- | --- |
| Library counts | Add-on status showed 1,512 catalog films and 1,512 imported into Kodi after incremental sync. Matching counts do not verify every stream. |
| Storage | 7.32 MiB for the add-on SQLite file. Kodi's video database and image cache are separate. |
| Initial preparation | The tester observed roughly one film per second. No exact duration was recorded. The configured pauses alone take about 25 minutes for 1,510 new films. |
| Kodi scan | Approximately ten additional minutes by the tester's estimate. |
| Metadata and artwork | Plots, cast and movie artwork appeared in the library. New sets displayed the first film's poster. |
| Repeat sync | The next day's manual sync added only new films. They appeared in **Recently added**. Playback progress survived another sync. |
| Playback | UHD playback generally worked with InputStream Adaptive (ISA). One newly visible item, service ID 1488, produced an ISA playback error. |

ID 1488 was absent from the earlier 1,510-film snapshot. The tester could not find it on the website. The cause of the playback error remains unknown. The import does not probe stream availability. There is no evidence here to identify a specific codec, publication state or server fault.

**Still open on device.** Cancellation and manual resume passed offline tests only. This earlier report did not cover favorites or watched flags.

### Earlier builds

The ten-movie build installed on Kodi 22. The first attempt failed during sign-in. After the login fix the user confirmed family selection, native import, artwork, cast and detailed cards. Eight of ten movies started via the native player, including three of five with UHD. The two failures had UHD options. A 5120 kbps global limit did not help. On one tested title program 1 was SD HEVC, 2/3 were 720p AVC/HEVC, 4/5 were 1080p AVC/HEVC and 6/7 were UHD AVC/HEVC. Program 0 did not start. Do not infer universal numbering from this observation.

With ISA installed and enabled, Ask quality offered a stream picker. One previously failing movie started promptly at HEVC 720p and at the top quality. Adaptive began at 720p and moved to UHD. The native Select Program menu disappeared. Full ten-film ISA coverage and the original cause of the failures remain unverified.

The earlier catalog-only build imported 1,510 movies in 104 seconds. The add-on database grew from 0.50 to 0.97 MiB. Posters and grouping worked. Newly imported movies lacked plots and cast, and sets lacked artwork. Starting a movie did not update its library card. The tester could not access **Refresh**.

## Full-catalog acceptance on Kodi 22

1. Use a clean test library and fresh add-on data. Confirm the profile and record **Add-on status**. Keep input credentials and personal information out of test reports.
2. Run **Sync all movies to the library**. Cancel after a few successful downloads. Run sync again. Check that the counter covers only the remaining detail requests and the initial scan starts only after preparation. Compare the sync results with the timestamped summary in **Add-on status**. Repeat without changes and expect zero changes and three API requests with a valid session. Time download and scan separately. Inspect one movie with and without UHD and check status after the scanner stops.
3. Start a movie, stop after several minutes, add a favorite and mark another watched locally. Sync again within an hour. Confirm stable counts, local favorites, watch status, positions and Recently added dates. Try a language change separately. The add-on must not send personal marks or positions.
4. On the next manual refresh, check for new entries and the new fetch timestamp. Absent IDs stay in Kodi. Check continued library browsing during a network outage. Avoid deliberately triggering server rate limits.
5. Check Adaptive, Ask quality and Kodi native on the same movies. Compare startup time, resolution, codec, seek, audio, subtitles and resume. Check one resolution cap. A global ISA limit may be stricter.
6. Verify playback is blocked if the service profile changes elsewhere. Reconfirm the intended selection. In a separate test library verify a different viewer has independent history. A mixed library must refuse sync when automatic version grouping is enabled.

## Metadata acceptance

Use synthetic responses for failure cases in the [manual import](metadata.md#manual-import-sequence). Test display and playback in an isolated Kodi library.

1. Check newly imported movies. Verify English title, Russian plot, original title, cast and genres. Include a missing translation, HTML entities, an empty cast and a runtime in hours and minutes.
2. Cancel after a successful detail, then resume manually. Confirm completed IDs and valid empty fields cause no repeat calls. Exercise a mismatched ID, a profile change and HTTP 429. Check the request budget and confirm no stream URL or playback position enters the cache.
3. Refresh the catalog and reorder films. Verify the richer fields, HTTPS poster and stable URLs survive. Compare the same square cover in Poster and Wall. Check the first film's poster on a new set. Leave existing artwork and mixed sets untouched.
4. On repeat sync compare existing movie IDs, URLs, play counts, resume points, favorites, date added, versions and manual art. Check for duplicates and unrelated changes. No legacy-card repair is expected.

## Safe diagnostics

- **Sign-in.** Save settings and select the family profile. A login refusal shows HTTP 401, HTTP 403 or `ok=0`. Unexpected payloads show a safe field label. Check the device clock and subscription for `till`. Wait out the displayed pause before retrying.
- **Import.** The `[Soap4.me Movies] sync` line gives retained entries queued, pre-scan Kodi count, actual API request count and milliseconds through queue submission. `listing ms` measures the local listing callback. Neither number measures the completed Kodi scan. Use the status dialog after the scanner stops.
- **Playback.** Compare `api=family` and `api=description` duration against `handoff` and `player=started`, `av`, `error` or `observation-ended`. The handoff flags describe the requested player path. An observer timeout does not prove a player failure.

Share only sanitized measurements or the first error dialog. Omit profile names, detailed Kodi logs, links, credentials, cookies, tokens, headers and playlists. Other components log independently.
