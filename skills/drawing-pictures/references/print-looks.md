# Printed and handmade looks

Best way: draw the scene plainly on a hidden canvas, read its pixels, then print them with one of these onto a visible canvas at full size (two pixels to a CSS pixel). Keep type and thin lines out of the screen: print them solid on top. Choose the paper for the picture: white, cool grey, coloured stock, black.

`k` is darkness 0 to 1 at a pixel; `smooth` is smoothstep. One look per picture.

**Halftone** (dots to 50%, then holes, so tone is true). Pitch `p` 0.6 to 1.2% of the short side, angle 45°, second ink at 75°. Drop everything under 2%.
```js
const u=(x*ca+y*sa)/p, v=(-x*sa+y*ca)/p, fu=u-Math.floor(u)-.5, fv=v-Math.floor(v)-.5, aa=.75/p;
const ink = k<=.5 ? 1-smooth(-aa,aa,Math.hypot(fu,fv)-Math.sqrt(k/Math.PI))
  : smooth(-aa,aa,Math.hypot(Math.abs(fu)-.5,Math.abs(fv)-.5)-Math.sqrt((1-k)/Math.PI));
```

**Riso or screenprint.** Two or three inks, `globalCompositeOperation='multiply'` on the paper; darks are overprints, white is paper. Move each plate 2 to 4 px a different way, leave 0.5% pinholes. No blur, no shadow, no gradient: tone is halftone or stepped bands. Inks: blue #0078BF, yellow #FFE800, pink #FF48B0, teal #00838A, orange #FF7477, green #00A95C, black #1A1A1A.

**Engraving.** Tone is line width. Lines follow the form (rings round a cylinder, contours on a face), spaced about 1/160 of the subject's height. First set from darkness .14; a second at a new angle from .5; a third from .75. Each stroke tapers at both ends: width × `(.2+.8*Math.sin(Math.PI*u)**.7)`.

**Linocut or woodcut.** One black, one or two colours under it. White is cut out: wedge-shaped gouges that follow the form and fan from the light, with a few stray cut marks in the open ground. Large solid blacks, planned.

**Cut paper.** Each piece is a sheet: outline with a 1 px wobble, a hairline light edge toward the light, shadow offset 3,7 blur 12 at 30% that grows with height, faint fibres. Neighbouring sheets one step apart in tone. Faces and details are more sheets, never lines.

**Watercolour.** The paper is the only white. Paint each wash three times at a third strength from the same outline with tiny jitter, so edges pool: a dark 1.5 px line just inside. Multiply between washes, paler and smaller for far things, let two wet colours meet once.

**Gouache.** Opaque, matt. Block in flat shapes, then dry-brush the light side: clusters of short parallel strokes in the next tone, broken by the paper. Edges slightly uneven. Darks are colours, not black.

**Pixel art.** Draw on a canvas 96 to 192 px wide with whole-pixel shapes and a 12 to 20 colour ramp that shifts hue, scale up with `image-rendering:pixelated`. No blur, no half pixels.
