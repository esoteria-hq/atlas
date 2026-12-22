# Looking real

Real comes from one mood of light and small faults, not from detail.

## The mood first
- Choose one weather and hour and let it rule every surface: mist after rain, a low window sun, one studio lamp in the dark. Group the values: a mostly dark picture with one lit place, or a pale one with one dark thing. A bit of everything in even daylight is a default render.
- The subject is where the strongest contrast and the sharpest edge meet. All else is softer, lower in contrast and closer to the air's colour.
- Falloff: the light is strongest somewhere and dies away. Warm light has cool shade, and the reverse.
- The background is a place out of focus (window shapes, a horizon, bottles), in the same light.

- Reflections are the thing itself, turned over about the line where it meets the water, darker and softened, never drawn a second time by hand. Draw land, trees and their edges finer than you think: steps and low facets give a landscape away.

## Pick the way
- **One to five solid things (cup, bottle, pebbles, fruit, car body):** march rays through distance functions in a WebGL2 fragment shader. Shape, shadow, reflection and focus come out right together.
- **A face, an animal, cloth on a body:** canvas 2D painting, dark to light, in many soft strokes.
- **Silk, smoke, water, liquid, glow:** noise fed into noise in a shader, then lit.

## Solid things
- Join shapes with a smooth minimum so handles and necks grow out of bodies. Round every edge by .01 to .03: a perfect edge is the first thing that looks false. Get the maker's proportions right first: a slim bottle is a product, a squat one a toy.
- Soft shadow (`min(res, k*h/t)`, k 6 to 12) and darkness where things touch (five samples along the normal) are most of the realism. Sink things 1 to 2% into what they stand on: a curve that meets a plane at one point hovers.
- Glossy things show their shape only through what they reflect: put windows or softboxes in the environment, mixed in by Fresnel, `f0 + (1-f0)*pow(1-dot(n,v),5)`.
- Matte black is nearly black, with one long dim sheen and a thin rim; grey is not matte black. Wet stone is dark, with narrow bright streaks along its top edges and a mirror where water lies. Glass needs something bright behind and dark edges. Skin, wax, milk and leaves glow at thin edges.
- Lens 50 to 85 mm, camera a little above the subject; blur by distance, 16 or more samples, which smooth the edges too. Tone map, then a slight vignette and a little grain.
- A name on a product is printed on it: small, spaced, a quiet mark above or below if none was given, following the curve, taking the same light and shade. Drops and wear keep off the letters.
- One thing slightly off: a drip, a crumb, a handle turned away. Food: gloss on fat, crust in three browns, steam only against dark. Food turns to plastic when every piece is the same, ribbed or lit alike: draw fewer and larger pieces, each cut thing with its side wall showing, in several cuts and tilts, with one soft highlight each. Long soft strands are few and smooth, one path stroked dark, middle and narrow light, their ends under something.
- Draw the shader in tiles (`scissor`), a frame between them, under `window.drawing`, with `preserveDrawingBuffer:true`, in under 15 seconds. Hash integers: `fract(sin(x)*43758.5)` bands.

## A person or an animal
- Paint it, with the strokes showing on the face as much as on the wall behind: smooth soft skin is where a portrait turns uncanny.
- Near front-on, level and still is strong in a portrait, and far easier to get right than a turned head. The character is in the brows, the lids, the set of the mouth and what the weather or the work has done to the skin.
- Build the face from planes (brow, nose bridge, cheek, jaw) with one side in shade, then lines and colour: red at nose, cheeks and ears, blue-grey under a beard and round the eyes. The eyes are smaller and darker than you think, the lid casts a shadow on them, one glint each.
- Beard and hair: a dark mass first, then hundreds of tapered strokes along the growth, light over dark, ends broken against the coat.
- Clothes hang from points: the shoulders, the hood's rim, the buttons. Few long folds that start there and die out, deep shade under the collar and chin, a crisp edge where cloth overlaps. Short scratches all over look like fur; smooth bulges look like rubber.
- The head sits in the collar and on a neck. Shoulders slope and leave the frame.

## Cloth and abstract light
- Warp a sine with two octaves of slow noise for long folds; take the slope as a normal; light it from one side.
- Cloth is told by its folds: sharp ridges beside soft valleys, highlights that run along a ridge and break where it turns, one fold lying over another with a shadow between, finer folds gathered inside the big ones. Smooth wide bands read as plastic or poured caramel.
- Stay with the asked colours: 70% one, 25% the other, a dark. Depth is in the darks: at least half of each colour sits in its own deep shade (copper in #3A1D0E to #7A4420), and only a thin ridge goes pale. Light with white, not a coloured lamp, which turns copper to orange and navy to violet. A little grain stops bands.
