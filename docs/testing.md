# Testing

## Offline checks

Run from the repository root with Python 3 and the standard library.

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q main.py movies tests build.py
python3 build.py
python3 -m zipfile -t dist/plugin.video.soap4.me.movies-0.1.0.zip
python3 -m tests.benchmark 10000
git diff --check
```

Tests invoke the plugin entry point with synthetic responses and a temporary SQLite database. Kodi APIs and JSON-RPC are simulated. The HTTPS handler is replaced, and socket connections and DNS are blocked in entry-point tests. Coverage includes old snapshot migration, duplicate IDs, missing movies, the one-hour boundary, stale reads, profile changes, password encoding, 401/403/429, offline status during scans, scoped library counts, playback modes, redaction and ZIP reproducibility. The 10,000-movie path test substitutes lightweight list items. No live Soap4.me traffic or actual Kodi scans take place.

## Synthetic load

The benchmark generates UTF-8 titles, a plot, ten actors, director, genres, poster URL and ratings for each film. With a confirmed session it times JSON decoding, normalization and storage, then iterates the cached rows. A warm run still checks the family profile using a fixture. The expired run simulates a fetch after one hour. All measurements below are from one development machine.

| Cards | JSON | SQLite | Cold prepare | Warm prepare | Expired prepare | Cold snapshot read |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 1.30 MiB | 1.34 MiB | 65 ms | 1 ms | 51 ms | 8 ms |
| 5,000 | 6.51 MiB | 6.61 MiB | 343 ms | 2 ms | 275 ms | 37 ms |
| 10,000 | 13.02 MiB | 13.20 MiB | 658 ms | 4 ms | 447 ms | 74 ms |

Each size used 2, 1 and 2 simulated requests respectively, with zero description calls. The benchmark excludes network time, artwork, Kodi list construction, JSON-RPC, actual media database writes and playback. It cannot predict total sync time on Google TV.

## Reported on Google TV

The ten-movie build installed on Kodi 22. The first attempt failed during sign-in. After the login fix the user confirmed family selection, native import, artwork, cast and detailed cards. Eight of ten movies started via the native player, including three of five with UHD. The two failures had UHD options. A 5120 kbps global limit did not help. On one tested title program 1 was SD HEVC, 2/3 were 720p AVC/HEVC, 4/5 were 1080p AVC/HEVC and 6/7 were UHD AVC/HEVC. Program 0 did not start. Do not infer universal numbering from this observation.

With ISA installed and enabled, Ask quality offered a stream picker. One previously failing movie started promptly at HEVC 720p and at the top quality. Adaptive began at 720p and moved to UHD. The native Select Program menu disappeared. Full ten-film ISA coverage and the original cause of the failures remain unverified.

The full-catalog build imported 1,510 movies in 104 seconds. The add-on database grew from 0.50 to 0.97 MiB. Posters and grouping worked. Newly imported movies lacked plots and cast, and sets lacked artwork. Starting a movie did not update its library card. The tester could not access **Refresh**.

## Full-catalog acceptance on Kodi 22

1. Use a dedicated test library. Upgrade over the original installation without deleting data. Check **Add-on status** before syncing. Record the profile, catalog and imported counts, database size and last update. Before the first new sync a legacy profile may show its ID.
2. Run **Sync all movies to the library** once. Time the interval from selection to Kodi finishing the scan. Check status again after completion. Compare the counts, verify the original URLs still work, and inspect one newly added movie with and without UHD. Check artwork, actors, genre, set, title, ratings and runtime. Check whether Refresh is available and record any differences after playback.
3. Start a movie, stop after several minutes, add a favorite and mark another watched locally. Sync again within an hour. Confirm stable counts, favorites, watch status, positions and Recently added dates. Try a language change separately. The add-on must not send personal marks or positions.
4. On the next manual refresh after one hour, check for new entries and the new fetch timestamp. Absent IDs stay in Kodi. Check continued library browsing during a network outage. Avoid deliberately triggering server rate limits.
5. Check Adaptive, Ask quality and Kodi native on the same movies. Compare startup time, resolution, codec, seek, audio, subtitles and resume. Check one resolution cap. A global ISA limit may be stricter.
6. Verify playback is blocked if the service profile changes elsewhere. Reconfirm the intended selection. In a separate test library verify a different viewer has independent history. A mixed library must refuse sync when automatic version grouping is enabled.

## Metadata acceptance

These checks apply to the [proposed import](metadata.md#proposed-import-sequence). Use synthetic responses offline and an isolated Kodi library for device checks.

1. Compare a new movie with a previously imported one. Verify English title, Russian plot, original title, cast and genres. Include a missing translation, HTML entities, an empty cast and a runtime in hours and minutes.
2. Cancel after a successful detail, then resume manually. Confirm completed IDs and valid empty fields cause no repeat calls. Exercise a mismatched ID, a profile change and HTTP 429. Check the request budget and confirm no stream URL or playback position enters the cache.
3. Refresh the catalog and reorder films. Verify the richer fields, HTTPS poster and stable URLs survive. Compare the same square cover in Poster and Wall. Check the first film's poster on an empty set. Leave existing artwork and mixed sets untouched.
4. For existing cards verify changes in Kodi itself, including cast. Compare movie IDs, URLs, play counts, resume points, favorites, date added, versions and manual art before and after. Check for duplicates and unrelated changes. Stop wider testing if local state is lost.

## Safe diagnostics

- **Sign-in.** Save settings and select the family profile. A login refusal shows HTTP 401, HTTP 403 or `ok=0`. Unexpected payloads show a safe field label. Check the device clock and subscription for `till`. Wait out the displayed pause before retrying.
- **Import.** The `[Soap4.me Movies] sync` line gives retained entries queued, pre-scan Kodi count, actual API request count and milliseconds through queue submission. `listing ms` measures the local listing callback. Neither number measures the completed Kodi scan. Use the status dialog after the scanner stops.
- **Playback.** Compare `api=family` and `api=description` duration against `handoff` and `player=started`, `av`, `error` or `observation-ended`. The handoff flags describe the requested player path. An observer timeout does not prove a player failure.

Share only sanitized measurements or the first error dialog. Omit profile names, detailed Kodi logs, links, credentials, cookies, tokens, headers and playlists. Other components log independently.
