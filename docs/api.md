# Soap4.me API and request budget

The client uses `https://api.soap4.me/v2`. We found no public guarantee of response formats, quotas or mirror compatibility. The implementation uses the [prior API notes](https://github.com/choupacca/Kodi/blob/b87746657e98f497d02d209f2d019812b726fbda/docs/api.md), [cache research](https://github.com/choupacca/Kodi/blob/b87746657e98f497d02d209f2d019812b726fbda/docs/api-cache.md) and [open questions](https://github.com/choupacca/Kodi/blob/b87746657e98f497d02d209f2d019812b726fbda/docs/roadmap.md) as evidence. Tests use synthetic responses only.

## Device observations

On Google TV the original project could load profiles, movies and posters. Some films with UHD variants failed to start. On Kodi 22 the first Movies ZIP reported an ambiguous sign-in error. An offline test reproduced a rejection of JSON `true` with a token. The next ZIP accepted that flag and supplied a Kodi User-Agent. The user confirmed login and a ten-film import with metadata. We do not know which change resolved login on the device. The later full metadata build reached 1,512 catalog and library entries. See the [device report](testing.md#reported-on-google-tv) for incremental sync, playback and the unresolved ISA error.

## Requests implemented

| Method | When | Response checks |
| --- | --- | --- |
| POST `/auth/` | No reusable session. Form fields `login` and `password` | Success flag, nonempty string `token` and optional Unix time `till` |
| GET `/family/` | Profile selection, switch confirmation, manual sync and playback | `family` array with positive `fid` values, `selected` containing a known ID or explicit `null` |
| POST `/family/set/{fid}/` | User selects an existing profile. Form field `fid` | Success followed by matching GET |
| POST `/family/unset` | User selects No profile. Empty form and no trailing slash | Success followed by `selected: null` |
| GET `/movies/` | Manual sync with missing or expired catalog | Array with at least one usable movie. A positive ID and a title are required. Confirm the same profile before saving the list |
| GET `/movies/description/{id}/` | New movie during manual sync, or playback | Import requires the requested ID and recognized detail fields. Playback requires a fresh `stream_url` and checks the ID if supplied. |

Forms use `application/x-www-form-urlencoded`. The client identifies Kodi, its own add-on ID and version in User-Agent, following the [earlier Kodi client](https://github.com/choupacca/Kodi/blob/b87746657e98f497d02d209f2d019812b726fbda/addon.py#L586-L591) and [soap4me-proxy](https://github.com/eschava/soap4me-proxy/blob/dadcffc8199b138dd7aa30f088c5b0775c364a2a/service.py#L347-L355). Server enforcement is unknown. The success checks accept `1`, `"1"` and `true`, consistent with [Kodi](https://github.com/choupacca/Kodi/blob/b87746657e98f497d02d209f2d019812b726fbda/addon.py#L843-L857) and [Soap4Samsung](https://github.com/xmatic-squad/soap4samsung/blob/0421e3e60523040cfa05558fc09804ea48a14e51/app/api.js#L347-L354). The [original Kodi plugin](https://github.com/Soap4me/Kodi/blob/571d6125a1a7473427f223de77c7efa08d378a1a/addon.py#L369-L415) documents token and cookie handling. The [earlier movie implementation](https://github.com/choupacca/Kodi/blob/cf89370e796d43a59341d873535d980748408940/addon.py#L1071-L1298) uses the description endpoint for playback.

The client sends `X-API-TOKEN` and matching cookies after login. It skips a separate auth check. If `till` is unavailable, the local lifetime is one day. HTTP 401 on a session invalidates it. A later manual action can log in. HTTP 403 on another operation leaves the session intact. Rejected or malformed login responses and expired access impose a 60-second pause for the same login. HTTP 429 pauses requests across logins in the current Kodi profile using Retry-After in seconds or HTTP-date format, with a 60-second fallback. Standard TLS verification, a 12-second socket timeout and disabled redirects apply to API calls. Requests are never automatically repeated.

## Fields and limits of evidence

The [movie metadata study](metadata.md) compares 1,510 catalog entries with ten matching detail responses and maps all 39 observed fields. Only the detail responses supplied plots and cast. See the [manual import sequence](metadata.md#manual-import-sequence) for caching and recovery.

- [Samsung family operations](https://github.com/xmatic-squad/soap4samsung/blob/0421e3e60523040cfa05558fc09804ea48a14e51/app/api.js#L410-L440) illustrate `{"family":[{"fid":"7","name":"Home"}],"selected":{"fid":7}}`. An empty list with explicit `selected: null` is valid. Missing selection, unknown IDs and network errors do not establish an empty profile.
- [English](https://github.com/a-ignatov-parc/tvos-soap4.me/blob/9e870b0b08a643a324ed7cdc13da415871ca4516/src/localization/en.js#L225-L226) and [Russian](https://github.com/a-ignatov-parc/tvos-soap4.me/blob/9e870b0b08a643a324ed7cdc13da415871ca4516/src/localization/ru.js#L220-L221) tvOS localizations use `title` and `title_ru`. English preference falls back to `title_original` then `title_ru`. Russian falls back to `title` then `title_original`. Original language may vary. Only an actual original is passed as original title.
- [tvOS requests](https://github.com/a-ignatov-parc/tvos-soap4.me/blob/9e870b0b08a643a324ed7cdc13da415871ca4516/src/request/soap.js#L499-L514), [cast and ratings](https://github.com/a-ignatov-parc/tvos-soap4.me/blob/9e870b0b08a643a324ed7cdc13da415871ca4516/src/routes/movie.js#L327-L409), [playback](https://github.com/a-ignatov-parc/tvos-soap4.me/blob/9e870b0b08a643a324ed7cdc13da415871ca4516/src/routes/movie.js#L570-L581) and the [Samsung catalog](https://github.com/xmatic-squad/soap4samsung/blob/0421e3e60523040cfa05558fc09804ea48a14e51/app/catalog.js#L32-L139) illustrate fields on related hosts. The client retains `year`, `description_ru` or `description`, `covers.big` or `small` without query or fragment, `genres`, `countries`, `actors`, `directors`, `runtime`, `franchise`, and ratings with votes for IMDb, Kinopoisk and Soap. Numeric runtime is interpreted as seconds and colon notation as hours and minutes with optional seconds. The captured catalog uses Russian hour and minute labels such as `2ч 23м`.
- [Samsung's HLS workflow](https://github.com/xmatic-squad/soap4samsung/blob/0421e3e60523040cfa05558fc09804ea48a14e51/docs/API.md#L319-L361) uses website access and AVPlay. Kodi receives a single stream URL. A `4k` flag and known `qualities` labels are hints. Stable program numbers, direct URLs per quality, server pagination and incremental updates remain unconfirmed. No HTML scraping, manifest rewriting or speculative parameters are used.

## Requests per action

With a valid session, N counts new or pending detail requests. V counts periodic profile checks during downloads, at ten-minute intervals. F is one final profile check if at least one detail succeeded in this run, otherwise zero. These totals assume sync runs to completion. Add one POST when login is needed. The counts exclude Kodi artwork retrieval, ISA manifests and media traffic.

| Action | API calls |
| --- | ---: |
| Open the add-on, read status, browse Kodi, scan the committed snapshot, check existence or refresh a card | 0 |
| Confirm current profile / switch to another | 1 / 3 |
| First sync or refresh after one hour | 3 + N + V + F (profile, catalog, profile, details and rechecks) |
| Repeat within the hour with a verified catalog | 1 + N + V + F |
| Start a movie | 2 (family and description) |
| Pause, seek, stop, mark watched or add to favorites | 0 |

For 1,510 successful detail requests the initial sync costs 1,514 + V calls. A catalog refresh with five new descriptions and no periodic check costs nine calls. A clean install adds two calls for sign-in and current profile selection, or four when switching. Once complete, a repeat with no changes costs one call within the hour or three after expiry. The one-second pause before each detail is a conservative client choice. Service limits are unknown.

The client checks the viewer again after every successful catalog fetch, including lists with complete cards. A mismatch or failed check discards that response without advancing the cache timestamp. The next manual sync fetches a fresh list. Upgrading an interrupted older import or expanding the ten-film trial also requires a fresh list once. A completed metadata import with a valid cache keeps its normal one-hour interval.

A failed final check after downloading descriptions stops publication. A timeout leaves the saved downloads pending verification at the next manual sync. A confirmed mismatch discards the downloads since the last matching check. The checks cannot detect a change from A to B and back to A entirely between two observations. Whether the service varies catalog membership or static metadata by viewer remains unknown.

An import checks static fields and discards any stream URL. A later playback request resolves a new URL. A successful import cannot guarantee playback. HTTP 404 on an individual detail request during sync defers that film until the next manual sync. Other detail errors stop the operation. Completion markers survive a restart and an expired catalog. A rate limit prevents further requests until the recorded deadline.
