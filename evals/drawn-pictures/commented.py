"""Run by change.py in a kept picture's own profile: pins comments on the parts whose names hold
the given words and prints the message Atlas's chat would send, with the picture's parts."""

import json
import sys

from atlas.api.contracts.drawn_pictures import PictureParts
from atlas.api.contracts.sessions import PictureReviewComment
from atlas.api.review_comments import as_commented
from atlas.store import published_files
from atlas.store.db import connect
from atlas.tools.picture_changes import Parts

picture, wanted = sys.argv[1], json.loads(sys.argv[2])
database = connect()
kept = published_files.parts_of(database, picture)
assert kept is not None, "the picture was kept with no named parts"
parts = PictureParts.model_validate_json(published_files.whole(database, kept))
cells = Parts(parts.names, parts.columns, parts.rows, parts.runs).cells()


def _pinned(words: list[str], note: str) -> PictureReviewComment:
    """On the part named so that shows most."""
    fits = [n for n, name in enumerate(parts.names, 1) if any(w in name.lower() for w in words)]
    assert fits, f"no part named like {words} among {parts.names}"
    # The thing itself before what it is part of the name of: "plant" before "plant pot".
    exact = [n for n in fits if parts.names[n - 1].lower() in words]
    part = max(exact or fits, key=cells.count)
    on = [at for at, cell in enumerate(cells) if cell == part]
    assert on, f"{parts.names[part - 1]} doesn't show"
    row, column = divmod(on[len(on) // 2], parts.columns)
    return PictureReviewComment(
        file_id=picture,
        x=(column + 0.5) / parts.columns,
        y=(row + 0.5) / parts.rows,
        part=parts.names[part - 1],
        note=note,
    )


comments = [_pinned(words, note) for words, note in wanted]
said = "\n".join(f"{comment.part}: {comment.note}" for comment in comments)
print(
    json.dumps(
        {
            "words": as_commented(database, said, comments),
            "pinned": [comment.model_dump() for comment in comments],
            "parts": parts.model_dump(),
        }
    )
)
