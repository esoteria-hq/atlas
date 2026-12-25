# OpenRouter connects by signing in, and Atlas draws while it has no credit

Status: accepted (2026-12-23). Amends `2026-12-07-the-user-picks-who-makes-atlass-pictures.md` and
`2026-12-23-an-image-model-makes-the-picture-where-there-is-one.md`.

Someone whose Atlas runs on Claude alone has no image model, and Atlas draws their pictures in code.
Beside today's drawings an image model's are far ahead for photographs and people
(`evals/drawn-pictures/README.md`), and the way to one was to find a provider, make a key and paste
it. No free route held up: open models that fit a laptop misspell words, and Google's image models
have no free tier.

## What OpenRouter says (read 2026-12-23)

- **An app needs no registration** (openrouter.ai/docs/guides/overview/auth/oauth). Its page takes a
  return address on `localhost` at any port, a PKCE challenge, a state, and a limit and a label to
  fill in; the browser brings back a code, good for 10 minutes and once, which
  `POST /api/v1/auth/keys` trades for a key of the user's own.
- **A no comes back without the state.**
- **A made-up code** is answered 400 "Invalid code", or 403 "Invalid code or code_verifier" for one
  shaped like its own (asked 2026-12-23).
- **$5 of credit costs $5.80 by card** before tax (openrouter.ai/docs/faq).
- **402 means three things** (openrouter.ai/docs/api_reference/limits), told apart by `limit_source`:
  the account is out of credit, the key has spent its own limit, or too much is in the making at
  once for a small balance, which passes by itself.

## Decision

- **OpenRouter connects by signing in, wherever an image model is missing:** Make's line under the
  box, a chat's Image model card and Settings › Models › Image, through one window
  (`app/connectors/ConnectOpenRouter.tsx`). Pasting a key stays. Someone whose ChatGPT plan makes
  their pictures isn't offered it in Make or a chat.
- **The user hears the price before they leave**: what a picture costs, that they pay OpenRouter from
  an account with credit on it, and what $5 of credit costs and buys. The price a picture comes from
  the model's own row in `image_models`, so another model changes one place.
- **The model is Nano Banana 2.1, the one Atlas already asks OpenRouter for.** Meta's Muse Image 2
  costs a third as much and is level with it in public votes, but nobody has tried it on our briefs.
- **It comes back to the address every sign-in does** (`/oauth/callback`), its state and verifier kept
  as a connection's are (`sign_in_flows`), good for an hour and once. `SignIns` hands it to
  `api/image_sign_in.py`, which trades the code. With Atlas on another computer the app's relay takes
  the return, as for the others; over plain http with no relay it says to paste a key.
- **The key goes where a pasted one goes** (`provider_keys`), before Atlas asks OpenRouter anything
  about it, since it is the only copy. No answer, page, log line or Trace holds it or the code.
  OpenRouter's model makes the pictures only when nobody else does.
- **A key already there is never replaced.** Video, audio and the Decision model may be using it.
  Signing in is refused while there is one, and a browser that comes back after one was pasted makes
  no second key.
- **Pressed twice, either page connects**, and the other then makes no key.
- **A no ends the wait on screen and nothing else.** With no state, any web page could send one, so
  the sign-in itself still counts if the user approves after all. The gateway, which can't tell whose
  it was, says nothing was connected.
- **The limit filled in is $5**, which the user can change on the page.
- **Out of credit, Atlas draws the picture** and says so in one line, with the page that puts it right:
  OpenRouter's credit page, or its keys page when the key's own limit is spent, which more credit
  doesn't lift. Someone who asked for an image model by name is told instead. Each picture asks
  OpenRouter first, since a 402 costs nothing, so credit added is used at once.
- **What OpenRouter last said of the credit is kept in memory.** An account that never bought any
  shows in its key's own read, so that is asked again while Make or Settings shows the line; one that
  ran out shows only in the next picture, and its line says what happened to the last one.
- **The desktop asks again on a timer in two cases** (`src/renderer/api/image.ts`, in the lint's
  `READS_AGAIN`): every 3 s while the user is on OpenRouter's page, as a connection's sign-in does, and
  every 10 s while an account has never bought credit. What changes either is in the user's browser,
  where Atlas hears nothing.

## Considered options

- **OpenRouter's page with no return address**, which shows the code for the user to paste. That is
  the copying this removes.
- **Atlas paying for the pictures.** Anyone running Atlas themselves would need an account for it, and
  the code is public.
- **A smaller open model as a free download.** Good at photographs alone, 6.7 GB, and untried on a
  real Mac; left for later.
- **Keeping what OpenRouter said of the credit in the database.** A restart costs one free 402.

## Consequences

- **Nobody has completed a real sign-in or made a real picture this way.** The page, the return and
  the exchange are as OpenRouter's docs say; only its answers to made-up codes and keys were asked
  for. What a no brings back, and what a new account is told at its first picture, are the least
  certain.
- A user who adds credit after spending the key's $5 is still refused until they raise its limit; the
  line says so.
- OpenRouter shows a self-hosted Atlas as `localhost:<port>`, since it names an app by its return
  address. The window says to expect that.
