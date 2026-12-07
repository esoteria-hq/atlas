"""Draws the eval's screenshots: a plain mail reading pane per open email, saved under pictures/.

Run once from the repo root when a case's picture changes:
`uv run python evals/compose-finds-thread/make_pictures.py`. The PNGs are committed.
"""

from pathlib import Path
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
WIDTH, HEIGHT = 1400, 820


class OpenEmail(NamedTuple):
    subject: str
    sender: str
    date: str
    body: str


PICTURES = {
    "initech-renewal.png": OpenEmail(
        "Renewal timeline",
        "Priya Shah <priya@initech.com>",
        "Wed, Oct 7, 11:20 AM",
        "Hi Rowan, legal sent redlines on the renewal contract. Can you review by Friday?",
    ),
    "globex-pricing.png": OpenEmail(
        "Pricing for Q4",
        "Sam Lee <sam@globex.com>",
        "Tue, Oct 6, 2:03 PM",
        "Rowan, our CFO wants to walk through Q4 pricing on a call. Any time Thursday? Sam",
    ),
    "acme-pricing.png": OpenEmail(
        "Pricing for Q4",
        "Priya Rao <priya@acme.com>",
        "Mon, Oct 5, 9:12 AM",
        "Hi Rowan, before we sign for Q4: is there a volume discount past 50 seats? Priya",
    ),
}


def draw(email: OpenEmail) -> Image.Image:
    picture = Image.new("RGB", (WIDTH, HEIGHT), "white")
    pen = ImageDraw.Draw(picture)
    pen.rectangle((0, 0, 260, HEIGHT), fill=(242, 246, 252))
    for row, label in enumerate(["Inbox", "Starred", "Sent", "Drafts"]):
        pen.text((32, 120 + row * 44), label, fill=(60, 64, 67), font=_font(22))
    pen.text((300, 60), email.subject, fill=(32, 33, 36), font=_font(34))
    pen.text((300, 140), email.sender, fill=(32, 33, 36), font=_font(24))
    pen.text((1100, 140), email.date, fill=(95, 99, 104), font=_font(20))
    pen.text((300, 180), "to me", fill=(95, 99, 104), font=_font(20))
    pen.text((300, 250), email.body, fill=(32, 33, 36), font=_font(22))
    pen.rounded_rectangle((300, 700, 440, 750), radius=24, outline=(95, 99, 104), width=2)
    pen.text((338, 712), "Reply", fill=(60, 64, 67), font=_font(22))
    return picture


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


if __name__ == "__main__":
    (HERE / "pictures").mkdir(exist_ok=True)
    for name, email in PICTURES.items():
        draw(email).save(HERE / "pictures" / name)
        print(f"wrote pictures/{name}")
