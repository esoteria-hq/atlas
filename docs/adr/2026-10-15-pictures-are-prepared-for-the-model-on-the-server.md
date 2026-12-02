# Pictures are prepared for the model on the server, by one leaf module

Status: accepted.

Every picture that goes to the model (one the rep sends with a message, a look at a picture or a
scanned page, Compose's window, Teach Atlas's screenshots, the cloud computer's screen) now goes
through `atlas/pictures.py` first: it is turned upright, shrunk to fit 2048 pixels on its long
side, and sent as JPEG, or PNG when it has real transparency, with its real media type. The model
takes pictures at their original size, so an iPhone photo (4032 × 3024) cost far more and read no
better than at 2048; and HEIC, TIFF and BMP, which the model refuses, now reach it. The rep's own
file is never changed, only the copy the model sees.

Because the harness, the API, Compose and the tools all prepare pictures, `atlas.pictures` is a
leaf that imports nothing of Atlas, kept so by its own import-linter contract in `pyproject.toml`
("Pictures are prepared for the model by a leaf that imports nothing of Atlas"). It opens only the
formats Atlas takes, so none of Pillow's other readers ever sees a rep's bytes.

HEIC and HEIF are opened with pillow-heif, whose wheels bundle libheif and libde265 (LGPLv3) and
x265 (GPLv2), making the wheels GPLv2 as a whole (`THIRD_PARTY_NOTICES.md`). We accept that
because the engine runs only on Esoteria's servers: nothing of pillow-heif is in the desktop app or
otherwise distributed to reps. If the engine is ever shipped to reps or customers, this decision
must be revisited first; removing HEIC is two lines in `atlas/pictures.py`, the dependency and two
file endings.

## Considered Options

- Let the desktop app convert pictures before sending them: rejected. Chromium can't decode HEIC
  or TIFF, a native helper per platform is more to build and sign, and pictures also reach the
  model from places the desktop never touches (Drive, email, the cloud computer).
- A pure-Python or LGPL-only HEIC decoder: none is maintained and fast enough today.
- Refuse HEIC and ask the rep to export a JPEG: rejected. An iPhone photo is the commonest picture
  a rep sends.
