# A ChatGPT plan makes its own pictures

Status: accepted (2026-12-22). Amends `2026-12-07-the-user-picks-who-makes-atlass-pictures.md`,
`2026-12-22-a-claude-atlas-draws-pictures-in-code.md` and
`2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md`.
Amended by `2026-12-22-every-model-draws-pictures-in-code.md` (the plan makes the photographs, and
Atlas draws the rest), which `2026-12-23-an-image-model-makes-the-picture-where-there-is-one.md`
turned back: the plan makes every picture unless a drawing is asked for.

Someone whose Atlas runs on their ChatGPT plan, with no API key, got a setup card every time they
asked for a picture. Their plan already includes one: Codex has a picture tool of its own, which
Atlas starts it without.

## What OpenAI says (read 2026-12-22)

- **It is in the plan.** "Built-in image generation uses `gpt-image-2` and counts toward your
  general Codex usage limits" (learn.chatgpt.com/docs/image-generation). A turn with a picture uses
  the limit 3 to 5 times as fast as one without, and past the limit it uses credits on plans that
  have them. "The Free plan doesn't include built-in image generation in Codex"
  (learn.chatgpt.com/docs/pricing). The feature table there lists Plus, Pro, Business and
  Enterprise and has no Go column; Codex's own code withholds the tool from Free alone.
- **An app like Atlas may use it.** "If you've built a local or open-source application using Codex
  app-server authentication, you can continue using it, though we recommend migrating to Sign in
  with ChatGPT" (learn.chatgpt.com/docs/app-server, Auth endpoints). Atlas is Apache-2.0 and drives
  the user's own Codex on the user's own computer.
- **A hosted service may not.** The same paragraph: "App-server authentication has never been
  permitted for commercial or hosted services."
- **The newer route has no pictures.** Sign in with ChatGPT's preview limitations
  (developers.openai.com/siwc/token-sharing-open-source/preview-limitations) list image generation
  as unsupported, through app-server too. Atlas doesn't use that route; moving to it today would
  lose this.

## Decision

- **With no image model set up, a profile whose chats run on the user's ChatGPT plan has the plan
  make the picture.** `GenerateImage` stays the one way in and publishes the picture as any other.
  An image model in use still makes them, on this plan too, and a chat on Claude still draws.
- **A Codex of its own makes each one** (`harness/plan_pictures.py`), as a web search on the plan
  has: read-only, keeping nothing, in an empty folder, with every tool of Codex's own off but
  `image_generation`. The Codex that runs the chat still has none. An item of any other tool ends
  it.
- **Atlas takes the picture the moment Codex has it** and ends Codex there, so the plan pays for no
  closing words.
- **Reference pictures go in as files in that empty folder**, five at most, Codex's own limit.
  Codex names the files it read (`inputImages`); a picture made from any other file, or not from
  the ones given, isn't kept.
- **Codex's own copy goes.** It saves each picture under `generated_images/<thread>` in its folder;
  Atlas deletes that thread's folder once Codex has ended, and nothing else there.
- **On ChatGPT Free the Model setup card shows, as before.** Codex names the plan before a turn
  starts, so none is spent. `image.get` says whether the plan makes pictures (`on_plan`), asking
  Codex at most every ten minutes.
- **Only a self-hosted Atlas does this**, checked in code (`codex_subscription.may_make_pictures`).
  The chats themselves are kept off a plan on a hosted profile only because Codex isn't installed
  there; nothing in code refuses it.
- **It costs nothing in dollars**, so nothing is held; the call is in the run's Trace as an `image`
  call on `gpt-image-2` at $0.
- **Make and Settings say so.** Make asks for no setup and says the plan makes pictures and that
  each uses more of its limit than a message; Settings › Models › Image names the plan as what
  makes them.

## Considered options

- **Switching the picture tool on in the chat's own Codex.** The picture would come from a tool
  Atlas didn't run: no action decision, no published file, no reference pictures by id, and two
  ways to ask for one.
- **Calling ChatGPT's picture endpoint ourselves** with the sign-in Codex keeps. Atlas never reads
  that sign-in, and the endpoint isn't documented.
- **Letting a Claude profile use a ChatGPT plan kept as backup.** Left out: the user chose that plan
  for when Claude is at its limit, not for pictures.

## Consequences

- **The shape is asked for in words.** Codex's tool has no size or ratio setting (it sends `size:
  auto`), so a 16:9 picture depends on the model following the words. The other providers are sent
  a size.
- **Codex's tool can read any picture on the computer by its path.** The instructions allow only
  the paths given, and Atlas keeps nothing made from another, but by then OpenAI has been sent it.
- **Why a picture failed is ChatGPT's own sentence**, since Codex gives the app no reason but its
  picture limit.
- Proven with the real Codex 0.172.0 and 0.179.0 against a stand-in for OpenAI: the tools the model
  is offered, a new picture, one made from two pictures, one made from a file it wasn't given, a
  refusal, a limit, and Free.
- **The picture tool was tried on a real Pro plan** (2026-12-22): Codex's own `image_gen.imagegen`,
  given the prompts Atlas's requests ask for and no option but a reference picture, made four in 11
  to 21 seconds each. 16:9, 9:16 and 1:1 all came back in shape (1672 by 941, 941 by 1672, 1254
  square), a poster's words were spelled as asked, and the one made from the first kept its scene.
  Together they moved the plan's weekly limit by less than a percent.
- **Atlas's own request hasn't run on a signed-in plan yet.** The first confirms that the model
  follows Atlas's instructions to Codex, and shows what a real limit looks like.
