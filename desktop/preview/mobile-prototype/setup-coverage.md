# Setup and Settings coverage

The second pass adds 129 portrait examples in 43 groups. The screen picker shows
alternate states independently. The same screens use the iPhone and Android shells.
Each starting point below is a preview hash.

| Renderer surface                    | Starting points                                                                        | What to inspect                                                                                                                                                    |
| ----------------------------------- | -------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Access, first launch and onboarding | `#signedout`, `#cfg-cloud`, `#cfg-install`, `#ai`, `#welcome`, `#cfg-grants`           | Browser return, expired session, checkout pending, Mac and PC setup help, subscription, API or local model, Google and Microsoft, skipped and restored permissions |
| Account                             | `#account`, `#cfg-profile`, `#cfg-signout`, `#cfg-sessions`                            | Name, appearance, alerts, device and shared-key sign-out, separate subscription account, account deletion handoff                                                  |
| Auto-review                         | `#rules`, `#cfg-reach`, `#cfg-rule`                                                    | Thirty-day results, mandatory reviews, rules, texting, app grants, files and repository selection                                                                  |
| What Atlas brings                   | `#brings`, `#cfg-hours`, `#cfg-watch`, `#cfg-learned`, `#cfg-hooks`                    | Cadence, cap, watch list, learned preferences, decision filter, automatic, relay, direct HTTPS and polling delivery                                                |
| Billing                             | `#billing`, `#cfg-billing`, `#cfg-card`, `#cfg-cancel`                                 | Team and individual plans, payment due, invoices, cancellation and resuming renewal                                                                                |
| Invite                              | `#refer`, `#cfg-invite`                                                                | Unavailable, sample QR, share options and joined list                                                                                                              |
| Models                              | `#cfg-overview`, `#cfg-apis`, `#cfg-model-error`                                       | Language, speech, audio understanding, images, video, decisions, embeddings, default and custom models, keys, downloads, usage, subagents and background tasks     |
| Coding                              | `#coding`, `#cfg-run`, `#cfg-harness`                                                  | Cloud and local defaults, Commands requirement, add and remove harness                                                                                             |
| Skills                              | `#skills`, `#cfg-skills`, `#cfg-import-skill`                                          | Filter, empty results, inspect, enable, import and remove personal skills                                                                                          |
| Search                              | `#websearch`, `#cfg-search`                                                            | Browser availability, provider setup, test, replace and remove key                                                                                                 |
| Safety and spend                    | `#safety`, `#cfg-stop`, `#cfg-limits`                                                  | Active, stopped, resume, rolling cap validation                                                                                                                    |
| Vault                               | `#vault`, `#cfg-key-status`, `#cfg-details`, `#cfg-secrets`, `#cfg-csv`, `#cfg-backup` | Key status, search, login and 2FA, password generation, contacts, command secrets, deletion, CSV review, encrypted backup and restore                              |
| Privacy                             | `#privacy`, `#cfg-export`, `#cfg-forget`, `#cfg-interrupted`                           | Export, deletion scope, success and interrupted deletion                                                                                                           |
| Where Atlas runs                    | `#where`, `#cfg-hosts`, `#connect`, `#cfg-code`                                        | Cloud, saved computers, switch confirmation, code and connection failure                                                                                           |
| Permissions                         | `#permissions`, `#cfg-mac`, `#cfg-pc`, `#cfg-glances`                                  | Phone prompts, missing computer grants, Glances exclusions and history                                                                                             |
| Voice and keys                      | `#cfg-keys`, `#cfg-audio-input`                                                        | Shortcut conflicts, capsule and login behavior, sounds, dictation and meeting microphone fallback order                                                            |
| Updates                             | `#cfg-updates`, `#cfg-update-failed`                                                   | Phone store handoff, stable and nightly Mac builds, restart and retry                                                                                              |
| Tell us                             | `#feedback`, `#cfg-feedback`                                                           | Feedback, optional diagnostics and sent state                                                                                                                      |

## Boundaries

The audit followed the renderer's access, first-launch, onboarding, where-atlas-runs
and settings directories. Computer setup, system permissions, desktop shortcuts,
microphones and releases stay on the device that owns them. The phone shows status
and handoff guidance. Provider forms illustrate each input pattern with representative
models. Additional providers, versions, installer errors, loading messages, toasts
and every combination of options do not each have a separate frame.

OS permission prompts, store pages, browser authentication, checkout and file
pickers belong to their hosts. The preview represents their entry or return points.
Card fields are a visual example of the hosted form. All accounts, prices, keys,
activity and links are sample data. The invite QR encodes a reserved example domain.
