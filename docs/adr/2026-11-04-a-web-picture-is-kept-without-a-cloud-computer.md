# A web picture is kept without a cloud computer

Status: accepted.

Asked for a picture of something real ("find me a picture of the Golden Gate Bridge"), Atlas finds
one the way Grok Bot does and, where Grok can't, the developer's way (2026-11-04, option B):

- **Grok Bot has no image search tool.** Its prompt says "Download web images to your box and
  attach the file instead of making the client load a remote URL": pictures come from its web
  search, fetch and browser, are pulled with `curl` onto its computer and attached by `file://`.
  Atlas does the same with a cloud computer: Shell downloads the picture, SendToUser attaches it.
- **WebSearch brings Tavily's pictures.** `images: true` asks Tavily's search for its images with
  descriptions (`include_images`, `include_image_descriptions`; one search, at the same credit), so
  each picture comes back with its address, what it shows and, when it was on a result's page,
  that page for attribution. No new tool and no new key.
- **With no cloud computer, WebFetch keeps a picture the search found.** A profile without one has
  nowhere to download to, and SendToUser attaches only files. WebFetch on the address of a picture
  a WebSearch found fetches it in the engine and publishes it as the task's file, which the chat
  shows, as GenerateImage's picture is shown. Only an address a search here returned is fetched,
  only from public https hosts, every redirect too (`public_address.PublicOnly`), and only a PNG,
  JPEG, GIF or WebP by its first bytes, up to 25 MB. Any other address stays WebFetch's page read.

## Considered options

- **An `ImageSearch` tool** on Tavily's images: the research's first suggestion; one more tool
  than Grok has, for what a WebSearch flag gives.
- **SendToUser taking a web address for a picture**: Grok's SendToUser refuses remote images, and
  the client would load a remote address, which its rule forbids.
- **Links only without a cloud computer**: the user asked to see a picture, not a page.
