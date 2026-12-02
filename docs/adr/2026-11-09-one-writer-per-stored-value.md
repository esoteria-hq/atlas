# One writer per stored value

Status: accepted (2026-11-09).

Every value the desktop keeps across restarts has one owner module, which alone reads and writes
it; everything else uses that owner's hook and commands. `desktop/stored-values.json` lists each
key, where it is kept (localStorage, sessionStorage, IndexedDB, or one of main's files and
folders) and its owner. In the renderer the owners live in `store/`, except the page copy's shelf
(`api/page-copy-shelf.ts`, beside the reads it copies) and the website's `window.atlas`
(`web/bridge.ts`, which stands in for main there). Three checks hold it:

- The lint refuses `localStorage`, `sessionStorage` and `indexedDB` in shipped code outside the
  owners: as a bare name, as a property of any object however it was reached (`window`, an alias,
  a cast, `window.self`, `document.defaultView`, a bracketed name), and taken apart by name. Its
  message lists each owner with its keys and says where a new value goes.
- `desktop/tests/stored-values.test.ts` fails a key named in any shipped file but its owner's, two
  entries claiming one key, or one key falling inside another's family.
- The same test reads each owner's code, which the lint skips, and fails an owner that writes a
  key not listed as its own, or hands out the storage itself rather than using it.

Owners that keep a plain string share one helper, `store/kept.ts`, which only owners may import.

Before this, four views read and wrote localStorage themselves (Home's greeting, the rail's fold,
the dismissed banners, the routine setup draft), and the routine draft's key was built in the
view, so nothing stopped a second module writing the same key in another shape, or a caller
clearing someone else's key.

## Considered options

- **The lint alone.** It names the owners, but skips them, so an owner could write a key nobody
  listed. The test's reading of each owner closes that.
- **A single storage module every owner goes through.** It moves every value's shape into one
  file, which then knows every feature. An owner per value keeps a value's reading, writing and
  migration beside the feature that uses it.

## Consequences

- A new kept value adds an owner module and its entry in `stored-values.json`; the lint's message
  says so.
- A changed key or stored format is read from the old one once, with a test, so users keep what
  they had. The dismissed banners keep their older `put-away` keys for this reason.
- Main's lasting files and folders are listed for the same one-owner rule, checked by the test's
  "named by its owner alone"; its logs and crash dumps, which nothing reads back, are not.
