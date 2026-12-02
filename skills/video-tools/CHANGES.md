# What changed from the captured text

The text is the 'video-tools' skill of Grok Bot's marketplace template video-editor, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "With the Remotion plugin connected, follow its skills for compositions, captions, and rendering." — Atlas has no Remotion connector or plugin skills.

## Replaced

- "Everything lives in /workspace/video-editor: projects/<video> for working copies, assets for the video assets folder when it is kept on my computer, and tools for installs." → "Everything lives in a `video-editor/` folder in the Project selected for this work (project_list): projects/<video> for working copies, assets for the video assets folder when it is kept on the cloud computer, and tools for installs. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.
- "- Their computer: ListMachines, then CopyToBox each raw file, one file per call. If local access is off or a file is too big to copy," → "- Their Mac: CopyToCloudComputer (with the Mac's machineId) each raw file, one file per call (up to 100 MB). If the Mac can't be reached or a file is too big to copy," — CopyToCloudComputer (with the Mac's machineId) is Atlas's copy from the user's Mac to the cloud computer.
- "- Google Drive: download_file from the link, or the Google Drive connector." → "- Google Drive: DownloadFile with the Drive file (up to 100 MB)." — CopyToCloudComputer puts a connected drive's file on the cloud computer.
- "ffmpeg and ffprobe come with my computer." → "ffmpeg and ffprobe come with the cloud computer." — Atlas edits on the cloud computer, where provisioning installs FFmpeg.
- "Install anything outside /workspace/video-editor or with sudo." → "Install anything outside the `video-editor/` folder or with sudo." — The folder is the Project's video-editor/ folder, as above.

## Can't-do lines added

- Atlas can't do this step yet: video ingest

## Frontmatter

- `name` is video-tools, Atlas's name for the template's 'video-tools'.
- `description` is the template's own description of the skill.
