# A packaged Mac app updates the local engine it installed

The desktop and engine share an API contract. Each desktop release therefore
pins both to the same version. On first install and on an engine update, the
packaged app asks its installer for the exact commit its build was made from, the
one `atlas-release.json` names (amended 2026-12-06: it asked for the tag
`refs/tags/desktop-v<version>` before, and a tag can be moved to other code).

At launch, the app checks the engine version for the loopback installation it
manages. When that engine is older, the app waits for active device work to
finish before running the installer again. A successful update retains the
profile and records the completed version. A commit that can't be fetched leaves the existing
checkout in place so the user can retry. Hosted connections and manually
managed engines keep their own update process.

Amended 2026-12-10: once a desktop release is downloaded, verified, and waiting
to restart (`ready`), the app prewarms its target commit in the background
(`--prewarm`), fetching the commit and warming package caches without stopping
the running engine. On the next launch, the app runs a non-blocking two-phase
`--update` that keeps the existing engine serving until the brief checkout and
restart swap, showing only a quiet rail card if the update lasts past two
seconds and an inline banner on failure.
