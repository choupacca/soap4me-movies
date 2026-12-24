# Movie metadata and artwork

**Decision.** Use Soap4.me for movie data and artwork. The primary library experience is English titles with Russian plots. Use the first film's poster for a set that has no artwork. Kodi displays the library and caches images. Keep the local metadata loader, without TMDb, external scraping or title matching.

## Why the fast import lacked plots

On Kodi 22 on Google TV, the library went from 10 to 1,510 imported films in 104 seconds. The add-on database grew from 0.50 to 0.97 MiB. That measurement excludes Kodi's video database and image cache. Movies had posters and grouped into sets. New cards lacked plots and cast, and sets lacked posters.

One catalog response contained image **addresses** for every film. Kodi can fetch those images separately as needed. The catalog contained no plot, cast, director, writer or genre fields. The initial ten-film trial fetched individual descriptions. The full-catalog sync makes zero description requests. See [current request counts](api.md#requests-per-action).

Playback already needs a fresh description. [The add-on cache](../movies/storage.py) gains missing static fields from that response. Kodi keeps its own copy of an imported card. Starting and stopping a film left the library card unchanged, and the tester had no **Information → Refresh** button. A normal scan skips known paths. See [the scan and refresh paths](architecture.md#a-native-source-for-kodi-22).

## Evidence and field mapping

We compared a user-supplied snapshot of GET `/movies/` (1,510 unique IDs, 1,242,077 bytes) with ten GET `/movies/description/{id}/` responses (37,646 bytes combined). All ten IDs matched. Selection included sparse entries, franchises and UHD films. Counts out of ten describe only this sample. The observations complement the [client references](api.md#fields-and-limits-of-evidence). Raw payloads stay outside the repository.

Each list entry had 24 top-level keys and each detail had 38. They shared 23 keys. The following tables cover all 39 distinct keys. The last column describes the intended mapping, including work still to do.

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
| `likes`, `liked`, `watched`, `user_rating` | Popularity and viewer-specific fields. | Exclude from static metadata. Kodi owns local play counts, favorites and resume points. |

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

The [current normalizer](../movies/catalog.py) already selects a Russian-first plot but retains only that one text. Keeping both would allow local reselection without another API request. Decode HTML entities once on input. Nine movies had entities in a title and five sampled English plots had them.

## Artwork and sets

The apparent difference between list and detail covers was the scheme. For both `covers.small` and `covers.big` on all ten movies, the host and path matched exactly across endpoints. The list supplied HTTP and details supplied HTTPS. The four examples for *10,000 BC* (ID 817) show the same composition at **100 × 100** and **600 × 600** pixels. This confirms two square sizes for that movie. We found no dedicated portrait or set image in these responses.

Kodi 22 Estuary's [Poster](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/addons/skin.estuary/xml/View_51_Poster.xml#L47-L54) and [Wall](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/addons/skin.estuary/xml/View_500_Wall.xml#L25-L38) views share a [portrait poster control with scale enabled](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/addons/skin.estuary/xml/View_54_InfoWall.xml#L279-L301). Kodi [scales to fill](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/xbmc/guilib/GUITexture.cpp#L460-L498) and [clips the overflow](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/xbmc/guilib/GUITexture.cpp#L225-L232). A square image loses its left and right edges in this layout. The exact TV view remains unknown.

Today [the adapter](../movies/library.py) uses the large image for both poster and thumbnail, falling back to small. An offline merge retained the earlier HTTP poster in all ten cases. Preserve both supplied sizes in future. Prefer a supplied HTTPS reference for the same host and path, including after a later catalog refresh. Leave cropping to Kodi. Check thumbnail quality on TV before changing the current mapping.

The 597 franchise members span 173 names, of which 169 have multiple films. Use the **first film by release year** as the poster source for an empty set. Proposed tie-breaker for the same year is the lowest numeric Soap4.me ID. Put unknown years last and skip unusable artwork. Reuse an existing poster URL without further API calls. Only fill missing art on sets verified to belong entirely to this source. Preserve existing artwork and skip mixed or uncertain sets. Kodi exposes an art parameter on [SetMovieSetDetails](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/xbmc/interfaces/json-rpc/schema/methods.json#L4576-L4606). Device testing is pending.

## Proposed import sequence

The current sync remains catalog-only. The steps below describe a future manual operation. Service rate limits and safe updates of existing Kodi cards still need validation.

1. Reuse the verified profile's catalog and cached details. Validate a small sample first. Never trigger a description download from browsing, scanning or Kodi startup.
2. Fetch missing details one at a time with progress and cancellation. Persist only approved static fields plus a completion marker per successful ID. An empty cast can be valid. A failed or mismatched response stays pending. Reuse valid playback details. Resume from saved progress on the next explicit run.
3. Stop on profile uncertainty, expired credentials or rate limits. Respect Retry-After. Avoid background retries. Preserve earlier details, HTTPS artwork and retained films across catalog updates.
4. Supply complete local tags on first import. For existing entries test a few verified movies in an isolated library before wider use. Kodi's [SetMovieDetails](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/xbmc/interfaces/json-rpc/schema/methods.json#L4357-L4575) accepts plot but lacks a cast parameter. The [refresh job](https://github.com/xbmc/xbmc/blob/6f3170b16c97ed2c5c25a515206b203ae2ad5c79/xbmc/video/jobs/VideoLibraryRefreshingJob.cpp#L679-L748) can delete and recreate records. Verify [library preservation](testing.md#metadata-acceptance) before relying on it. Never edit Kodi's database directly.

With a valid session, one profile check and N missing descriptions, a combined run would cost **2 + N** API calls with a catalog fetch or **1 + N** with a fresh catalog. At N = 1,510 that is 1,512 calls with a catalog fetch. Add any login or further profile checks separately. Image and media requests are outside these counts. No safe request cadence or full-detail import time has been measured.
