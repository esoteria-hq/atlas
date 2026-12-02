# What changed from the captured text

The text is the 'html-report' skill of Grok Bot's marketplace template marketing-analyst, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "- The end of the setup test drive, including an EXAMPLE labeled one when no export exists." — The template's setup skill, which ran this as a step, isn't imported.

## Replaced

- "1. Render every chart to PNG first, per evidence-media, into /workspace/analytics/reports/<date>/charts/." → "1. Render every chart to PNG first, per evidence-media, with a Python script in the terminal, into the report's folder in the Project selected for this work (project_list): `analytics/reports/<date>/charts/` for a marketing report. With no Project selected, keep the files in this task's folder and tell the user they won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in the Project selected for the work.
- "8. Save to /workspace/analytics/reports/<date>-<type>.html" → "8. Save to `analytics/reports/<date>-<type>.html`" — The report lives in the Project folder with its charts.
- "1. Open the saved HTML in my browser. 2. Count the img elements and confirm each has a data src and a non-zero natural width once loaded. Zero broken elements is the bar. 3. Screenshot the rendered header and one chart section as proof. 4. If anything fails," → "1. Check the saved HTML with a script in the terminal: count the img elements and confirm each src is a data URI that decodes to an image Pillow opens with a non-zero width. Zero broken elements is the bar. 2. Publish it with PublishFile and run CheckDocument on the published file, asking whether the header and one chart section render with nothing broken. 3. If anything fails," — The cloud computer's browser opens http and https pages, not a file on disk; Atlas checks the embedded assets with a script and looks at the rendered report with CheckDocument on the published file.
- "Attach the HTML with one line: period, spend, number of charts, file size. Attach the two proof screenshots." → "Attach the HTML (the file PublishFile published, on a MEDIA: line of its own) with one line: period, spend, number of charts, file size, and what CheckDocument saw." — Atlas shows a file it made on a MEDIA: line after PublishFile; CheckDocument answers in words and keeps no picture to attach as proof.

## Frontmatter

- `name` is html-report, Atlas's name for the template's 'html-report'.
- `description` was rewritten: the template's named only its weekly and monthly reports; the audit, competitor and launch-status copies merged in use the same skill, and Skill finds a skill by its description.

## Merged: website-ops's `html-report`

Website Ops' copy closes a site audit. Its occasions, its ffmpeg fallback and larger size target with an overflow list, its audit section list and its token, cookie and env-value Never come in; its build, verify and deliver steps, which the base already has, and its setup test drive don't.

## Added

- "- After every site audit that produced at least one finding. - On request for a landing page or a shipped change, when the user wants something to forward." — Website Ops' occasions.
- "Without Pillow, downscale with ffmpeg. A screenshot-heavy report (an audit, a teardown, a status report) may reach 60 MB; if it is still over, keep the evidence for the most important findings and list the rest by path in a "more on disk" section at the bottom." — Website Ops' fallback and size target for a report of screenshots.
- "## Other kinds of report Step 6's sections are a marketing report's. Another report uses its own list, in this order, with the same build, check and delivery. **Site audit.** Assets from `site-audit/<date>/` in reading order: the home page at both widths, then each audited page, then the cropped evidence per finding, then any tool output screenshot. Save to `site-audit/<date>/report.html`. Deliver with one line: site, pages, findings by severity, screenshot count, file size. - Header: site, pages audited, the date, the tools that ran with their versions, the signed-in platforms read with their account names and date ranges, and the build or URL each screenshot came from. - Summary: 5 lines. Counts by severity, the diff against the previous audit, and the single finding worth doing first. - Measured results: one table. Source (tool, live platform view, or export), page, metric, value, date range or strategy, timestamp. Every row names its source. Nothing in this table is an opinion. - Findings: one section per finding, ordered P0 then P1 then P2, each with the cropped evidence image, the page URL, what is wrong, the severity reason, and the proposed fix with its file and effort. - Observations: CRO heuristics and anything judged rather than measured, labeled as such. - Diff: new, fixed, regressed, still open. - Could not read: every page, tool, or platform that failed, with the status code, the error, or the words "session expired, sign in again". - Appendix: the remaining screenshots, captioned with page, width, and date." — Website Ops' audit section list (the manifest's note: one skill with audit and paid-media section lists).
- "a token, a session cookie, an env value," — Website Ops' Never items the base lacks.

## Not taken

- "At the end of the setup test drive." — The template's setup skill, which ran this as a step, isn't imported.
- "Open the saved file in my browser." — The base's check, fitted to Atlas, covers it.

## Merged: stalk-bot's `html-report`

Stalk Bot's copy closes a competitor teardown or pulse, with video. Its video embedding and re-encoding, the video check, and its teardown and pulse section list come in; its research identity line and onboarding test drive don't.

## Added

- "A video goes in as `<video controls preload="metadata" src="data:video/mp4;base64,..."></video>`; first re-encode any video over 25 MB to 720p H.264 with `ffmpeg -i in.mp4 -vf scale=1280:-2 -c:v libx264 -crf 28 -preset veryfast -movflags +faststart -an out.mp4`." — Stalk Bot embeds the walkthrough videos evidence-media records.
- "**Competitor teardown or pulse.** After every product walkthrough, and after every pulse that had at least one change; a quiet pulse gets no report. Assets from the competitor's dossier in reading order: onboarding steps in sequence, then feature clips, then site snapshots, then X posts, then careers. Save to `dossiers/<competitor>/reports/<date>-<type>.html`. If it is over the size target, drop feature clips beyond the first 6 and list them by dossier path in a "more in the dossier" list. Deliver with one line: report type, competitor, number of screenshots, number of videos, file size. Check each video as the images are checked: its data URI decodes to a file ffprobe reads with a non-zero duration. - Header: competitor, report type, date, sources read. - Summary: 5 lines. What changed or what was found. Against us in one line. - Onboarding: the walkthrough video first, then the step table (step, what it asks, required, skippable, seconds) with the step screenshot beside each row. - Features tested: one section per feature with the clip, 2 to 4 screenshots, what it does in their words, what worked, what broke, plan gate if any, and "vs us" in one line from the baseline. - Website pros and cons with the cited page screenshot under each bullet. - Shipped timeline (X and changelog) with post screenshots. - Hiring direction with the careers screenshot. - Against us. For our site. Worth a decision. - Could not read. - Appendix: every remaining screenshot, captioned with page or step and date." — Stalk Bot's occasions and teardown and pulse section list.

## Not taken

- "the research identity used (alias only)" — Stalk Bot's research identities aren't part of the report skill.
- "At the end of the onboarding test drive" — The template's setup skill isn't imported.

## Merged: marketing-project-manager's `html-report`

Marketing Project Manager's copy closes a launch status check-in or retro. Its occasions, its status and retro section list and its never-miscaption rule come in; its setup test drive and build steps the base already has don't.

## Added

- "**Launch status or retro.** After every status check-in that had at least one change (a quiet one gets no report) and after every retro. Assets from the check-in's and the gates' folders, in reading order: the plan, then workstream by workstream in plan order, then gates, then blockers. If it is over the size target, keep the newest screenshot per workstream and list the rest by path at the bottom. Save to `pm/reports/<date>-status.html`, or `<date>-retro.html` for a retro. Deliver with one line: goal, window covered, number of screenshots, file size. - Header: goal, launch date, days remaining, the window covered, items in flight, items blocked, gates open. - Summary: 5 lines. What moved, what is blocked, what needs a yes, and whether the date is still reachable. - Timeline: one row per workstream with deliverable, owner, due date, status, and the critical path marked. - Workstreams: one section each, what moved with its screenshot, what is blocked and since when, what is next. - Gates: one block per open gate with the artifact screenshot, the evidence, the risk, and the date it was opened. Then the decided gates with their timestamps and the user's words. - Blockers: one row each, item, blocked on, since when, who can unblock it. - Could not read. - Appendix: every remaining screenshot, captioned with the item and the date." — Marketing Project Manager's occasions and status and retro section list.
- "Caption a screenshot as something it is not." — Marketing Project Manager's Never line the base lacks.

## Not taken

- "The end of the setup test drive." — The template's setup skill, which ran this as a step, isn't imported.
- "Collect this run's assets from /workspace/pm/checkins/<date>/ and any gate screenshots from /workspace/pm/gates/." — The bot's own folders; the section names the folders in the Project's terms.
