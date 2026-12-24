# Roadmap

## Verified on Google TV

Manual sync reached 1,510 of 1,510 movies in 104 seconds. Posters and set grouping worked. The [metadata study](metadata.md) explains why new library cards lacked cast and plots and why playback alone did not update them. See [device results](testing.md#reported-on-google-tv) for playback coverage.

## Next stage — movie metadata

1. Use Soap4.me alone. Preserve English titles with Russian plots, both translations when available, stable IDs and original artwork. Fill empty set posters from the first film by release year.
2. Test complete first imports and updates of a few existing cards separately. Verify cast, set artwork and [preservation of local library data](testing.md#metadata-acceptance) on Kodi 22.
3. Measure a small manual download of missing details before considering a larger run. Validate cancellation, resume, request pacing and rate-limit handling. Keep routine sync catalog-only and browsing offline.

## Later — watched status

Design opt-in synchronization of watched marks to avoid manual updates on the website. Start by confirming the API contract, the direction of changes, the treatment of pre-existing history and conflict behavior when two devices disagree. Require fresh profile verification before any write. Bound requests, handle failures without replaying the entire history and test with fixtures first.

This build keeps all personal history local. Resume positions, favorites and accounts with multiple viewers in the same Kodi library require separate decisions.

## Other open questions

- Check automatic ISA installation from the official repository on a clean Google TV device before making it mandatory.
- Investigate catalog pagination or incremental updates only if supported by evidence. Keep sync manual.
- Consider Video Versions only if the service exposes distinct stable editions. No automatic cleanup or publication is planned.
