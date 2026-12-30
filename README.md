# Soap4.me Movies

Import the Soap4.me movie catalog into Kodi 22 and play movies from the regular **Movies** library. Kodi handles search, filters, sorting, collections, favorites, watch history and resume points.

[**Stable 0.2.0**](https://github.com/choupacca/soap4me-movies/releases/tag/v0.2.0) · `plugin.video.soap4.me.movies` · [MIT](LICENSE)

**Tested on a Sony XR-55X90K with Google TV and Kodi 22.** The original catalog build imported all 1,512 movies in the test catalog. The add-on database used 7.32 MiB, excluding Kodi's own databases and artwork. A later manual sync added new movies to **Recently added** and preserved playback progress. See [device results and limitations](docs/testing.md#reported-on-google-tv).

Version 0.2.0 adds **Soap4.me Favorites** and **Soap4.me Watchlist** to Movies, optional watched import and a summary after each successful sync.

## Install or update

1. Use Kodi 22 RC2 or later with `VideoLibrary.SetSourceContent` and **Local information only** (`metadata.local`) enabled. Early Piers builds may lack the method.
2. Download [plugin.video.soap4.me.movies-0.2.0.zip](https://github.com/choupacca/soap4me-movies/releases/download/v0.2.0/plugin.video.soap4.me.movies-0.2.0.zip) to the device. To build it yourself, run `python3 build.py` in the project root and use the ZIP in `dist/`.
3. In Kodi choose **Add-ons → Install from zip file**. Select the built ZIP. If Kodi requires unknown sources, restore the previous setting after installation.
4. For HLS playback install and enable **InputStream Adaptive 22** from the Kodi repository. The add-on uses the native player when ISA is unavailable.

To upgrade from 0.1.0 or a 0.2.0 beta, install the ZIP over the existing add-on. Keep the same profile, library and add-on data. The first write upgrades the local database automatically. If an earlier build left an unfinished import, the next sync fetches the catalog again and restarts only the unpublished work. Published films and their URLs stay in place. Uninstalling alone may leave add-on data or library entries. Deleting the add-on database breaks the link to those existing entries and discards saved progress. The add-on never clears a library.

## Use

1. Enter your Soap4.me login and password in the add-on settings. Select **Select family profile**, then your profile or **No profile**. This action saves the settings. Changing the selection can change the active profile on the service.
2. Choose **Movie title language** (English by default). Plots prefer Russian, with English as fallback. Select **Sync all movies to the library**. The first download takes at least 25 minutes for 1,510 new films, plus network time and the Kodi scan. Cancel to pause and select sync again to resume. Keep Kodi running while downloading. After the scan notification, wait for the Kodi scanner to finish.
3. Open **Movies → Titles**. New entries appear in Kodi's **Recently added** according to their local import date. Repeating the sync keeps the same URLs and leaves missing films in the library.
4. Open **Settings → Add-on status** inside the add-on to see the last confirmed profile, current catalog count, imported count for this source, local database size and last successful catalog fetch in local time. It also shows the last sync results and their local time. Opening status makes no Soap4.me requests.

Each manual sync fetches a fresh catalog, including viewer flags. With a valid session and no new films, this costs three API requests. It requests details only for new movies and unfinished downloads. The download counter tracks the detail requests still needed at the start of this run. Changes supplied by the catalog itself do not count. You can rebuild an empty library from the same add-on cache without re-downloading completed descriptions. Playback requests a fresh stream. The add-on never stores stream links or server resume points.

Sync checks the family profile before and after fetching the catalog. If the second check fails, the new list is discarded. After downloading descriptions, sync checks the family profile again before showing the new cards to Kodi. If the check times out, run sync again to verify and reuse the saved work. If the profile changed, restore it and run sync again. Only descriptions from the last unconfirmed interval need downloading again.

**Sync results.** After manual sync, a short dialog shows new and updated movie cards in the add-on cache, additions (+) and removals (−) in Soap4.me Favorites, watched marks imported into Kodi and the number of Soap4.me API requests. A skipped movie (HTTP 404) is listed separately. Kodi may still be scanning. Check **Add-on status** for the current number of imported movies. A cancelled sync, a failed run or a scan using stale data leaves the previous report in place. If Kodi finishes scanning with marks still pending, the add-on keeps the previous report and asks you to sync again.

**One viewer per library.** Use a separate Kodi profile with separate media information and add-on settings for another viewer. Changing the add-on login blocks playback and status for the old account. Its movies and cached cards remain visible in that Kodi profile.

If unrelated movies already exist, turn off **Group the different versions of videos** in Kodi's library settings until the import finishes. This prevents accidental merging with other copies. The add-on never changes this setting.

## Soap4.me favorites and watched movies

Install over the previous ZIP and keep the existing library and add-on data. Select **Sync all movies to the library**. In Estuary, highlight **Movies** on the home screen and move right into **Categories**. Pressing OK directly on Movies can open Titles instead. If Kodi still shows the old menu, restart it once.

- **Soap4.me Favorites** includes movies marked as favorites on the service. Add or remove them there and run sync again. Kodi's own **Favourites** stays manual.
- **Soap4.me Watchlist** shows those favorites whose Kodi play count is zero. A completed viewing removes the movie from this category while keeping it in Favorites. In-progress movies remain eligible.
- To include earlier Soap4.me viewings, enable **Import watched marks** in the add-on settings and sync. This is off by default because Kodi can use today's date for imported viewings with no known date. The add-on only promotes zero to one, skips in-progress titles and never clears local history. A manual Kodi unwatch survives repeated imports of the same server mark.

Category creation defaults to on. **Remove Soap4.me categories and disable creation** removes the two unmodified menu entries. It leaves tags, history and the profile's copy of the stock menus intact. Existing custom files take precedence. See [viewer import and menu details](docs/architecture.md#viewer-import-and-categories).

## Limitations

- Changes on the service appear on the next successful manual sync. Leave Kodi running through the scan. If interrupted, sync again to apply missing marks.
- The add-on retains films that disappear from the catalog. A card can remain visible even if the stream is unavailable. The status counts can diverge.
- Existing cards from the catalog-only trial keep their original metadata. For a fresh import use an empty test library with its own add-on data. Avoid deleting a working library.
- No favorites, history or resume positions are uploaded. Server resume positions are ignored. On Google TV, beta 1 passed checks for both categories, favorite changes and local resume points. On the same TV, beta 2 imported 457 watched marks. A repeat imported zero, and a manual unwatch survived another sync.

## Playback

- **Adaptive** is the default for `.m3u8` links. Choose Auto, 720p, 1080p or 2160p under **Maximum resolution**. ISA may select a lower quality and adapt while playing.
- **Ask quality** lets ISA offer a choice of playable variants before playback.
- **Kodi native** uses the built-in player without requesting ISA.

Playback settings apply per movie launch. The add-on leaves global player settings unchanged. For startup failures see [safe diagnostics](docs/testing.md#safe-diagnostics).

## Documentation

[Movie metadata and artwork](docs/metadata.md) · [API and request counts](docs/api.md) · [Architecture](docs/architecture.md) · [Test plan and measurements](docs/testing.md) · [Roadmap](docs/roadmap.md) · [Contributor guidance](AGENTS.md) · [Independent review brief](docs/review.md)
