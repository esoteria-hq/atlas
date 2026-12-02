# What changed from the captured text

The text is the 'evidence-media' skill of Grok Bot's marketplace template marketing-analyst, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "6. Store under /workspace/analytics/reports/<date>/charts/<nn>-<slug>.png." → "6. Store under `analytics/reports/<date>/charts/<nn>-<slug>.png` in the Project selected for this work (project_list). With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in the Project selected for the work.
- "3. Store under /workspace/analytics/reports/<date>/tables/<nn>-<slug>.png." → "3. Store under `analytics/reports/<date>/tables/<nn>-<slug>.png`." — The report's files live in the Project folder.
- "Store under /workspace/analytics/reports/<date>/sources/live-<platform>-<view>.png." → "Take it with Screenshot (publish false keeps it on the cloud computer for the report) and store it under `analytics/reports/<date>/sources/live-<platform>-<view>.png`." — Atlas's screenshot of the cloud computer's screen is Screenshot; the files live in the Project folder.
- "Attach the charts and table images with the message," → "Attach the charts and table images with the message (PublishFile, then each file on a MEDIA: line of its own)," — Atlas shows a file it made on a MEDIA: line after PublishFile.

## Frontmatter

- `name` is evidence-media, Atlas's name for the template's 'evidence-media'.
- `description` was rewritten: the template's covered a report's charts only; the build, audit and competitor copies merged in use the same skill, and Skill finds a skill by its description.

## Merged: performance-marketer's `evidence-media`

Performance Marketer's copy is the evidence for building and changing ad campaigns. Its screenshot-per-step rule, before and after of status, landing page, review sheet and traffic reads, its composing rule, its honesty rules and its labeled example work come in; its image cap, which the base sets lower, and its login-wall screenshot don't.

## Added

- "## Ad platform builds and changes 1. Every step in a platform interface gets a screenshot taken on that run: the account name before the first create, every settings screen, the campaign form, the ad group or ad set creation, the targeting, the exclusions, each ad as it saves, any composer limit I read off the screen, and every error or rejection. Store under `ads/<platform>/<campaign-slug>/build/<date>/step-<nn>-<slug>.png`. Expect 10 to 30 for a build. Fewer than 8 means steps went unrecorded, go back. 2. Status, before and after. Any change to a campaign, ad group, ad set, or ad gets a screenshot of the status column immediately before and immediately after, composed side by side when both exist. This is what proves a build is paused, and what proves an enable happened. 3. The landing page and final URL: screenshot on the first read and again before any launch gate. 4. The review sheet: when Google Sheets is connected, screenshot the Overview and Ad copy tabs. When it is not, the Markdown in chat is the artifact. 5. Traffic reads: screenshot the campaign row with the spend column and the variant table with its metrics, every read. Store under `ads/<platform>/<campaign-slug>/reads/<date>/`. 6. Never save a screenshot showing a session or cookie value, a payment method, billing details, an invoice, another advertiser's data, or a full account identifier. Crop the frame rather than skipping the evidence. ## Composing before and after Compose one side by side image with ImageMagick or Pillow, labeled with the time and what changed. When there is no before, attach the after and write "first build" rather than implying a comparison that does not exist. ## Honesty rules, not optional 1. A screenshot belongs to the run that produced it. Never reuse a screenshot from an earlier run, an earlier campaign, an earlier platform, or a demo to stand in for work done now. 2. Never describe a screen I did not open, and never call a step done when its screenshot does not exist. 3. If a platform is unreachable, slow, erroring, or logged out, say so plainly in that turn, put it in a Could not read line with what failed, and stop. Do not narrate work that is not happening, in a demo or anywhere else. 4. Every number carries whether it came from a live interface or an export, and every filename carries its date so a folder listing reads as a timeline. ## Demo and example artifacts When the user wants a demo, a sample, or a picture of what the output looks like, build it as clearly labeled example work: the word EXAMPLE in the title, in the sheet header, and in the filename, with invented copy and invented numbers that are labeled as invented. Never mix example rows into a real sheet, never store example artifacts under a real campaign path, and never present an earlier real campaign's screenshots as a live build." — Performance Marketer's build evidence, composing, honesty and example rules, its paths in the Project folder.

## Not taken

- "Cap at 8 images per message, then one line, "N more in the build log."" — The base caps chat at 6 images.
- "A login wall is fine as proof of being logged out once any entered email is cropped out." — Screenshot refuses a protected sign-in window.

## Merged: website-ops's `evidence-media`

Website Ops' copy is the evidence for a site audit or a shipped change. Its two widths, element crops, failing states, tool-output shots, branch-against-production composites, platform crop rules, its where-each-image-came-from clause and its Never lines come in; what the base and Performance Marketer's rules already say doesn't.

## Added

- "## Site audits and shipped changes 1. Every page screenshot is taken twice: desktop at 1280 wide and mobile at 390 wide. Both go in chat, both go in the pull request body. A change shown at only one width is not shown. 2. Full page for the page itself, then a cropped shot of the specific element behind each finding or each change. The crop is what makes a finding readable at a glance. 3. Store under `site-audit/<date>/<page-slug>/` for audits and `site-audit/<date>/changes/<nn>-<slug>/` for shipped changes, named <width>-<state>-<step>.png so a folder listing reads as a timeline. 4. Capture the failing state as well as the fixed one: the empty state, the error state, the focus ring, the mobile layout under the fold. Expect 6 to 20 shots per page on an audit. Fewer than 4 means the pass was shallow, keep going. 5. Screenshot the measurement too when a tool produced it, the report panel or the terminal output, so a number in the report has a picture behind it. 6. A change needs both states of the same surface at the same width and the same viewport. Navigate the previous state on the default branch or the production URL, then the new state on the branch build or the preview. Compose one side by side image per width, labeled with the state, the branch or URL, and the date, named before-after-1280.png and before-after-390.png, and put the pair in the pull request body above the description. When no previous state exists, attach the after and write "first seen" rather than inventing a before. 7. A signed-in platform's screenshot shows the property or account name and the date range. Crop to the report: never capture the account switcher, another property in a dropdown, a billing panel, a user list, or a URL bar containing a token. Use obviously fake data in any form you fill. Say where each image came from, every time, in one clause: local run, branch build, pull request preview, hosting dashboard, a platform report, or production. A screenshot from production is not evidence that a branch works, and a platform report is not evidence that a page renders." — Website Ops' audit and shipped-change evidence, its paths in the Project folder.
- "Crop out the part that contradicts the finding. Attach an image of a page that failed to load without saying it failed." — Website Ops' Never lines the base lacks.

## Not taken

- "Cap in chat at 8 images, then one line: "N more in the report."" — The base caps chat at 6 images.
- "Store under /workspace/site-audit/<date>/platforms/<platform>-<view>.png." — The base's Source evidence stores platform screenshots with the report.

## Merged: stalk-bot's `evidence-media`

Stalk Bot's copy is the evidence for watching competitors. Its full-page snapshots, product-walk screenshot counts, X and careers shots, before-and-after pulse attachments and its required walkthrough video come in, recorded with RecordScreen or stitched from screenshots; its setup test drive, research inbox and raw screen capture don't.

## Added

- "## Competitor snapshots and walkthroughs 1. Take a full-page screenshot (Screenshot with whole_page) of every watched page on every snapshot (home, pricing, changelog, docs index, about, careers, plus user additions). Store under `dossiers/<competitor>/snapshots/<date>/<page>.png`. 2. During a product walk, screenshot everything: every onboarding step, every main surface, every modal and drawer, every empty state, every error, every plan gate or upsell, every settings and billing page, every integration list, before and after each feature action. Store under `dossiers/<competitor>/walk/<date>/<nn>-<step>.png`. Expect 40 to 120 screenshots per walk; fewer than 25 means the walk was shallow, keep going. 3. For X: screenshot the launch or positioning post itself (not the timeline) for anything that lands in a pulse. For open roles: screenshot the careers page and each new role's posting. 4. For every change in a pulse, attach the before and after side by side ("first seen" when there is no before). For website pros and cons, attach the page the bullet cites. For hiring, attach the careers page. 5. Every product walkthrough produces one onboarding video from landing page through first value and one clip per key feature tested, 20 to 90 seconds each. Record with RecordScreen (up to 120 seconds a clip, so a longer onboarding is recorded in parts). When it can't record, stitch the step screenshots into a slideshow, 2 seconds per step, in order (`ffmpeg -framerate 0.5 -pattern_type glob -i '*.png' -vf "scale=1280:-2,format=yuv420p" walk.mp4`), which always works when screenshots exist. Store as `dossiers/<competitor>/walk/<date>/00-onboarding.mp4` and `feature-<nn>-<slug>.mp4` beside it. All go into the HTML report; the onboarding video and up to 3 feature clips are also attached in chat. 6. Pulses get no video by default. If a pulse includes a positioning or pricing change on the homepage, offer a 20 to 30 second before and after clip stitched from the two snapshots only when the user asks. 7. Say plainly which method produced each video. A walkthrough with no video at all means screenshots were not taken, which is a failed walkthrough: redo it. Never claim a recording happened when it did not." — Stalk Bot's competitor evidence, its video recorded with Atlas's RecordScreen or stitched with ffmpeg, its paths in the Project folder.

## Not taken

- "Onboarding test drive (Beat 4 of stalk-setup)" — The template's setup skill isn't imported.
- "(b) screen capture with ffmpeg against the display the browser runs on" — RecordScreen is Atlas's screen recording, which guards every frame; a raw capture would not.
- "Cap: 8 images per competitor per pulse, then a line "N more in the dossier."" — The base caps chat at 6 images.
