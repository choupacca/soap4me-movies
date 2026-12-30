# Roadmap

## Movies 0.1.0 — catalog and playback

On Kodi 22 the Google TV library reached 1,512 of 1,512 catalog entries. The tester confirmed plots, cast, first-film set posters, incremental additions, Recently added and preservation of playback progress. See [device results](testing.md#reported-on-google-tv) and the [review brief](review.md).

- Check cancellation and manual resume during a future device import.
- Track the isolated ISA error for ID 1488. Keep unavailable films in the library. Avoid automatic stream probes or retries.

## PR #2 — one-way viewer import

With watched import off, both categories appeared on Google TV. Sync picked up favorites added and removed on the website and preserved resume points. Watchlist used Kodi play counts. Kodi Favourites stays manual.

With watched import enabled, beta 2 imported 457 marks on the same TV. Repeating the sync imported zero and a manual unwatch persisted. Kodi displayed the import date.

Remaining device checks cover the corrected download counter, agreement between both summary displays, a newly scanned favorite and recovery after an interrupted import or partial scan.

## Next project — optional two-way sync

Use a separate branch and PR. Research the service contract for watched marks and resume positions before implementing writes. Decide how to handle existing history, direction of changes, conflicts between devices and explicit consent. Require fresh profile verification before writes and test with fixtures first. Limit requests and avoid replaying the entire history after a failure.

Local changes stay in Kodi. The current build never uploads personal state.

## Deferred ideas

- Scheduled catalog updates, metadata corrections on existing cards and handling withdrawn titles.
- Multiple viewers on one device, cache backup and restore, and subtitle service integration.
- Distribution through a Kodi repository with add-on updates. No release automation is part of this PR.

Keep manual sync and a single adaptive stream per film. Revisit pagination, incremental server feeds or video versions only if the service exposes them.
