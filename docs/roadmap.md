# Roadmap

## Movies 0.1.0 — catalog and playback

On Kodi 22 the Google TV library reached 1,512 of 1,512 catalog entries. The tester confirmed plots, cast, first-film set posters, incremental additions, Recently added and preservation of playback progress. See [device results](testing.md#reported-on-google-tv) and the [review brief](review.md).

- Check cancellation and manual resume during a future device import. Verify favorites and watched flags separately when convenient.
- Track the isolated ISA error for ID 1488. Keep unavailable films in the library. Avoid automatic stream probes or retries.

## PR #2 — one-way viewer import

Refresh the list on every manual sync. Import service favorites, optional watched marks and two Soap4.me movie categories. Verify category visibility, existing records, newly scanned records and manual unwatches on Google TV. Keep Kodi Favourites manual.

## Next project — optional two-way sync

Use a separate branch and PR. Research the service contract for watched marks and resume positions before implementing writes. Decide how to handle existing history, direction of changes, conflicts between devices and explicit consent. Require fresh profile verification before writes and test with fixtures first. Limit requests and avoid replaying the entire history after a failure.

Local changes stay in Kodi. The current build never uploads personal state.

## Deferred ideas

- Scheduled catalog updates, metadata corrections on existing cards and handling withdrawn titles.
- Multiple viewers on one device, cache backup and restore, and subtitle service integration.
- Distribution through a Kodi repository with add-on updates. No release automation is part of this PR.

Keep manual sync and a single adaptive stream per film. Revisit pagination, incremental server feeds or video versions only if the service exposes them.
