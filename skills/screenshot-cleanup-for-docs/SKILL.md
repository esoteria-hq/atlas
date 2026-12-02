---
name: screenshot-cleanup-for-docs
description: "Use when the user uploads a product screenshot, or a still you already pulled needs redacting, cropping, framing, and sizing for docs, a help page, or a deck."
---

Inputs: a screenshot or a still, and where it is going.

1. Look at it and say what you see before you change anything, including anything in it that should not be public. A screenshot sent in chat is looked at with ReadMessageFile, with a question saying what to find; a still pulled on the cloud computer isn't.

2. Redact first: real names, email addresses, customer names, account numbers, keys and tokens, and whatever is sitting in a browser tab or a notification. Check it against whatever the user told you must never appear in a published frame. Cover it properly rather than cropping so half a name still shows. Ask once when you are unsure whether something is sensitive.

3. Crop to the thing the reader is meant to look at. Cut the interface they do not need, and keep enough around it that they can find the same screen themselves.
4. Frame it. A rounded corner, a soft shadow, and a background in one of their colors turn a raw grab into something deliberate. Keep it subtle for docs and heavier for a post.
5. Add a callout only when they asked: an arrow or a numbered marker in one of their colors. Never bake a sentence into the image, where nobody can search it or translate it.
6. Export at twice the display width, then run the `export-sizes-captions-and-alt-text` skill for any other size.
7. Write alt text that says what the screen shows, not the word "screenshot".

Fallbacks: a blurry or low-resolution source gets said out loud rather than upscaled. A screenshot of the wrong state gets one question about which state they wanted before you spend a round on it.

Save in this project's folder under the asset desk folder and keep the original untouched.

The asset desk folder is a folder, `asset-desk/`, in the Project selected for this work (project_list), holding the look and size sheet and one folder per source recording. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.
