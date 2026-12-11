"""Atlas's mark and the sign-in providers' own marks, as inline SVG for the gateway's pages. The
Atlas mark is desktop/src/renderer/assets/brand/mark-small-light.svg; Google's "G" and Microsoft's
four squares are drawn as each company's sign-in button rules give them."""

import functools
import io
import re

from PIL import Image, ImageDraw

MARK = (
    "<svg class='mark' xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1000 1000' aria-hidden"
    "='true'><circle cx='551.08' cy='61.09' r='31.44' fill='#121117'/><circle cx='475.76' cy="
    "'117.83' r='38.15' fill='#121117'/><circle cx='432.77' cy='46.96' r='29.94' fill='#12111"
    "7'/><circle cx='653.44' cy='114.6' r='31.8' fill='#121117'/><circle cx='333.97' cy='131."
    "18' r='38.82' fill='#121117'/><circle cx='578.86' cy='47.6' r='24.37' fill='#121117'/><c"
    "ircle cx='571.81' cy='192.48' r='38.74' fill='#121117'/><circle cx='295.59' cy='89.62' r"
    "='31.44' fill='#121117'/><circle cx='738.03' cy='114.62' r='24.9' fill='#121117'/><circl"
    "e cx='358.52' cy='220.03' r='42.01' fill='#121117'/><circle cx='721.19' cy='220.84' r='3"
    "2.77' fill='#121117'/><circle cx='208.84' cy='175.02' r='36.83' fill='#121117'/><circle "
    "cx='497.59' cy='294.07' r='36.65' fill='#5B2A63'/><circle cx='826.85' cy='210.23' r='24."
    "25' fill='#121117'/><circle cx='230.36' cy='277.39' r='40.99' fill='#121117'/><circle cx"
    "='693.5' cy='367.32' r='45.87' fill='#4D308C'/><circle cx='155.25' cy='195.64' r='30.96'"
    " fill='#121117'/><circle cx='368.26' cy='367.82' r='44.28' fill='#121117'/><circle cx='8"
    "41.55' cy='329.58' r='38.79' fill='#3B32A1'/><circle cx='128.11' cy='308.35' r='38.07' f"
    "ill='#121117'/><circle cx='615.56' cy='452.84' r='48.83' fill='#5B2A63'/><circle cx='230"
    ".59' cy='417.96' r='42.75' fill='#121117'/><circle cx='770.78' cy='465.06' r='51.41' fil"
    "l='#3238C8'/><circle cx='77.34' cy='322.92' r='31.67' fill='#121117'/><circle cx='461.63"
    "' cy='501.73' r='40.8' fill='#5B2A63'/><circle cx='116.51' cy='445.98' r='39.08' fill='#"
    "121117'/><circle cx='696.1' cy='537.46' r='60.46' fill='#2D3CE6'/><circle cx='285.66' cy"
    "='549.3' r='41.55' fill='#121117'/><circle cx='852.46' cy='520.24' r='45.78' fill='#5A1F"
    "22'/><circle cx='51.15' cy='458.57' r='32.35' fill='#121117'/><circle cx='575.76' cy='59"
    "6.12' r='48.02' fill='#5B2A63'/><circle cx='156.08' cy='579.72' r='38.08' fill='#121117'"
    "/><circle cx='751.92' cy='592.02' r='54.79' fill='#3F2F90'/><circle cx='372.81' cy='667."
    "41' r='37.33' fill='#121117'/><circle cx='73.21' cy='594.2' r='32.04' fill='#121117'/><c"
    "ircle cx='652.84' cy='666.12' r='49.21' fill='#2B3DEC'/><circle cx='232.92' cy='703.29' "
    "r='34.98' fill='#121117'/><circle cx='827.13' cy='676.88' r='43.18' fill='#5A1F22'/><cir"
    "cle cx='52.16' cy='601.58' r='24.75' fill='#121117'/><circle cx='474.61' cy='767.55' r='"
    "36.9' fill='#5B2A63'/><circle cx='137.69' cy='722.48' r='29.99' fill='#121117'/><circle "
    "cx='711.57' cy='760.51' r='42.4' fill='#4A2964'/><circle cx='331.15' cy='811.49' r='29.7"
    "2' fill='#121117'/><circle cx='104.12' cy='733.74' r='23.53' fill='#121117'/><circle cx="
    "'235.14' cy='836.09' r='25.72' fill='#121117'/></svg>"
)

GOOGLE = (
    "<svg class='provider-mark' viewBox='0 0 48 48' aria-hidden='true'>"
    "<path fill='#EA4335' d='M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 "
    "14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z'/>"
    "<path fill='#4285F4' d='M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 "
    "5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z'/>"
    "<path fill='#FBBC05' d='M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19"
    "C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z'/>"
    "<path fill='#34A853' d='M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 "
    "2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z'/>"
    "</svg>"
)

MICROSOFT = (
    "<svg class='provider-mark' viewBox='0 0 21 21' aria-hidden='true'>"
    "<rect x='1' y='1' width='9' height='9' fill='#F25022'/>"
    "<rect x='11' y='1' width='9' height='9' fill='#7FBA00'/>"
    "<rect x='1' y='11' width='9' height='9' fill='#00A4EF'/>"
    "<rect x='11' y='11' width='9' height='9' fill='#FFB900'/>"
    "</svg>"
)


@functools.cache
def icon_png() -> bytes:
    """The Atlas mark centred on the app's paper, as a 512 px opaque square PNG: the icon a phone
    gives a page saved to its home screen, which takes no SVG."""
    circles = [
        (float(x), float(y), float(r), fill)
        for x, y, r, fill in re.findall(
            r"cx='([\d.]+)' cy='([\d.]+)' r='([\d.]+)' fill='(#\w{6})'", MARK
        )
    ]
    left = min(x - r for x, _, r, _ in circles)
    right = max(x + r for x, _, r, _ in circles)
    top = min(y - r for _, y, r, _ in circles)
    bottom = max(y + r for _, y, r, _ in circles)
    drawn = _ICON * 4
    scale = drawn * 0.62 / max(right - left, bottom - top)
    across = (drawn - (right - left) * scale) / 2 - left * scale
    down = (drawn - (bottom - top) * scale) / 2 - top * scale
    picture = Image.new("RGB", (drawn, drawn), _PAPER)
    pen = ImageDraw.Draw(picture)
    for x, y, r, fill in circles:
        cx, cy, radius = across + x * scale, down + y * scale, r * scale
        pen.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=fill)
    out = io.BytesIO()
    picture.resize((_ICON, _ICON), Image.Resampling.LANCZOS).save(out, "PNG", optimize=True)
    return out.getvalue()


_ICON = 512
_PAPER = "#f3f2f4"
