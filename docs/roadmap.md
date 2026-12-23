# Roadmap

## Current trial

Measure manual full-catalog import on Google TV using [the device checklist](testing.md). Compare catalog coverage, Kodi's completed import count, database growth, scan duration and repeat imports. Check the two previous UHD failures in ISA modes. Keep a single viewer per library and leave disappeared movies in place.

## Next stage — watched status

Design opt-in synchronization of watched marks to avoid manual updates on the website. Start by confirming the API contract, the direction of changes, the treatment of pre-existing history and conflict behavior when two devices disagree. Require fresh profile verification before any write. Bound requests, handle failures without replaying the entire history and test with fixtures first.

This build keeps all personal history local. Resume positions, favorites and accounts with multiple viewers in the same Kodi library require separate decisions.

## After measurements

- Compare metadata available in the catalog with playback details. Decide whether specific missing fields warrant an explicit refresh operation. Avoid large description sweeps.
- Check automatic ISA installation from the official repository on a clean Google TV device before making it mandatory.
- Investigate catalog pagination or incremental updates only if supported by evidence. Keep sync manual.
- Consider Video Versions only if the service exposes distinct stable editions. No automatic cleanup or publication is planned.
