# Movie metadata and artwork

**Decision.** Use Soap4.me for movie data and artwork. The primary library experience is English titles with Russian plots. Use the first film's poster when creating a set. Kodi displays the library and caches images. Keep the local metadata loader, without TMDb, external scraping or title matching.

## Why the fast import lacked plots

On Kodi 22 on Google TV, the library went from 10 to 1,510 imported films in 104 seconds. The add-on database grew from 0.50 to 0.97 MiB. That measurement excludes Kodi's video database and image cache. Movies had posters and grouped into sets. New cards lacked plots and cast, and sets lacked posters.

One catalog response contained image **addresses** for every film. Kodi can fetch those images separately as needed. The catalog contained no plot, cast, director, writer or genre fields. The initial ten-film trial fetched individual descriptions. The earlier catalog-only sync made zero description requests. See [current request counts](api.md#requests-per-action).

Playback already needs a fresh description. [The add-on cache](../movies/storage.py) gains missing static fields from that response. Kodi keeps its own copy of an imported card. Starting and stopping a film left the library card unchanged, and the tester had no **Information → Refresh** button. A normal scan skips known paths. See [the scan and refresh paths](architecture.md#a-native-source-for-kodi-22).

## Evidence and field mapping

We compared a user-supplied snapshot of GET `/movies/` (1,510 unique IDs, 1,242,077 bytes) with ten GET `/movies/description/{id}/` responses (37,646 bytes combined). All ten IDs matched. Selection included sparse entries, franchises and UHD films. Counts out of ten describe only this sample. The observations complement the [client references](api.md#fields-and-limits-of-evidence). Raw payloads stay outside the repository.

Each list entry had 24 top-level keys and each detail had 38. They shared 23 keys. The following tables cover all 39 distinct keys. The last column describes the mapping and fields intentionally left unused.

### Shared fields and the catalog flag

| Fields | Observation | Use |
| --- | --- | --- |
| `id` | Unique across the catalog | Keep the stable Soap4.me ID and plugin URL within the verified source. |
| `title`, `title_original`, `title_ru` | First two present throughout, different on 166 films. Russian title present on 1,509. | Keep all three. Use only a supplied original for Kodi's original title. |
| `year`, `runtime` | 1,510 years, 1,499 durations. Values include `2ч 23м` and an unusually short `10м` for *Despicable Me* (2010). | Parse hours and minutes into seconds (8,580 for the first example). Leave missing values unset. Avoid guessing corrections. |
| `countries`, `content_rating` | 1,509 and 203 populated. Countries include `US`, `us`, `США`, `UK`, `GB` and `US. AU`. | Normalize known variants conservatively. Preserve unknown text and supplied age labels. |
| `imdb_rating`, `imdb_votes`, `kinopoisk_rating`, `kinopoisk_votes`, `soap_rating`, `soap_votes` | 1,498, 1,404 and 1,460 positive ratings respectively. Some zero scores have votes. | Keep each positive score with its own source and vote count. |
| `covers`, `franchise` | Both cover sizes on every film. 597 films have a franchise. | See [artwork](#artwork-and-sets). |
| `interests` | 1,500 populated. In 6 of 10 pairs these labels extend beyond the genres. | Treat as tags. Take genres from details. |
| `qualities`, `4k` (catalog only) | All 103 UHD entries have `"1"` and the others have `"0"`. | Preserve the flag when merging details. The player selects a stream. |
| `subs` | True throughout this snapshot. | No inference about languages, track count or downloads. |
| `likes`, `liked`, `watched`, `user_rating` | Popularity and viewer-specific fields. | Keep outside static metadata. Use explicit `liked` and optional `watched` flags for [one-way import](architecture.md#viewer-import-and-categories). Ignore popularity and user ratings. |

### Detail-only fields

| Fields | Observation | Use |
| --- | --- | --- |
| `description_ru`, `description` | 10 Russian and 10 English plots. | Retain both and select independently of the title. |
| `actors`, `directors`, `writers`, `genres` | Nonempty on 8, 9, 8 and 10 films. 160 cast entries, up to 96 per film. Actor objects contain `name` and `url_name`. | Use supplied names in order. Accept empty lists. No roles or headshots observed. |
| `imdb_id`, `kinopoisk_id` | Both populated on all ten. IMDb includes `tt`. No TMDb ID observed. | Preserve string IDs including leading zeros as secondary identifiers. No external lookup. |
| `companies` | Nine nonempty lists. Some names resemble people. | Verify semantics before mapping to studios. |
| `release_date`, `spoken_languages` | Both null throughout. | Leave unset. |
| `budget`, `gross_worldwide` | Five and six populated respectively. | Omit for now. |
| `start_from`, `stream_url` | Playback state and a fresh HLS URL. | Never persist or log either value. Resolve the stream again at playback. |

### Language selection

Use the first nonblank value in each row. Language selection must leave the movie ID and URL unchanged.

| Target | Preference order |
| --- | --- |
| **English title (default)** | `title` → `title_original` → `title_ru` |
| Russian title | `title_ru` → `title` → `title_original` |
| **Russian plot (default)** | `description_ru` → `description` |
| English plot if requested later | `description` → `description_ru` |

The [normalizer](../movies/catalog.py) stores both languages separately. After merging catalog, detail or playback data, it derives the displayed plot from the Russian text first. An English-only update therefore preserves an existing Russian plot. Older cache entries keep their saved plot. There is no separate plot setting. It decodes HTML entities once on input. Nine movies had entities in a title and five sampled English plots had them.

## Artwork and sets

The apparent difference between list and detail covers was the scheme. For both `covers.small` and `covers.big` on all ten movies, the host and path matched exactly across endpoints. The list supplied HTTP and details supplied HTTPS. The four examples for *10,000 BC* (ID 817) show the same composition at **100 × 100** and **600 × 600** pixels. This confirms two square sizes for that movie. We found no dedicated portrait or set image in these responses.

Kodi 22 Estuary's [Poster](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/addons/skin.estuary/xml/View_51_Poster.xml#L47-L54) and [Wall](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/addons/skin.estuary/xml/View_500_Wall.xml#L25-L38) views share a [portrait poster control with scale enabled](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/addons/skin.estuary/xml/View_54_InfoWall.xml#L279-L301). Kodi [scales to fill](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/xbmc/guilib/GUITexture.cpp#L460-L498) and [clips the overflow](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/xbmc/guilib/GUITexture.cpp#L225-L232). A square image loses its left and right edges in this layout. The exact TV view remains unknown.

[The adapter](../movies/library.py) uses the large image for both poster and thumbnail, falling back to small. It retains both supplied sizes and prefers HTTPS for the same host and path across refreshes. Kodi handles cropping.

The 597 franchise members span 173 names, of which 169 have multiple films. For a new set take the first usable poster by release year, with unknown years last and numeric movie ID breaking ties. Pass the same URL on every member as `set.poster` so scan order does not matter. Skip this artwork in mixed libraries, for known sets or if set ownership cannot be checked. No separate set edits or extra Soap4.me requests are needed.

Kodi's [plugin loader](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/xbmc/video/tags/VideoTagLoaderPlugin.cpp#L19-L31) reads item art. The [scanner](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/xbmc/video/VideoInfoScanner.cpp#L2342-L2361) can filter remote set art when explicitly configured. Kodi [stores set-prefixed art on the collection](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/xbmc/video/VideoDatabase.cpp#L2540-L2555). The [Google TV test](testing.md#reported-on-google-tv) confirmed that new sets showed the first film’s poster.

## Manual import sequence

1. Check the source and viewer. Fetch a fresh list and confirm the viewer again before saving it or requesting details. Retain all known films and their stable URLs. A new card already carrying a plot and cast, director and genre lists needs no detail call.
2. Stage complete cards and changes alongside new sparse films. Download details sequentially with a one-second pause before each request. Require a matching ID and recognizable fields. Keep only static metadata. Commit after each success, even with empty optional fields.
3. Recheck the family profile every ten minutes during downloads and once more after successfully fetching details. A detected mismatch invalidates downloads since the last matching check. Pause on cancellation, profile uncertainty, expired credentials, rate limits or other failures. HTTP 404 leaves that film pending while the others proceed. Resume manually. See [request counts](api.md#requests-per-action).
4. Check for shutdown, publish prepared cards together and check again before asking Kodi to scan only this source. Scans, browsing and startup never initiate description downloads. The previous scan remains usable during a download.

### Existing library cards

The full metadata test used a fresh import. Repeated sync keeps movie identities, updates service tags and optional watched marks, and applies explicit title-language changes. Rebuilding an empty library with this build's completed cache reuses the saved descriptions.

Updating legacy cards in place is deferred. Kodi's [SetMovieDetails](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/xbmc/interfaces/json-rpc/schema/methods.json#L4357-L4575) accepts plot but lacks a cast parameter. The [refresh job](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/xbmc/video/jobs/VideoLibraryRefreshingJob.cpp#L679-L748) can delete and recreate records. The add-on does not invoke that job or edit Kodi's database.
