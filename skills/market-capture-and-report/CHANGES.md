# What changed from the captured text

The text is the 'capture-and-report' skill of Grok Bot's marketplace template market-researcher, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "The working root for everything this bot saves is `/workspace/marketing-research/`, with one folder per competitor and `_us/` for the user's own material." → "The working root for everything the market research skills save is `marketing-research/` in the Project selected for this work (project_list), with one folder per competitor and `_us/` for the user's own material. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — The template's working root was its bot's own folder, which every run shares; an Atlas task's folder is its own, so files that last live in a Project.
- "and the end of the setup first proof." → "and every strategy read the user asks for." — The setup first proof is the template's setup wizard, which isn't imported.
- "2. Count `<img>` and `<video>` elements and confirm each has a `data:` src and a non-zero natural width or duration." → "2. Count `<img>` and `<video>` elements in the file (terminal) and confirm each has a `data:` src; in the browser, confirm each image shows and each clip plays." — Reading an element's natural width needs a script run in the page, which Atlas doesn't run; the file and the rendered page show the same thing.
- "**Deliver**: attach the file in chat with one line," → "**Deliver**: attach the file in chat (PublishFile, then the file on a MEDIA: line) with one line," — Atlas attaches a file to its reply with PublishFile and a MEDIA: line.

## Added

- "Look at each composite before it goes out: a wrong date label or a crop that cuts off the change makes it wrong evidence." — The template's rule that every picture proves its finding needs the composite checked by eye.

## Can't-do lines added

None are left.

## Frontmatter

- `name` is market-capture-and-report, Atlas's name for the template's 'capture-and-report': the template's capture-and-report, named for the market research it captures, since evidence-media and html-report are other skills.
- `description` is the template's own description of the skill.

## Can't-do lines removed

- "looking at an image file" above "## Video, rare…": Atlas looks at a picture on the cloud computer with Read, and a frame pulled from a video with ffmpeg is such a picture (2026-11-03 verification, issue 72).
