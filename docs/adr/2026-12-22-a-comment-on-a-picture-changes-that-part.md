# A comment on a picture changes that part and nothing else

Status: accepted (2026-12-22). Builds on `2026-12-22-a-claude-atlas-draws-pictures-in-code.md`.

Asked to change a picture, people expect the same picture with that one thing different: the same
boy, in a red T-shirt. Image tools teach the opposite, since they paint the picture again. Google's
Nano Banana 3 and its Pics editor went furthest (click a part, type in a small box, queue a few
notes, apply once), and their own documentation still says pixels outside the change can shift.

A picture Atlas draws in code is already made of separate things. What was missing was a way to
point at one, and proof that the others stayed.

## Decision

- **The page names its parts.** `DrawPicture` and the `drawing-pictures` skill have the model put
  `data-part`, in plain words, on each thing a person could point at. A thing drawn on a canvas or
  in a shader gets a clear shape over it with its name.
- **The desktop app says where each part is** as it draws (`picture.render`'s `parts`): a grid of
  200 cells on the long side with the named part on top at each, read through anything unnamed. A
  grid, not outlines: it is the same few kilobytes for an SVG, a canvas and a shader, it knows what
  is in front, and the same grid measures a change. It is kept as the picture's second hidden copy.
- **A picture is the third thing a pinned comment can sit on**, after a Doc and a Canvas
  (`PictureReviewComment`): where they clicked, the part there, and what to change. Comments queue
  and go together. The model is told the picture, the part and the place, and to edit those parts'
  lines alone. What is said of a picture (the comments, the note half written, the words) and the
  change under way are kept for that picture as long as the window lasts, so several pictures can
  change at once and leaving Make loses nothing (`desktop/src/renderer/app/make/asides.ts`).
- **What else moved is measured, not promised.** On every draw of a change, `DrawPicture` compares
  it with the picture the user has and answers how much of each part differs (`changed`), so a
  T-shirt that also moved the face is caught before the user sees it. Cells on the line between two
  parts are left out: they show both, and blamed the one that hadn't changed. A part too thin to
  have an inside, such as a kite's string, is only named as differing.
- **A plain click opens the comment, and a right-click does the same.** No tool we studied
  documents a right-click, so nothing depends on finding it. The parts are listed under the picture
  as keys, for the keyboard and for things too small to hit.
- **A picture an image model made takes comments too**, by place alone: it goes back to that model
  as a reference with what to change and where. Nothing is measured there, because it is painted
  again.
- **The wait shows the drafts.** A picture takes minutes, so Make shows each draft as the picture is
  drawn, and the parts of a change's draft in place. The desktop asks for them again while a make is
  under way (`src/renderer/api/picture-drafts.ts`, registered in `READS_AGAIN` in
  `desktop/lint/config.mjs`), and stops when it ends or a read fails. A draft names the job that
  drew it, so a new change never shows what the last one drew.

## Considered options

- **A layers panel**, as in a design tool. People who ask Atlas for a picture think in things, not
  layers; the word appears nowhere.
- **Changing colours and words with no model call.** Right for a colour, and the variables the
  skill asks for make it possible later. Left out until we see which changes people ask for most.
- **An outline for each part.** Sharper on screen, but clipping, masks, canvases and shaders have
  none to read.
