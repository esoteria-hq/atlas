# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase or link rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "and the older memory lines below" — False about Atlas: Atlas never saved try-on photos as memory lines, so there are none to check.
- "- Older try-on photos may also be named in memory as "User provided photo for try-on" lines. Find them with this command and delete each image they name the same way. Leave the memory lines as they are, since the Forget skill owns memory cleanup:" — False about Atlas: Atlas never saved try-on photos as memory lines, and its memory is not these files.
- "grep -rn --include='*.md' --exclude-dir=bank 'photo for try-on' ~/memory ~/side-chats ~/MEMORY.md ~/USER.md 2>/dev/null" — False about Atlas: the command searches Muse's own memory files, which Atlas does not have.
- "Otherwise read `work/style-tryon/photo.txt`. Its saved likeness photo counts only if the image it names still exists." — Atlas saves no try-on photo between chats (work/ belongs to one task), so there is no pointer file to read; this goes with the deleted save step below.
- "- When a newly sent photo passes these checks or the user chooses to use it, save its path to `work/style-tryon/photo.txt` with `WriteFile` in `mode="overwrite"`, so the file holds only this line. If the file exists, read it with `Read` first, since the write tool overwrites only a file it has read: ```text work/user/media_library/image/<xx>/<hash>.jpg ``` - Write file paths starting with `work/`, without `MEDIA:`, `~/` or the work folder's full path." — A work/ file doesn't outlast its task, work/user/media_library is a photo library Atlas lacks, and WriteFile has no mode parameter (atlas/tools/files.py), so the saved pointer can't work.

## Renamed beyond single names

- "[Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md)" became "the `custom-connector-setup` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "python3 /opt/muse/skills/style-tryon/scripts/product_image.py" became "python3 scripts/product_image.py (missing)" (4 times). The helper script was never captured (spec, "Copying rules"); the path is the package's own file (mapping table: /opt/muse/ → the package's own files) and is marked missing.
- In references/flow.md: "- Write file paths starting with `workspace/`, without `sandbox://`, `~/` or `/home/hatch/`." became "- Write file paths starting with `work/`, without `MEDIA:`, `~/` or the work folder's full path.". Muse's link prefix sandbox:// is Atlas's MEDIA: line, its workspace/ folder is the cloud computer's work/ folder, and /home/hatch/ (Muse's full home path) is the work folder's full path (mapping table).

## Can't-do lines added

- Atlas can't do this step yet: card fields in replies — in references/flow.md, above "Call `shopping.resolve_results` once with the rendered products in ren…"
- Atlas can't do this step yet: product search

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured `description` from the skill's `skill.yaml`; Muse's `title`, `category`, `include_in_prompt` and `availability` are dropped.

## Replaced

- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat (capability "adding a connector from chat"); AskToConnect searches the apps it can connect, and a hosted MCP server is added by the user on the Connectors page (desktop/src/renderer/app/connectors/CustomMcp.tsx; skills/using-custom-mcp).
- "Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run, not connected-app operations; SearchAppActions finds those and AskToConnect the apps the user could connect.
- "- When the user asks to reset or delete the photo used for try-on, first check `work/style-tryon/photo.txt` for an image that still exists. If none does, say no try-on photo is saved and stop. - Otherwise ask once before deleting, with an `SendToUser` (type widget) row in the user's language, with one option to delete it and one to keep it. Say this can't be undone and that past try-on images stay in their chats. - Once they confirm, read `work/style-tryon/photo.txt` and delete the image it names, then that file, each with `rm -- <exact-path>` through `Shell`. The user approved deleting their saved try-on photos and this pointer file, so delete an image only under `work/user/media_library/image/`, each by exact path without a glob. - Confirm in one short reply that the photo is deleted and the next try-on will ask for a new one." → "- Atlas keeps no try-on photo between chats. When the user asks to reset or delete it, say none is saved; a photo they sent stays in the chat it was sent in." — A work/ folder belongs to one task (PublishFile: a work/downloads path belongs to its source task), and work/user/media_library is a photo library Atlas lacks, so Atlas never saves a try-on photo and the reset deleted nothing real.
- "- Check each newly sent likeness photo with `Read` before" → "- Check each newly sent likeness photo with `ReadMessageFile` and a question before" — Read reads text files only; ReadMessageFile looks at a picture the user sent with a question.
- "Take size and gender only from the Shopping skill's steps." → "Take size and gender only from the `shopping` skill's steps." — The Atlas skill is `shopping`.
- "through the Shopping skill's variant steps" → "through the `shopping` skill's variant steps" — The Atlas skill is `shopping`.
- "add to cart only when the Shopping skill allows a cart for that product, and hold off for now. Buying follows the Shopping skill." → "add to cart only when the `shopping` skill allows a cart for that product, and hold off for now. Buying follows the `shopping` skill." — The Atlas skill is `shopping`.
- "Atlas can't do this step yet: generating images - Call `GenerateImage` once per product, all at once, at most 3. Each call takes a `style_preset`, a short `product` label and two images, the user's photo then the product photo, with no text entry." → "- Call `GenerateImage` once per product, all at once, at most 3. Name two pictures in `reference_images`, the user's photo then the product photo (publish a photo on the cloud computer with `PublishFile` first and name its published_id), and describe the user wearing the item, with the short label below, in `description`." — GenerateImage takes pictures by id and a description, not Muse's style presets (2026-11-03 verification, issue 72).
- "Use `product_try_on_head_and_shoulders` for items worn on the head, face, ears or neck, and `product_try_on` for everything else." → "- For an item worn on the head, face, ears or neck, describe a head-and-shoulders shot; for everything else, the user's own pose and framing." — Muse's two style presets become what the description asks for (2026-11-03 verification, issue 72).

## Can't-do lines removed

- "generating images" above "When the user accepts a try-on offer, asks to see or compare items on …": Atlas makes pictures with GenerateImage (2026-11-03 verification, issue 72).
- "generating images" above "Call `GenerateImage` once per product, all at once, at most 3. Name tw…": Atlas makes pictures with GenerateImage (2026-11-03 verification, issue 72).
- "looking at an image file" above "Check the photo with `Read`. If a model's face shows on a catalog prod…": Atlas looks at a picture on the cloud computer with Read (2026-11-03 verification, issue 72).
