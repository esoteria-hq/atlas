---
name: file-hosting
description: "When the user wants a file shared, a download link made, something too big to email sent, or a file put in Drive, Dropbox, OneDrive or Box for other people to open, read this before you upload it or change who can open it."
---

# File Hosting

## Choose where the file goes

- Work out who needs the file, for how long and whether they will edit it. If only the user needs it, the file in the chat is enough (`PublishFile` and a `MEDIA:` line); `SearchPublishedFiles` finds it later, and `CopyFromCloudComputer` (with the Mac's machineId) puts it on their Mac.

- Use the service and account the user named or already approved, and do not suggest alternatives to a firm choice.

Atlas can't do this step yet: short-lived public links
- For a quick public link with no service chosen, use Atlas's built-in storage. Its link opens for anyone who has it and lasts up to 48 hours. Ask for less with `--ttl-hours` when something will fetch the file once, and remove a link early with `remote-storage delete-file --url URL` (missing).

- When the file must last longer, reach only named people or be edited together, recommend a storage account the user has, such as Google Drive, Dropbox, Box or OneDrive, and ask before uploading.

Atlas can't do this step yet: public pages
- To publish a page or app you built, share the artifact instead, as `~/docs/artifacts.md` (missing) describes.

## Keep files away from risky hosts

- Never pick an anonymous file host such as catbox.moe, litterbox or transfer.sh yourself, and never try another host after one refuses.

- Choose established services with clear ownership, privacy terms and access controls. A sensitive file needs a destination fit for that data, shared only with the intended people.

## When the user has no account

- An established transfer service such as SwissTransfer sends a file without registration. Check its current size limit, expiry and verification steps before relying on it.

- Keep the sender's needs apart from the recipient's. Recipients can often open Dropbox, Google Drive or OneDrive links without an account, but the sender still needs one to upload.

- A temporary transfer does not meet a request for lasting storage. Say when a link will stop working.

## Match access to the audience

- Keep a stored copy private unless the user wants it shared. Share with named people directly, give edit rights only when asked, and check what the destination folder already shares.

- Sharing is an access change: share a Drive or OneDrive file through `RunGoogleMethod` or `RunMicrosoftMethod`, or on a website through a computerUse Subagent, whose sharing click waits on its card in the chat: tell the user it's there. Saving the file with `UploadFile` keeps it private.

- Anyone can forward a link that opens for anyone. Say so, and set an expiry or password when the service supports one.

- Clarify the audience before changing access when the choice would expose the file. Never make a file public just to get past an access error.

## Upload, verify and hand over

- Confirm the file, version and destination. Check the size against the service's limits, keep the original, and replace an existing remote file only when that is the request. Put several files in one folder or archive with clear names.

- Wait for the upload to finish, then check the remote name, size and location. Open a preview or a downloaded copy when conversion could have changed the content.

- After a timeout, look for the uploaded file before trying again. When you cannot tell whether it arrived, do not retry.

- Use the link the service returns, never one you built. Check its permissions, and open it as the recipient would when you can, because the owner's view does not prove others can open it.

- Return the link with who can open it and when it expires. If the upload or the check failed, keep the file and say what remains.

## Available connectors

- Google Drive (the `using-google` skill) for lasting storage and sharing with named people or by link.

- Dropbox (the `using-dropbox` skill) for files stored there.

Atlas can't do this step yet: Dropbox shared links and file requests
- Dropbox shared links, and file requests that collect files from other people.

- OneDrive (the `using-microsoft` skill) for the user's Microsoft storage, or their organization's OneDrive for work files: `UploadFile` to store, sharing through `RunMicrosoftMethod`.

- Box (the `using-box` skill (missing)) for shared links and collaborator invitations in a personal or company Box.

- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills.

- If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

## Websites

- Use a computerUse Subagent through Task for a service without a connector, and grant it only the file being shared. Bring the file to the cloud computer first with `CopyToCloudComputer` (its `from`, or the Mac's file with its machineId) or `DownloadFile` (a drive's, an email's or Slack's). Tell it the audience and expiry the user chose, and have it return the share link and its access setting.

- [SwissTransfer](https://www.swisstransfer.com/) for a large one-time transfer without registration, run by Infomaniak in Switzerland.

- [WeTransfer](https://wetransfer.com/) for one-time transfers, subject to its current account and plan rules.

- [Proton Drive](https://drive.proton.me/) for end-to-end encrypted storage when privacy matters most.

- [iCloud Drive](https://www.icloud.com/iclouddrive/) for users who keep their files with Apple.

## Alternatives for better results

- For a small file going to one person, attaching it to the email or message is often simpler than a link.

- For ongoing work, share one folder rather than many separate links, so everyone sees the same latest copy.

- For a sensitive file, prefer access for named people with an expiry over a link that anyone could forward.
