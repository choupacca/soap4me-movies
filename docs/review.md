# Independent review brief for Soap4.me Movies 0.1.0

Review [PR #1](https://github.com/choupacca/soap4me-movies/pull/1) in `choupacca/soap4me-movies`, branch `feature/kodi22-movies-mvp`, against `main`. Record the reviewed commit SHA. Review the entire diff, including the original implementation. Use a clean checkout and Python 3.

**Scope.** Assess correctness and regression risk for Kodi 22 RC2 or later. Use synthetic fixtures only. Do not contact Soap4.me, fetch posters or streams, request credentials, edit a real Kodi library, change the branch, merge or publish. Keep findings separate from feature requests. History sync and automated updates are out of scope.

## Reproduce

Run the [offline checks](testing.md#offline-checks), report the Python version and compare the ZIP contents with the runtime imports. Repeat the runtime tests against the extracted ZIP with the source checkout off the Python import path. Check English and Russian UI messages with real placeholders. Tests simulate Kodi and the network. The [device observations](testing.md#reported-on-google-tv) indicate what has actually been exercised on Google TV.

## Recheck after the second review

Create interrupted imports with `c9f056c` and `d4c80ad`. Include a ready description from a different viewer and a catalog title from a mismatched profile. Upgrade each database and confirm that only unpublished work restarts, the source URL survives and the next cancellation is resumable. Test a mismatch and a timeout immediately after fetching a new list. Check the timestamp, staged data, scanner visibility and requests after restoring the viewer.

## Recheck after the first review

Reproduce the original findings from `c9f056c` against the current head. Force a mismatch on the final profile check and on a periodic check. Restore the viewer and verify which descriptions are requested again. Compare with a timeout. Cancel a mixed catalog, resume after expiry with a missing IMDb ID and check Russian plots after English-only updates. Simulate shutdown during the last request and just before scan submission.

## Priority scenarios

1. **Viewer isolation.** Invoke `main.main(argv)` as Kodi would. Try a changed login, a remote family switch, failed switch confirmation, an old movie URL and a profile change during a long download. Check for cross-profile data, playback or changes to unrelated Kodi entries.
2. **Recovery and load.** Cancel after one saved card and after the final download. Resume before and after the one-hour boundary, with reordered, duplicated and withdrawn IDs. Interrupt a transaction, simulate a concurrent sync and verify that the scanner sees only published cards. Compare calls against the [API budget](api.md#requests-per-action). Exercise timeouts, mismatched IDs, empty credits, expired sessions, HTTP 401, 403, 404 and 429 with Retry-After.
3. **Library safety.** Check stable source URLs, existing movie identity, title-language changes, custom titles, mixed sets, manual art and Kodi scan cancellation. Confirm that sync never clears the library or writes history, favorites or dates. Inspect the first-film poster rule and metadata fallback against the [field mapping](metadata.md).
4. **Playback and privacy.** Verify that every play resolves a fresh stream, ISA settings apply per item and native fallback leaves global settings alone. Inspect the cache, logs, dialogs and package for leaked stream links, credentials, personal playback data or research captures. Account for the documented private session storage.
5. **Compatibility and packaging.** Check Kodi method names and JSON-RPC payloads against the [pinned source references](architecture.md). Verify repeatable packaging and the absence of diagnostic scripts, snapshots, databases and generated files.

## Deliverable

List findings by severity with file and line, minimal offline reproduction, expected and actual behavior, impact, and the smallest fix or regression test. Identify assumptions, tests run and remaining device-only checks. End with a recommendation on merge readiness. If no blockers are found, say so explicitly.
