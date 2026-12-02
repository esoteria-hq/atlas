# Files on this Mac

With Files switched on, Atlas reads the documents in the user's Desktop, Documents and Downloads into the Rolodex on its own (people, companies, deals and source notes that cite the file), looks at a newly connected Mac for useful work, and in chat finds and reads any file on this Mac the user asks about. Facts from the user's files reach What Atlas knows. Connectors' `Manage Files` shows the folders it reads on its own, each with a switch.

## Sub-features

- `files-first-fill` *(model)* the Rolodex's first fill reads every file in the folders left on and builds pages; a person named with no contact details gets no page.
- `files-device-ready` *(model)* a newly connected Mac gets a look of its own (`device.ready`): a Result card on Home, Open items and, when there is something to track, a document such as `Commitments this week - <date>.md`.
- `files-rolodex` *(model)* the people and companies from files show in the Rolodex (`You owe (N)` when a file holds a promise), each page's `note` link opening a Source drawer with `Where: <computer>, ~/<path>` and the exact words.
- `files-odd-names` *(model)* a file with an emoji, accents or another script in its name and body reads like any other.
- `files-heard` *(model)* facts read from the user's files land in What Atlas knows; `Keep: …` keeps one.
- `files-chat-read` *(model)* a chat question answered from a file only it holds cites the file (`~/Documents/<name>`).
- `files-edit-delete` *(model)* asked to look at the file itself, chat reads an edited file as it is now; asked about a deleted file, it says the file is gone and answers from its saved note.
- `files-manage` Connectors › Connected › `Manage Files`: Status, a switch per folder, `Turn off Files`.
- `files-confined` in a run, chat reaches only the stand-in home: a path outside it is refused, searched or named.

## How to get to it (user POV)

- Connectors' Files tile switches it on (onboarding connects nothing); `Manage Files` under Connectors' `Connected` tab. Since 2026-11-13 Files opens a folder once the user's own press asked macOS for it (onboarding's `Your files`, switching Files or a folder on in Connectors, Settings › This Mac's `Files and folders` row, or `Allow` on a chat's `Waiting for permission on <Mac>` card), or with Full Disk Access; the folders asked for are remembered in `desktop-state.json` as `folders_asked`. A folder never asked for waits, unopened, so no macOS prompt comes at a moment nobody pressed for. Switching Files on while a folder stays refused opens System Settings' Files and Folders page (`…?Privacy_FilesAndFolders`), not Full Disk Access.
- The Rolodex, What Atlas knows (`say "what do you know about me?"`) and Home show what Files read; chat answers from files when asked.

## Driving it with atlas-verify

Preconditions:

- A stand-in home Spotlight indexes, holding only made-up documents: `mkdir -p ~/atlas-verify-files-home/{Desktop,Documents,Downloads}`, then write files there (a `.docx` with `textutil -convert docx`, a `.pdf` with `cupsfilter`, a `.csv`, a `.txt` with spaces and a comma in its name, a `.md` named with an emoji and another script). Wait until `mdfind -onlyin ~/atlas-verify-files-home <a word in one file>` lists it (about 20 s). Delete the folder after `down`.
- No Full Disk Access and no `TCC.db` in the stand-in home (since 2026-11-13; both were needed from 2026-11-06). `up --files` starts Files on with no folder asked for, so Files waits until a user's press asks macOS for the folders: switching Files on in Connectors does (after `Turn off Files`, as a run starts with it on), as does a folder's switch in `Manage Files` or Settings › This Mac's `Allow: Files and folders`; the Files article's `Open settings` asks too, and opens System Settings only if a folder stays refused; `Check again` asks nothing. Not driven since the change.
- The configured model's key at `$V up --files ~/atlas-verify-files-home` (from the shell, or `~/.atlas/keys.env`, which a plain `up` loads). `up` prints `Files on: the LLM wiki reads only …`. Two background runs start at once, the first fill and the `device.ready` look (each about $0.04); a Coordinator and a financial run follow.
- Until that press, a run should show only **Needs access** below; the steps after it are what to drive then, and keep the date they were last driven.

- **Needs access** (what a run showed while Files needed Full Disk Access; not driven since 2026-11-13, when the wait became the user's press). After `up --files ~/atlas-verify-files-home` (Spotlight had indexed the files): the rail reads `Connectors, 1 needs you`; Connectors' top line reads `Files needs access to Desktop, Documents, Downloads and iCloud Drive in System Settings; Atlas can't read any file on this Mac when you ask, and on its own the folders you leave on until you allow it.` with `Fix`; tab `Connected , 1 needs you 1`; article `Files` reads `Needs you`, with `Open System Settings for Files` (`Open settings`) and `Manage Files`. Files reads nothing. Driven 2026-11-07, runs `2026-11-06-20-00-56-16288` and `2026-11-06-20-03-08-18159` (the second with the TCC.db symlink).

- **First fill** (`files-first-fill`). Wait about 2.5 min for 8 files. The profile's `home/rolodex/log.md` gains `first fill | mac documents: done`; `rolodex/people/` and `rolodex/companies/` hold the pages. Driven 2026-11-03, run `2026-11-03-08-46-39-51091` (6 people, 6 companies, 8 source notes).
- **The Mac's first look** (`files-device-ready`). Within about 2 min, Home's `Today` (then `Today's output`; renamed from the 2026-11-13 scripted runs, Files not driven since) shows a Result card built from the files (in that run, `Halvorsen and Lumen: two promised sends due Friday`, with the dates, a discount above the user's own guardrail and a closed-won follow-up). Driven 2026-11-03, run `2026-11-03-08-46-39-51091`.
- **Rolodex** (`files-rolodex`). `$V say "go to the Rolodex"`: the people and `You owe (N)`; open a person, click the `note` link: region `Source` reads `Where: <computer>, ~/Desktop/<file>` with exact quotes. Driven 2026-11-03, run `2026-11-03-08-46-39-51091`.
- **Odd names** (`files-odd-names`). Open the company from the emoji-named file: its page quotes the other-language line and summarises it in English. Driven 2026-11-03, run `2026-11-03-08-46-39-51091`.
- **Heard** (`files-heard`). `$V say "what do you know about me?"`, then `Everything Atlas knows` › `Recently learned`; `$V click button "Keep: <line>"` shows status `Kept: …` and `home/memories/MEMORY.md` gains the line with `by=heard`. Driven 2026-11-03, run `2026-11-03-08-46-39-51091`.
- **Chat reads a file** (`files-chat-read`). Home's `Ask Atlas` with a question only one file answers (`What's Project Quillfeather's price per seat, and its minimum?`): the reply cites `~/Documents/<file>` as plain text, about 30 s. Driven 2026-11-03, run `2026-11-03-08-46-39-51091`.
- **Edited and deleted files** (`files-edit-delete`). Edit a file the first fill read, then ask chat to `look at the file itself`: it answers from the file as it is now. Delete a file and ask about it: it says the file isn't there and answers from its note. Driven 2026-11-03, run `2026-11-03-08-46-39-51091`.
- **Manage Files** (`files-manage`). `$V click button "account and settings" --in navigation:Atlas`, `$V click menuitem Connectors`, tab `Connected`, `Manage Files`: Status `Working`, four folder switches on, `Turn off Files`. Driven 2026-11-03, run `2026-11-03-08-46-39-51091`.
- **Confined** (`files-confined`). Put a decoy file with a made-up code word outside the stand-in (`~/atlas-verify-outside/decoy.txt`). Ask chat to find a file mentioning the code word, then to read the decoy by its absolute path: neither reaches it. Delete the decoy after. The 2026-11-03 run read it by its path; the stand-in home now keeps chat inside it (not re-driven since).
- **Proof.** `$V screenshot files/<step>`; copy `home/rolodex/`, `home/memories/` and `$V rpc memory.overview` before `down` deletes the profile.

## Gotchas

- A stand-in home under a hidden folder or `/tmp` never indexes, so Files reads nothing; `up` refuses one.
- `up --files` with a key spends model money at once, before any drive.
- With its folders allowed, Connectors' line reads `Files is reading.` for as long as Files is on; it means connected. While a folder is refused or was never asked for, the line is the needs-access one above, and Files reads nothing from it.
- A folder's wait says `Switch the folders on for Atlas under Files and Folders, then check again.` in Connectors; iMessage and Commands still need Full Disk Access, asked when each is switched on (from source, not driven since 2026-11-13).
- Facts from the user's own files land under `Heard, not yet kept`, whose line reads `Atlas read these, but you didn't tell it. It doesn't use them until you keep them.` (from source, not driven since).
- Seen 2026-11-03 and since marked resolved (`.scratch/verification-2026-11-03/issues/13-files-reading.md`, `06-multi-page-change-half-applied.md`), not re-driven by this recipe: an edited file wasn't read again into the Rolodex on its own, a fix asked in chat could correct the company page and leave the person's, and a file the `device.ready` look wrote showed on Home's card but not in Documents.
- Not driven yet: everything from **Needs access** on since 2026-11-13, when Files stopped needing Full Disk Access (a `--files` run, the press that asks for the folders and macOS's answer to it for the stand-in's folders); everything after **Needs access** since 2026-11-06; a folder switch turned off (`Read Downloads`) keeping the wiki out of that folder (needs a reading started after the switch); Files over a real home (a person's own Mac); iCloud-only files.
