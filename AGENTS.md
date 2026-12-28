# Soap4.me Movies

- Keep the project original and MIT-licensed. Study API contracts without copying third-party code, tests or assets.
- KISS and YAGNI. Preserve working scenarios. Support movies only on Kodi 22+. Use the native library and manual full-catalog sync. Keep existing plugin URLs stable.
- Minimize Soap4.me load. Cache the catalog for at least one hour. Fetch missing movie details sequentially only during explicit manual sync. Save progress and respect cancellation. No polling, launch retries or invented API parameters.
- Keep watch history, resume points and favorites local. Never store stream URLs or log response bodies, credentials, cookies, tokens or URLs. Verify TLS and respect Retry-After.
- Isolate profiles. Do not edit Kodi databases, unrelated records or global settings. No global library scan, cleanup or automatic publication.
- Write documentation, code comments and commit messages in English. Maintain English and Russian UI translations. Document request counts, evidence and limitations.
- Test offline with `python3 -m unittest discover -s tests -v`, `python3 build.py` and `git diff --check`. Never contact the live service in automated tests.
