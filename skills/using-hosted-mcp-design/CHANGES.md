# What changed

This package is Atlas's guide to its hosted design connectors, with proto-bot's `proto-media`
merged in (`.scratch/template-skills/spec.md`, Merges): its model-choice table and its image, loop
and video recipes, as `references/media-recipes.md`, beside the fal and Higgsfield references.
SOURCE.json's entry marked `merged` names the template, its creator and the files it fed.

## Deleted

Nothing was deleted.

## Added

- "For model choices and recipes for images, loops and short video on fal or Higgsfield, read references/media-recipes.md." — SKILL.md's pointer to the merged reference.
- "Images, edits, memes, looping avatars, and short videos through the fal or Higgsfield connection (references/fal-ai.md, references/higgsfield.md). Generation uses the user's credits there: say so, and ask before a run that spends more than they expect. Open asks get 2 or 3 parallel variants." — proto-media's opening; its provider came from the bot's own helper and keys, and its spend cap from the bot's setup.
- "Find the endpoint and its inputs with SearchAppActions before calling it. Defaults:" — "proto.py fal run ... Check the endpoint with proto.py fal find <words> and its inputs with proto.py fal schema <id>": Atlas reaches fal through its hosted connection.
- "Files sent to fal or Higgsfield become public links, so never upload private data." — from "Local paths in the input upload to public links", with distro-bot's same warning.
- "Defaults: higgsfield-ai/soul/v2/standard for stills, bytedance/seedance-2.0/image-to-video for motion (image_url, end_image_url, generate_audio false for loops)." — the Higgsfield defaults, without the helper command.
- "Product shots and UI art start from real screenshots as references." — "(<home>/screens/ or the app)", the bot's folder.
- "Mangled text: rerun the edit with the exact text in quotes, then GPT Image 2 edit on fal, then rebuild the text yourself over the image as an .html page made with `WriteDocument`, and say so." — "as a static HTML page over the image, screenshotted in my browser": Atlas makes the page with WriteDocument.
- "3. Make it seamless and export mp4, gif and webp at 512 px with ffmpeg in the terminal, and say when one is too big." — "proto.py loop <video> --size 512", the bot's helper; ffmpeg comes with the cloud computer.
- "4. Send the gif and webp." — step 4 without wearing the avatar.
- "Remakes and restyles: Seedance or Kling video-to-video, one shot at a time, with a shot list in the Project selected for this work when longer. Voiceover: text-to-speech on fal, then join it to the video with ffmpeg. Join shots with ffmpeg and check the result before sending it." — the Video section, with the bot's helper commands as ffmpeg and its project folder as the Project.

## Not taken

- "## Grok Imagine" and "or a Grok Imagine restyle" — xAI's models through the bot's helper and an XAI key; Atlas has no connection to them.
- "No key yet: offer one per proto-connect, never GenerateImage." — the bot's key setup; Atlas connects fal and Higgsfield on the Connectors page.
- "Wear one only when asked (update_state avatar.set). Another bot's: the user drops the file in that bot's chat." — a Grok bot's avatar.

## Replaced

- "Use selected hosted design connectors; load the exact service reference returned by app discovery." → "When the user wants work in a connected design or media app such as fal, Higgsfield, Runway, HeyGen, ElevenLabs, Descript or Framer beyond one quick look: making or editing images, video, loops, voiceover or avatars, or changing a design project, read this before your first step there." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).
