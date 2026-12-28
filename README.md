# Soap4.me Movies

Import the Soap4.me movie catalog into Kodi 22 and play movies from the regular **Movies** library. Kodi handles search, filters, sorting, collections, favorites, watch history and resume points.

**0.1.0** · `plugin.video.soap4.me.movies` · [MIT](LICENSE)

**Tested on Google TV with Kodi 22.** The library reached 1,512 of 1,512 catalog entries. The add-on database used 7.32 MiB, excluding Kodi's own databases and artwork. A later manual sync added new movies to **Recently added** and preserved playback progress. See [device results and limitations](docs/testing.md#reported-on-google-tv).

## Install or update

1. Use Kodi 22 RC2 or later with `VideoLibrary.SetSourceContent` and **Local information only** (`metadata.local`) enabled. Early Piers builds may lack the method.
2. Run `python3 build.py` in the project root. Copy `dist/plugin.video.soap4.me.movies-0.1.0.zip` to the device.
3. In Kodi choose **Add-ons → Install from zip file**. Select the built ZIP. If Kodi requires unknown sources, restore the previous setting after installation.
4. For HLS playback install and enable **InputStream Adaptive 22** from the Kodi repository. The add-on uses the native player when ISA is unavailable.

To update the full metadata build, install the ZIP over the existing add-on and keep its data. The first write upgrades the local database automatically. If an earlier build left an unfinished import, the next sync fetches the catalog again and restarts only the unpublished work. Published films and their URLs stay in place. Uninstalling alone may leave add-on data or library entries. Deleting the add-on database breaks the link to those existing entries and discards saved progress. The add-on never clears a library.

## Use

1. Enter your Soap4.me login and password in the add-on settings. Select **Select family profile**, then your profile or **No profile**. This action saves the settings. Changing the selection can change the active profile on the service.
2. Choose **Movie title language** (English by default). Plots prefer Russian, with English as fallback. Select **Sync all movies to the library**. The first download takes at least 25 minutes for 1,510 new films, plus network time and the Kodi scan. Cancel to pause and select sync again to resume. Keep Kodi running while downloading. After the scan notification, wait for the Kodi scanner to finish.
3. Open **Movies → Titles**. New entries appear in Kodi's **Recently added** according to their local import date. Repeating the sync keeps the same URLs and leaves missing films in the library.
4. Open **Settings → Add-on status** inside the add-on to see the last confirmed profile, current catalog count, imported count for this source, local database size and last successful catalog fetch in local time. No Soap4.me requests are made for this dialog.

Manual sync reuses the catalog for an hour. It requests details only for new movies and unfinished downloads. You can rebuild an empty library from the same add-on cache without re-downloading completed descriptions. Playback requests a fresh stream. The add-on never stores stream links or server resume points.

Sync checks the family profile before and after fetching the catalog. If the second check fails, the new list is discarded. After downloading descriptions, sync checks the family profile again before showing the new cards to Kodi. If the check times out, run sync again to verify and reuse the saved work. If the profile changed, restore it and run sync again. Only descriptions from the last unconfirmed interval need downloading again.

**One viewer per library.** Use a separate Kodi profile with separate media information and add-on settings for another viewer. Changing the add-on login blocks playback and status for the old account. Its movies and cached cards remain visible in that Kodi profile.

If unrelated movies already exist, turn off **Group the different versions of videos** in Kodi's library settings until the import finishes. This prevents accidental merging with other copies. The add-on never changes this setting.

## Limitations

- Sync runs on demand. A new title may take up to an hour to appear in the cached catalog. Run sync again after the cache expires.
- The add-on retains films that disappear from the catalog. A card can remain visible even if the stream is unavailable. The status counts can diverge.
- Existing cards from the catalog-only trial keep their original metadata. For a fresh import use an empty test library with its own add-on data. Avoid deleting a working library.
- Watched status, resume points and favorites stay in Kodi. There is no history sync with Soap4.me.

## Playback

- **Adaptive** is the default for `.m3u8` links. Choose Auto, 720p, 1080p or 2160p under **Maximum resolution**. ISA may select a lower quality and adapt while playing.
- **Ask quality** lets ISA offer a choice of playable variants before playback.
- **Kodi native** uses the built-in player without requesting ISA.

Playback settings apply per movie launch. The add-on leaves global player settings unchanged. For startup failures see [safe diagnostics](docs/testing.md#safe-diagnostics).

## Documentation

[Movie metadata and artwork](docs/metadata.md) · [API and request counts](docs/api.md) · [Architecture](docs/architecture.md) · [Test plan and measurements](docs/testing.md) · [Roadmap](docs/roadmap.md) · [Contributor guidance](AGENTS.md) · [Independent review brief](docs/review.md)
