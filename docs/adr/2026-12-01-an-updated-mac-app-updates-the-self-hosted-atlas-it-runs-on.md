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
