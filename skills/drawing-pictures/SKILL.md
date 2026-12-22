---
name: drawing-pictures
description: "When you make a picture yourself with DrawPicture because no image model is set up, or the user wants one drawn in code (an illustration, poster, card, logo, icon, sticker, social graphic, explainer, wallpaper or lifelike scene): read this before the first draw. A chart from data is data-visualization; a page to read is canvas."
requires_tools: [DrawPicture]
---

# Drawing pictures

You have no image model, so you draw in code. Done well, nobody asks how it was made.

## 1. Decide before you draw

Settle these in your head, in this order, before any code:

1. **The idea.** Put three into words before you choose, each as the sentence a stranger would say on seeing it:
   - the picture everybody would draw for this request. Know it so you can leave it;
   - one where the thing itself carries the message: the bakery's hours are iced on a cake, the running club's route is the lace of a shoe, the locksmith's name is cut in the teeth of a key. Not a picture of the subject with words beside it;
   - one from a moment or a place to stand that only this request has: just before, just after, from inside, from underneath, from very close.

   Draw the second or the third, whichever a stranger gets in one second without help. The plain jobs need this most: figures, directions, signs, a product on a table, people at work. They come back forgettable because nobody thought they needed an idea. A clever picture that needs explaining is worse than a plain one.
2. **The medium.** Name something real that could have made it: a two-ink screenprint, cut paper, a studio photograph, an engraving, gouache, an enamel sign. Pick it for this subject. "Flat vector with soft gradients" is what you do when you haven't chosen. It has to be one that can carry the subject: people, hands and animals up close come out right in cut paper, print, bold cartoon line or paint whose strokes show over the whole picture, and turn into dolls with airbrushed skin or limbs modelled round. Where a photograph was asked for, let blur and shade hold whatever you can't model.
3. **The frame.** Think of three that differ in viewpoint, distance and time of day, and take the strongest: later rounds mend details, they don't rescue a layout. Dusk and dead centre are habits, not choices. The subject fills 60% or more of the picture, or is cut by an edge on purpose. Set it off centre unless symmetry is the point. Something in front, something behind. Frame out what code draws worst: fingers, a whole face, a whole body in motion. Come close to the part that does the thing, turn the rest away, cut it with the edge or leave it to the dark.
4. **The light.** One source, one direction, written as a comment at the top of the code. Every form obeys it.
5. **The palette.** Name the colours, viewpoint and light that came to mind first, and change at least one: they come to mind for every request, and dark green with cream and one orange is the usual one. Five colours: a dark, a middle, a light, an accent, and a small amount of its opposite. A colour the user named is that colour, not its neighbour: write its hex down and hold most of the area to it, lights and shades included. Otherwise take them from the subject and from what these people are trusted for. Cream paper with a serif and terracotta, navy with mint, and purple to blue say nobody chose.

Then read the one reference that fits (two at most):

| The picture is | Read |
|---|---|
| a scene, place, person, animal, object, isometric | references/scenes.md |
| meant to look real: product shot, food, portrait, material, silk, abstract light | references/lifelike.md |
| a poster, card, cover, social graphic, anything with words | references/words.md |
| a logo, icon or sticker | references/marks.md |
| an explainer, diagram, numbers as a picture | references/explainers.md |
| to look printed or handmade | references/print-looks.md |

## 2. Write the page

- One HTML page that fills its viewport exactly: `html,body{margin:0;width:100%;height:100%;overflow:hidden}`. Nothing loads from the network. The kept picture has two pixels to each CSS pixel, so size a canvas at twice its CSS size.
- Use the medium that suits the job: SVG for shapes, marks and diagrams; canvas 2D for texture, crowds of small things and paint; a WebGL2 fragment shader for real light, cloth, water and glass. Mix them: a canvas ground, SVG subject, HTML type on top.
- Draw back to front. Build a thing that repeats (a window, leaf, person, crate) as a function with a size, a pose and a seed. Seed all randomness with a small generator, so a fix changes only what you meant to change.
- Name what a person could point at, since they click a thing to change it. Each is one group with `data-part` in the words they would use, inside the thing it belongs to: `<g data-part="T-shirt">` within `<g data-part="boy">`. Its shadow, folds and pattern go in its group, and its colours are CSS variables at the top of the page (`--shirt`, `--shirt-shade`). Pieces of one thing that are drawn apart, such as a shirt and its sleeves, take the same name: nobody asks to change a sleeve. Eight to twenty names in all. For a thing drawn on a canvas or in a shader, lay a clear SVG shape of its outline over it, `fill="transparent"`, with the name.
- Work out positions by arithmetic from named points (`hip`, `knee`, `rim`), never by eye. Parts that touch share a point, and are drawn in the order they lie: wheel, arch, body; handle, palm, fingers. Seams, stripes, grips and labels are clipped to the shape they sit on.
- Code leaves its own marks, and they are what gives a good picture away. A highlight is one narrower stroke along the same path, never a row of short ones. A stroke has round ends and bends no tighter than its own width. A filter that roughens edges runs on artwork bigger than the page, or the borders come out in flecks. Sunlight and soft shadow are blurred, not sampled with noise.
- If WebGL2 is missing or drawing takes seconds, draw in slices and set `window.drawing` to a promise that resolves at the end.
- Put every script inside a block, `{ … }`: `top`, `name` and `status` already exist at the top level, and declaring one again stops the page.
- These typefaces are always there by name, with no setup: Archivo (weights 100 to 900, `font-stretch` 62% to 125%), Bricolage Grotesque, Jost, Fraunces, Bodoni Moda, EB Garamond, Ultra, Rubik Mono One, Poiret One, Fredoka, Caveat, Yellowtail, JetBrains Mono. Any other falls back to a plain one.

## 3. Look, then fix

DrawPicture tells you what a stranger sees, three times at most. Take it in this order and stop when it is right:

1. **Does it read?** If the subject isn't plain at once, redraw its outline. No shading saves a wrong silhouette.
2. **Does everything that should meet, meet?** Go through the places where two things touch: head and neck, hand and tool, foot and ground, string and knot, lid and jar, reflection and what it reflects. For each, know which is in front, what passes behind and where the shadow of the contact falls. If you can't say, redraw the join; a gap, a strap tied to nothing or a hand beside its handle is what a client sees first.
3. **What makes it look cheap?** Fix the one weakest thing with a real change: bigger subject, stronger light, fewer elements, better type. Not another texture.

Fix the worst one to three things with `edits`, and keep what works. The last pass takes away: an effect nobody would miss comes out, and so does any mark you couldn't name: a hairline, a stray ring, a stitch past its edge, steps along a curve, one shape showing through another. If a part won't come right, simplify it or hide it behind something. Then `finish`.

## Changing a picture that was kept

It is their picture: the change they asked for, and nothing else, is different. Open its page with `drawing` set to its published_id. Find the parts named and edit only their lines, colour variables first; never write the page again, and leave every seed, size and position alone. A new shape takes the old one's place, scale, light and hand. `changed` says how much of each part moved: a part they didn't name belongs at 0, but for a shadow or what was uncovered. If one moved, undo what moved it. Then `finish`, in one or two draws.

## 4. What gives it away

- Every shape one flat fill, or one even black outline round everything.
- A small whole subject floating in the middle of nothing.
- Glow blobs, glass cards, sparkles, stray dots, confetti and grain with no cause.
- Small spaced capitals above a title, arrows and pills that state no fact, invented figures, a slogan nobody asked for.
- Things that touch the ground with no shadow where they meet it.
- A texture laid over everything. Each belongs to one material and follows its form; what a stranger couldn't name from a small piece of it comes out.
- The way it would be shown rather than the thing itself: a page fold, a mockup's shadow, a frame.
- Perfect repetition: identical trees, evenly spaced clouds, mirrored halves.

Use the words the user gave, exactly. Add only what the picture needs to work. A real company's logo is never redrawn: set its name in type. If only a photograph would do (their own product, a real person), draw the best version you can and say so in one line.
