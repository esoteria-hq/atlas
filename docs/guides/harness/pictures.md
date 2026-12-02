# Pictures

Looking at a picture in a side call, and preparing pictures for the model. Moved from `atlas/harness/AGENTS.md`.

- **Looking at a picture** (`vision.py`): every run's `ToolContext.look_at` (`registry.Look`:
  an `atlas.pictures.Picture` of any kind Atlas reads, the question, and `rep_file`) asks the model
  about it in a side call of its own: the words for what it is (`VISION_INSTRUCTIONS`, Atlas's own
  screen, a web page in its browser; `REP_PICTURE_INSTRUCTIONS` with `rep_file`, the user's own
  picture or page, read exactly, what can't be made out said so, its text source data), the
  question, and the picture prepared for the model (`atlas.pictures.prepared`, off the loop)
  beside it as an `input_image` with its real media type (`ModelRequest.picture`), at the
  `vision` effort, cache scope `vision`, recorded as task `vision`. Only the answer goes back to
  the tool (`LookAtPage`, `LocatePageTarget`, a `Computer` screenshot, a document's layout check,
  `ReadMessageFile`, a PDF's scanned pages in the tools that read files); the picture is never
  stored and never reaches the run's own requests. A
  failed call, or a picture Atlas can't open, raises `tools.registry.LookFailed` for the tool to
  report.

- **Pictures go as the model takes them** (`atlas.pictures`, a leaf the store, the harness, the
  API and Compose all import, which also owns `Picture`, the media type and base64 a message or a
  look carries): `for_model(content)` takes a picture's bytes or their base64, decodes it (HEIC
  and HEIF through pillow-heif, TIFF, BMP; no other of Pillow's readers is handed them), shrinks
  it to fit 2048 pixels on the long side, turns it upright and re-encodes it as JPEG, or PNG
  when it has transparency, as a `Picture`; one already PNG, JPEG, WebP or a still GIF, upright and within
  size goes as it is, so the cloud computer's screenshots (1920 by 1200 at most) keep their
  coordinates. `prepared(content)` is the same off the event loop, which async code awaits; both
  raise `pictures.Unreadable` for a picture Atlas can't open. A look prepares its picture;
  `Agent.run(pictures=)` sends them as given, so its callers prepare them: chat's message
  pictures (`api/message_files.carried`, a picture that can't be opened refusing the message),
  Compose's window (`compose._usable`, on the loop since the helper's picture is small, dropped
  when it can't be opened).
