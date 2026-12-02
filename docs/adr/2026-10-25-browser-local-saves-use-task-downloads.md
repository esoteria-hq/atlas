# Browser local saves use task downloads

A live Excalidraw run drew the requested pipeline, but its native PNG save requested an
operating-system file picker. No usable dialog appeared on the task display; further save
attempts reported an already active picker, and no download receipt or file existed. The
service's checked download flow cannot account for arbitrary native filesystem handles.

Task Chrome disables Blink's local File System Access capability. Sites that progressively
enhance file saves select their ordinary download fallback, which writes the site's original
exported bytes into the task's downloads and produces the existing retained download receipts.
Origin-private storage remains enabled. Standard file inputs, scoped uploads, native desktop
apps and all existing browser input, download and task-authority checks remain available.

This deliberately does not provide native browser filesystem handles. A site requiring them
without a fallback must report that limitation rather than claim an export or replace it with
a screenshot. Browser startup is required for this capability change to apply.

The capability split is declared in Chromium's
[runtime features](https://raw.githubusercontent.com/chromium/chromium/main/third_party/blink/renderer/platform/runtime_enabled_features.json5).
Excalidraw's library uses progressive enhancement as described in
[Chrome's file-access guide](https://developer.chrome.com/docs/capabilities/browser-fs-access).
Acceptance requires a real website export and independent inspection of its bytes; the local
feature-detecting export fixture also verifies that origin-private storage remains available.
