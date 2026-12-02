# Python engine, Electron desktop

The server engine (harness, worker, API) is Python so we can follow, and copy, Hermes Agent's
patterns directly. The app is Electron + React because Dictate and Compose must hear global
hotkeys and type into other apps, which a browser cannot do; small native helpers (Swift, C#) do
the OS-level parts. The app's TypeScript types are generated from the Python wire contract, so
the two languages share one source of truth.
