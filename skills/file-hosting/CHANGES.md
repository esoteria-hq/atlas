# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "On a confidential VM, Muse cannot make a public link. Explain that, and let the user decide whether a copy may leave the VM." — Atlas runs on no confidential VM.
- ", or is larger than 1.5 GiB" — In SKILL.md: Muse's built-in storage limit, meaningless for Atlas (audit-muse file-hosting 2).

## Renamed beyond single names

- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill", marked (missing) where Atlas doesn't bundle that skill (spec, Copying rules).
- "as `~/docs/files-and-library.md` explains" became "as `~/docs/files-and-library.md` (missing) explains". Muse's manual was never captured, so it is marked missing.
- "remove a link early with `/opt/hatch/bin/remote-storage delete-file --url URL`." became "remove a link early with `remote-storage delete-file --url URL` (missing).". Muse's storage helper is a never-captured binary under /opt/hatch/bin, so its path is dropped and it is marked missing.
- "share the artifact instead, as `~/docs/artifacts.md` describes." became "share the artifact instead, as `~/docs/artifacts.md` (missing) describes.". Muse's manual was never captured, so it is marked missing.

## Can't-do lines added

- Atlas can't do this step yet: short-lived public links
- Atlas can't do this step yet: public pages (SKILL.md)
- Atlas can't do this step yet: Dropbox shared links and file requests (SKILL.md)

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.
- "Sharing is an access change: share a Drive or OneDrive file through `RunGoogleMethod` or `RunMicrosoftMethod`, or on a website through a computerUse Subagent, whose sharing click waits on its card in the chat: tell the user it's there. Saving the file with `UploadFile` keeps it private." — In SKILL.md: Names Atlas's sharing tools; under the developer's approvals decision the line describes the tools rather than a card rule (audit-muse file-hosting 4).
- "Bring the file to the cloud computer first with `CopyToCloudComputer` (its `from`, or the Mac's file with its machineId) or `DownloadFile` (a drive's, an email's or Slack's)." — In SKILL.md: AttachFileToElement takes only files on the cloud computer (audit-muse file-hosting 7).

## Replaced

- "the chat file link or the Library download is enough, as `~/docs/files-and-library.md` (missing) explains." → "the file in the chat is enough (`PublishFile` and a `MEDIA:` line); `SearchPublishedFiles` finds it later, and `CopyFromCloudComputer` (with the Mac's machineId) puts it on their Mac." — In SKILL.md: Atlas's own file delivery is known (prompt_text.py CHAT_FILE_CARDS; SearchPublishedFiles) (audit-muse file-hosting 1).
- "- Dropbox (the `using-dropbox` skill) for shared links, and for file requests that collect files from other people." → "- Dropbox (the `using-dropbox` skill) for files stored there. Atlas can't do this step yet: Dropbox shared links and file requests - Dropbox shared links, and file requests that collect files from other people." — In SKILL.md: Atlas's Dropbox connection never creates shared links or file requests (audit-muse file-hosting 5).
- "- [OneDrive](https://onedrive.live.com/) for the user's Microsoft storage, or their organization's OneDrive for work files." → "- OneDrive (the `using-microsoft` skill) for the user's Microsoft storage, or their organization's OneDrive for work files: `UploadFile` to store, sharing through `RunMicrosoftMethod`." — In SKILL.md: UploadFile stores a file in OneDrive and RunMicrosoftMethod shares one, so it is a connector, not a website (audit-muse file-hosting 6).
- "Atlas can't do this step yet: short-lived public links - Start with Atlas's built-in storage. When its limits do not fit, an established transfer service" → "- An established transfer service" — In SKILL.md: The mark covered the SwissTransfer route, which Atlas can take in the browser; Atlas has no built-in storage to start with (audit-muse file-hosting 8).
- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — In SKILL.md: Atlas can't set up or build a connector from the chat; an app is connected on the Connectors page (AskToConnect) and a hosted MCP server is added there under Custom MCP connections (audit-muse X1).

## Replaced

- "Put a file where the right people can open it and return a safe link, with or without a storage account." → "When the user wants a file shared, a download link made, something too big to email sent, or a file put in Drive, Dropbox, OneDrive or Box for other people to open, read this before you upload it or change who can open it." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
- The sharing line Atlas added said the reader shares on a website "with `ProposeElementClick`". Only the computerUse Subagent holds that tool, so the line says the Subagent's sharing click waits on its card in the chat.
