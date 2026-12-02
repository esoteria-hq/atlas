# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- "facebook_cli skill's `references/pages.md` describes." became "facebook_cli skill's `references/pages.md` (missing) describes.". Muse's facebook_cli connector reference was never captured and Atlas has no Facebook connector, so the link is marked missing (spec, Copying rules).
- In references/marketplace-photos.md: "[Picking photos](picking-photos.md)" became "[Picking photos](references/picking-photos.md)". A link between a package's files is package-relative, as Skill's file_path takes it (skills/README.md), so the sibling reference gains its references/ folder.
- In references/other-styles.md: "[Picking photos](picking-photos.md)" became "[Picking photos](references/picking-photos.md)". A link between a package's files is package-relative, as Skill's file_path takes it (skills/README.md), so the sibling reference gains its references/ folder.
- In references/website-pack.md: "Then zip only this folder and link the zip and
  images with `sandbox://`." became "Then zip only this folder, publish the zip and
  images with `PublishFile` and put each on its own MEDIA: line.". Muse links a made file with sandbox://; Atlas publishes a file it made on the cloud computer with PublishFile and shows it on a MEDIA: line (the chat prompt's file cards), so a website pack the user downloads reaches them that way.

## Can't-do lines added

- Atlas can't do this step yet: Instagram and Facebook connectors
- Atlas can't do this step yet: Instagram and Facebook connectors
- Atlas can't do this step yet: Instagram and Facebook connectors
- Atlas can't do this step yet: Instagram and Facebook connectors
- Atlas can't do this step yet: Instagram and Facebook connectors
- Atlas can't do this step yet: Instagram and Facebook connectors
- Atlas can't do this step yet: widgets in replies
- Atlas can't do this step yet: Instagram and Facebook connectors
- Atlas can't do this step yet: widgets in replies

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.
- "Show each image by publishing it with `PublishFile` and putting it on its own MEDIA: line." — Atlas shows a picture only as a published file on a MEDIA: line (PublishFile; atlas/harness/prompt_text.py); its chat turns a web image into a link.
- "- When Krea, fal.ai or Picsart is switched on for this profile and connected (the `using-hosted-mcp-design` skill), make the edit through `RunAppAction` instead." — Krea, fal.ai and Picsart are hosted MCP presets that edit images (atlas/hosted_mcp_catalog.json); presets start switched off per profile (atlas/hosted_mcp_catalog.py), so the line is conditional; without them the edit is GenerateImage's.
- "- Without those connectors, post on the Instagram or Facebook site with a computerUse Subagent through Task: the user signs in with Take over (`RequestTakeOver`), and the Subagent attaches the files with `AttachFileToElement`." — Without the Instagram and Facebook connectors Atlas can still post on those sites in its browser; the sign-in is the user's through Take over and AttachFileToElement attaches the files.
- "- Instead, publish the photos numbered on MEDIA: lines and ask for the pick with `SendToUser` (type widget), as [Picking photos](references/picking-photos.md) says." — The marked picker step had no route; Atlas's route is already in references/picking-photos.md (numbered photos and a pick). Added after each marked picker step, in marketplace-photos.md and other-styles.md.
- "- Make the sizes with Python (Pillow) in `Shell`." — The sizes are doable today: the cloud computer's terminal has Python with Pillow.
- "- Bring each result and its original onto the cloud computer with `CopyToCloudComputer` (`from` takes either) and look at them with `Read`." — A GenerateImage picture is a published file; Read looks at a picture on the cloud computer, so the comparison step can run (2026-11-03 verification, issue 72).

## Replaced

- "description: "Offers a small business owner or seller to polish, caption or share their own product images to their Instagram, Facebook Page or website. Marketplace listings offer touch-ups first, even when the user only asked for the listing. Uses facebook_cli for the listing."" → "description: "When a small business owner or seller sends photos of their own product, or wants product photos polished, captioned or made ready for Instagram, a Facebook Page, a marketplace listing or their website, read this before you edit, caption or post them; it keeps the item exactly as it is."" — The catalog line told Atlas it uses facebook_cli, which it lacks (can't-do line: Instagram and Facebook connectors); the new line kept what the skill offers. It was rewritten again later: the last Replaced section gives the line in between.
- "- Make each edit as in `SKILL.md` stepÊ2." → "- Make each edit as in `SKILL.md` step 2." — Capture encoding damage: the space before 2 was mangled.
- "1920?1080 and 1920?640." → "1920×1080 and 1920×640." — Capture encoding damage: "×" became "?".
- "Atlas can't do this step yet: generating images - Make one `GenerateImage` edit per photo, `output_dir` `work/product-shots/` and `output_format` `jpg`." → "- Make one `GenerateImage` edit per photo, naming the original in `reference_images` (the file_id of a photo the user sent, or its published_id once `PublishFile` has published it)." — Atlas makes pictures with GenerateImage, which takes the pictures to work from by id and publishes a PNG, with no output folder or format (2026-11-03 verification, issue 72).

## Can't-do lines removed

- "generating images" above "Make one `GenerateImage` edit per photo, naming the original in `refer…": Atlas makes pictures with GenerateImage (2026-11-03 verification, issue 72).
- "generating images" above "Make each edit as in `SKILL.md` step 2.…": Atlas makes pictures with GenerateImage (2026-11-03 verification, issue 72).
- "generating images" above "A banner will…": Atlas makes pictures with GenerateImage (2026-11-03 verification, issue 72).
- "looking at an image file" above "Compare each result with its original…": Atlas looks at a picture on the cloud computer with Read (2026-11-03 verification, issue 72).

## Replaced

- "Offers a small business owner or seller to polish, caption or prepare their own product images for Instagram, a Facebook Page, a marketplace listing or their website." → "When a small business owner or seller sends photos of their own product, or wants product photos polished, captioned or made ready for Instagram, a Facebook Page, a marketplace listing or their website, read this before you edit, caption or post them; it keeps the item exactly as it is." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
- The line Atlas added for posting without the Instagram and Facebook connectors had the reader post "with your own browser tools" and attach the files itself; a computerUse Subagent now posts and attaches them, since AttachFileToElement is its tool.
