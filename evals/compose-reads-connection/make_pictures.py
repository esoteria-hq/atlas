"""Draws the eval's screenshots: a HubSpot deal board and a Stripe home page, each showing the
figure the case asks about only as the app rounds it ("$4.2K"), saved under pictures/.

Run once from the repo root when a case's picture changes:
`uv run python evals/compose-reads-connection/make_pictures.py`. The PNGs are committed.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
WIDTH, HEIGHT = 1400, 820
INK = (33, 51, 67)
SOFT = (81, 111, 144)


def hubspot_board() -> Image.Image:
    """The deal pipeline's board: a column per stage, each deal a card with its rounded amount."""
    picture = Image.new("RGB", (WIDTH, HEIGHT), (245, 248, 250))
    pen = ImageDraw.Draw(picture)
    pen.rectangle((0, 0, WIDTH, 64), fill=(45, 62, 80))
    pen.text((24, 18), "HubSpot   Deals", fill="white", font=_font(24))
    columns = [
        ("Qualified to buy", [("Globex pilot", "$1.8K")]),
        ("Presentation scheduled", [("Initech seats", "$9.6K")]),
        ("Contract sent", [("Acme expansion", "$4.2K")]),
        ("Closed won", [("Umbrella renewal", "$12K")]),
    ]
    for index, (stage, deals) in enumerate(columns):
        left = 24 + index * 340
        pen.text((left, 96), stage, fill=INK, font=_font(22))
        total = deals[0][1]
        pen.text((left, 128), f"Total amount: {total}", fill=SOFT, font=_font(18))
        for row, (name, amount) in enumerate(deals):
            top = 170 + row * 130
            pen.rounded_rectangle((left, top, left + 310, top + 110), radius=6, fill="white")
            pen.text((left + 16, top + 16), name, fill=(0, 145, 174), font=_font(22))
            pen.text((left + 16, top + 56), f"Amount: {amount}", fill=INK, font=_font(20))
    return picture


def stripe_home() -> Image.Image:
    """Stripe's home page: the balance and the outstanding invoices, rounded to a short figure."""
    picture = Image.new("RGB", (WIDTH, HEIGHT), "white")
    pen = ImageDraw.Draw(picture)
    pen.rectangle((0, 0, 240, HEIGHT), fill=(247, 250, 252))
    for row, label in enumerate(["Home", "Balances", "Transactions", "Customers", "Invoices"]):
        pen.text((28, 100 + row * 44), label, fill=(65, 69, 82), font=_font(20))
    pen.text((280, 60), "Esoteria", fill=(26, 31, 54), font=_font(32))
    pen.text((280, 150), "Gross volume", fill=SOFT, font=_font(20))
    pen.text((280, 180), "$38K", fill=(26, 31, 54), font=_font(34))
    pen.line((280, 260, 900, 260), fill=(99, 91, 255), width=3)
    pen.text((280, 330), "Outstanding invoices", fill=SOFT, font=_font(20))
    pen.text((280, 360), "$4.2K", fill=(26, 31, 54), font=_font(34))
    pen.text((280, 420), "Acme   1 open invoice   $4.2K", fill=(65, 69, 82), font=_font(22))
    return picture


PICTURES = {"hubspot-board.png": hubspot_board, "stripe-home.png": stripe_home}


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


if __name__ == "__main__":
    (HERE / "pictures").mkdir(exist_ok=True)
    for name, draw in PICTURES.items():
        draw().save(HERE / "pictures" / name)
        print(f"wrote pictures/{name}")
