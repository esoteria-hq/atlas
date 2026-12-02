# Compose keeps its context and destination

Compose captures the window alongside microphone opening and keeps that context for refinements and answers to questions, because capturing after speech could read a different app while retaining the original insertion destination. The native helper keeps an opaque identity for the captured app, window, field, tab, contents and selection, checks capture consistency, and validates that identity again before insertion or paste; the identity stays on the desktop and never goes to the model. Missing or changed identity falls back to copying, trading some automatic insertion in apps with incomplete Accessibility support for avoiding text in an unrelated destination; failed clipboard delivery keeps the words available in the capsule.

Read-only context has a separate native selection token. It validates the app, window, tab and
focused element for a delayed highlight read after the shortcut is released. It never grants
insertion permission; the writable target additionally requires unchanged field contents and
selection range. A canceled capture or delivery cannot initiate a later task or insertion.

Amended 2026-11-12 (FIX-SPEC-PILL-2 P-R203, law L6): a press never looks at a window on its
never-look list (`desktop/src/main/compose/never-look.ts`: password managers, authenticators,
sign-in pages, and every window of a browser Atlas cannot check for private mode). For such a
window only the app's name is kept and sent: no title, address, highlight, picture or target, and
the highlight is never read afterwards, whatever the helper returned.
