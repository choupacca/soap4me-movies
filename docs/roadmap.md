# Roadmap

## Verified on Google TV

Manual sync reached 1,510 of 1,510 movies in 104 seconds. Posters and set grouping worked. The [metadata study](metadata.md) explains why new library cards lacked cast and plots and why playback alone did not update them. See [device results](testing.md#reported-on-google-tv) for playback coverage.

## Current trial — full metadata on first import

1. Start with a clean test library. Verify English titles, Russian plots, credits and first-film set artwork on Google TV using [the device checks](testing.md#metadata-acceptance).
2. Measure the download and Kodi scan separately. Check cancellation, manual resume and cache reuse on a second sync. Monitor service limits without deliberately causing errors.
3. Preserve existing cards. Defer in-place refresh of ratings, corrections and missing legacy data until there is a concrete need and a safe way to preserve local history, versions and artwork.

## Later — watched status

Design opt-in synchronization of watched marks to avoid manual updates on the website. Start by confirming the API contract, the direction of changes, the treatment of pre-existing history and conflict behavior when two devices disagree. Require fresh profile verification before any write. Bound requests, handle failures without replaying the entire history and test with fixtures first.

This build keeps all personal history local. Resume positions, favorites and accounts with multiple viewers in the same Kodi library require separate decisions.

## Other open questions

- Check automatic ISA installation from the official repository on a clean Google TV device before making it mandatory.
- Investigate catalog pagination or incremental updates only if supported by evidence. Keep sync manual.
- Consider Video Versions only if the service exposes distinct stable editions. No automatic cleanup or publication is planned.
