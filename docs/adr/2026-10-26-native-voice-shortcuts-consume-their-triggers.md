# Native voice shortcuts consume their triggers

Modifier-only, sided-modifier and mouse bindings cannot be expressed as Electron system
accelerators. The native helpers therefore recognize those gestures and consume configured
keyboard and mouse trigger events, retaining the matching release across modifier releases,
pauses and rebinds. This also lets Windows use physical scan codes. Modifier flags and fn pass
through to preserve normal modifier behavior; the existing macOS globe-key setting still controls
its emoji action. Ordinary chords keep Electron registration for reservation and fallback when
the helper is unavailable. Native-only bindings have no such fallback and report that limitation.

Microphone preferences use exact OS device names because the capsule's browser device IDs and the
native meeting recorder's IDs are different namespaces. Each opening scans again, and names that
match multiple devices are skipped. This trades a simple shared preference for inability to
select between identically named devices, which Settings states explicitly. Settings never
rewrites preferences after an unknown scan. A browser may briefly request microphone permission
before labels become available; that probe is stopped without forwarding its audio.

Regular key chords retain their validated legacy `{code,keycode,modifiers}` shape on disk and IPC;
`kind` remains optional for that variant so existing defaults and saved choices keep working.
The new modifier-only and mouse variants require explicit discriminants.
