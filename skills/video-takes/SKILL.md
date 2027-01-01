---
name: "video-takes"
description: "Use before generating any video take: image-to-video from a checked first frame."
---

---
name: video-takes
description: >-
  Use before every GenerateVideo call: image-to-video from a checked first
  frame.
---
# Takes: how every clip is made

## References
Default image-to-video: `image_path` = checked first frame; `reference_image_paths` = main image of each person visible. Tie with "Dana is the woman in <IMAGE_1>". Never pass a scene master or character sheet to a take.

## Prompt structure
Style line → what must stay → action → one camera move → sound line → continuity close (people, place, props, light stay as opening picture; nobody else; no text/logo/brand).
- Still: "Locked-off camera on a tripod, no movement at all…"
- Moving: one slow steady move; subject stays in frame.
Where nobody speaks: "mouth stays closed"; sound line "no voices". Never name crowd chatter/laughter in prompts.

## Length
2–5 s typical; 720p for the film. Round of three per shot when planned (as planned + two variants).
