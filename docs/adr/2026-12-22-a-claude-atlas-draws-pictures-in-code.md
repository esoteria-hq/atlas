# A Claude Atlas draws pictures in code

Status: accepted (2026-12-22). Amends `2026-12-07-the-user-picks-who-makes-atlass-pictures.md`.
Amended by `2026-12-22-every-model-draws-pictures-in-code.md`: every model draws, not Claude alone.
Amended by `2026-12-22-a-chatgpt-plan-makes-its-own-pictures.md`: a chat on a paid ChatGPT plan has the
plan make the picture, in place of the setup card.

Anthropic makes no image model, so a user whose Atlas runs on Claude and who has no other key got
a setup card every time they asked for a picture. Current Claude models draw well in code: SVG,
canvas and shaders, drawn once to a still picture, give posters, logos, scenes, explainers and even
lifelike objects at the cost of a chat turn.

## Decision

- **With no image model set up, a chat on Claude draws the picture itself.** `GenerateImage` stays
  the one way in: with no model in use it answers a Claude chat (`model_keys.runs_on_claude`: the
  user's Claude plan, or their own key on a Claude model) to read the `drawing-pictures` skill and
  call `DrawPicture`, and puts up no setup card. An image model the user picked still makes their
  pictures, on Claude too. A chat on any other model keeps the setup card: those companies sell
  image models.
- **`DrawPicture` takes a page, not a description.** The model writes one self-contained HTML page;
  the tool draws it, has it looked at, and answers what was seen. Edits change the page in place,
  so a fix doesn't send it all again.
- **The user's desktop app draws it** (`picture.render`, built in beside `canvas.render`), in an
  offscreen, sandboxed window under the sealed policy, which loads nothing. Everyone who uses Make
  has that app open; a self-hosted Atlas with Atlas's Chrome alone has no Shell to draw in. With no
  desktop app on the line the tool says to open one.
- **Fresh eyes look, three times at most.** A side look (`look_at`) with an art director's
  instructions sees only the picture and the request. The first critic never once said a picture
  was ready, so the count is the tool's, not the model's. A page whose script stopped is
  neither looked at nor kept.
- **The page is kept as the picture's hidden copy** (`published_files.copy_of`), so a later chat
  opens the same drawing by the picture's id and changes it. Deleting the picture deletes it.
- **Thirteen typefaces ship with the desktop app** (`desktop/resources/picture-fonts`, 780 KB, SIL
  OFL and Apache-2.0, none with a reserved name) and go inside a page that names them. Without them
  every poster fell back to a system face, a different one on each computer.
- **Make says so.** Where Atlas draws, Make asks for no setup, and one line under the box says it
  draws in code and where to add an image model for photos.

## Considered options

- **Shell on the cloud computer with a headless browser.** No new method, but nothing for the many
  users without a cloud computer.
- **A Canvas saved as a picture.** Its compiler refuses the free colour and raw script a picture
  needs.
- **Showing the model its own picture** in the tool's result instead of a look in words. Tool
  results are text on every transport; a separate look is also what the evidence favours.
- **`Page.captureScreenshot`** for the picture: it leaves out canvases drawn on the graphics card.
  `capturePage` keeps them.

## Consequences

- The skill is what quality rests on, so a change to it, to the critic or to the look count is
  measured with `evals/drawn-pictures` first.
- A picture takes about one to eight minutes, most of it the model thinking before its first draft.
  Asking it to hurry made worse pictures (13 of 18 blind pairs), so the skill doesn't.
- People and hands close up are where drawing in code is weakest (1 of 32 passed every mark), and a
  real photograph is beyond it: Make's line says where to add an image model for those.
- Rewording the skill has stopped paying. A rewrite that gained 29 points on the briefs in view
  gained nothing that could be told from chance on three sets it had never seen, so the first skill
  stayed (`evals/drawn-pictures/README.md`). The next gain is likely in what the tool can check for
  itself, such as a figure the user never gave.
- A computer with no graphics card may offer the page no WebGL; the page's error comes back and the
  model draws it another way.
