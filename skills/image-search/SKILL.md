---
name: image-search
description: "When the user wants pictures of something found on the web, or you need a real photo for a page, deck or document, read this before you search for or download any image. It finds pictures by words, not who or what is in a photo the user sends; the user's own photos are media-library."
---

# Image Search

Find public pictures by a text query with `WebSearch` and `images` set:

```json
{"search_term": "Golden Gate Bridge at sunset", "images": true}
```

Each picture comes back with its `url`, a `description` of what it shows and, when it was found on
a result's page, that `page`. Keep the page for provenance or attribution. With a cloud computer,
download the chosen picture there as below and attach the file with `SendToUser`. With none,
`WebFetch` on the picture's `url` keeps it as a file that shows in the chat.

When the pictures don't fit, find the picture on its page in the cloud computer's browser, or on
Wikimedia Commons through its API in terminal.

Choose the result that best matches the request rather than blindly taking the
first one.

WebSearch returns addresses only: it does not download or upload a picture.
For a made file, download the image with curl in terminal into work/, then give WriteDocument its bytes as an image block, or embed it in a web page as a data: URI; do not treat a picture's address as permanent storage.

For an Artifact, choose a download-safe locator before starting any fetch:

1. Inspect all returned results and prefer an HTTPS `url` with no URL
   credentials, query string, or fragment. Preserve result order among those
   simple public URLs.
2. Preflight each candidate like a browser, with a cross-origin referer, then
   fetch one candidate at a time with bounded connect and total timeouts
   (substitute real values for the placeholders):

   ```sh
   curl -fsSLI -A 'Mozilla/5.0' -H 'Accept: image/png,image/jpeg,image/gif,image/webp,image/*;q=0.5' -H 'Referer: <any-https-origin-that-is-not-the-image-host>' '<image-url>'
   curl -fsSL --connect-timeout 10 --max-time 60 -A 'Mozilla/5.0' -H 'Accept: image/png,image/jpeg,image/gif,image/webp,image/*;q=0.5' -o '<dest-file>' '<image-url>'
   ```

   Accept only a final `2xx` whose content type and file magic are an image,
   then use those bytes as above. Prefer PNG or JPEG:
   WEBP is fine except in a Word document, and AVIF except on a web page. Convert a HEIC
   to JPEG anywhere. Reject hotlink-blocked, expiring, redirecting, 403/404,
   non-image, watermarked, or unstable URLs. The referer matters: a
   hotlink-protected host serves a plain fetch but refuses requests that look
   like they come from someone else's page, so a URL that fails this probe
   breaks after the Artifact ships even though it loads for you today. The
   same preflight applies to any external image URL an Artifact uses, however
   it was found.
   An Atlas web page loads nothing from the internet: download the chosen image and embed it as a data: URI; never leave an external image URL in a page.
3. If no simple `url` succeeds, consider a query-bearing `url`. Use the returned locator byte-for-byte; never remove or
   rewrite its query string to make it look simpler.

Do not keep retrying or
substitute an unrelated local image when a fetch fails.

This is text-to-image search, not reverse-image identification. Do not use it
to identify an unknown person from a supplied photograph.

## Available connectors

- This skill uses native tools and does not require an account connector.

- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills.

- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).
