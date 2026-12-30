# Independent review brief for Soap4.me Movies 0.2.0~beta.2

Review [PR #2](https://github.com/choupacca/soap4me-movies/pull/2) in `choupacca/soap4me-movies`, branch `feature/movie-favorites-and-history`, against `main`. Record the reviewed commit SHA. For the focused re-review, compare the branch head with published beta 2 (`54966c4`). The version string is unchanged. Build the ZIP from the reviewed commit. Use a clean checkout and Python 3.

**Scope.** Assess correctness and regression risk for Kodi 22 RC2 or later. Use synthetic fixtures only. Do not contact Soap4.me, fetch posters or streams, request credentials, edit a real Kodi library, change the branch, merge or publish. Keep findings separate from feature requests. Outbound history sync and automated updates are out of scope.

## Reproduce

Run the [offline checks](testing.md#offline-checks), report the Python version and compare the ZIP contents with the runtime imports. Repeat the runtime tests against the extracted ZIP with the source checkout off the Python import path. Check English and Russian UI messages with real placeholders. Tests simulate Kodi and the network. The [device observations](testing.md#reported-on-google-tv) indicate what has actually been exercised on Google TV.

## Viewer import

Compare a verified list with an immediate refresh and a failed refresh. No movie writes may reach the service. Check both watched settings, malformed and absent flags, manual unwatches, positive play counts, partial viewings, deleted and re-created Kodi records, custom tags, mixed sources and local JSON-RPC failures. Verify that only owned tags are removed.

Test new movies awaiting asynchronous Kodi IDs, an interrupted scan and a late callback after another sync. Check category installation and removal on a stock tree, an existing custom menu, damaged input and a shared profile. Check the [documented Kodi date behavior](architecture.md#viewer-import-and-categories). Beta 2 device results cover optional watched import and manual unwatches.

## Focused recovery checks

1. Terminate the process after Kodi applies a tag and watched mark but before the reply. Manually unwatch, sync again and then remove the service favorite. Check that the unwatch and custom tags survive and the imported tag disappears. Compare a malformed reply with an explicit rejection. Try a replaced Kodi ID and a profile reset.
2. Signal scan completion with only one of two new favorites present. Verify that only the available movie changes, a warning appears and the previous successful summary remains. Add the second ID and sync again. Check for duplicate writes and extra service requests.

## Priority scenarios

1. **Viewer isolation.** Invoke `main.main(argv)` as Kodi would. Try a changed login, a remote family switch, failed switch confirmation, an old movie URL and a profile change during a long download. Check for cross-profile data, playback or changes to unrelated Kodi entries.
2. **Recovery and load.** Cancel after one saved card and after the final download. Resume immediately and later, with reordered, duplicated and withdrawn IDs. Interrupt a transaction, simulate a concurrent sync and verify that the scanner sees only published cards. Compare calls against the [API budget](api.md#requests-per-action). Exercise timeouts, mismatched IDs, empty credits, expired sessions, HTTP 401, 403, 404 and 429 with Retry-After.
3. **Library safety.** Check stable source URLs, existing movie identity, title-language changes, custom titles, mixed sets, manual art and Kodi scan cancellation. Confirm that sync never clears the library or uploads history or changes Kodi Favourites, resume points or addition dates. Inspect the first-film poster rule and metadata fallback against the [field mapping](metadata.md).
4. **Playback and privacy.** Verify that every play resolves a fresh stream, ISA settings apply per item and native fallback leaves global settings alone. Inspect the cache, logs, dialogs and package for leaked stream links, credentials, personal playback data or research captures. Account for the documented private session storage.
5. **Compatibility and packaging.** Check Kodi method names and JSON-RPC payloads against the [pinned source references](architecture.md). Verify repeatable packaging and the absence of diagnostic scripts, snapshots, databases and generated files.

## Deliverable

List findings by severity with file and line, minimal offline reproduction, expected and actual behavior, impact, and the smallest fix or regression test. Identify assumptions, tests run and remaining device-only checks. End with a recommendation on merge readiness. If no blockers are found, say so explicitly.
