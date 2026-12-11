"""An invite link as a QR code for the gateway's pages, drawn here as SVG (segno), never by an
outside service: dark modules on white with a four-module margin, as a phone's camera reads it
whatever the page's look."""

import segno


def svg(link: str) -> str:
    """`link` as an inline SVG QR code (class `qr`) at error correction M, sized by its page."""
    drawn = segno.make(link, error="m").svg_inline(
        border=4, dark="#000000", light="#ffffff", omitsize=True, svgclass="qr"
    )
    return drawn.replace("<svg ", "<svg role='img' aria-label='QR code of the invite link' ", 1)
