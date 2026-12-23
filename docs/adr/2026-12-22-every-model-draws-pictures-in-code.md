# Every model draws pictures in code, and says what it added

Status: accepted (2026-12-22). Amends `2026-12-22-a-claude-atlas-draws-pictures-in-code.md`,
`2026-12-22-a-chatgpt-plan-makes-its-own-pictures.md` and
`2026-12-07-the-user-picks-who-makes-atlass-pictures.md`.
Amended by `2026-12-23-an-image-model-makes-the-picture-where-there-is-one.md`: a paid ChatGPT plan
makes every picture unless a drawing is asked for, and the comparison below came from a judge that
couldn't see detail.

Atlas drew pictures in code on Claude alone, since the other companies sell image models. That left
someone on a Gemini key with a setup card, and someone on a ChatGPT plan with a picture whose parts
they couldn't click. Which AI account a person has shouldn't decide whether Make works. Given the
same skill and eight requests, ChatGPT and Gemini drew pictures worth keeping too
(`evals/drawn-pictures/README.md`).

## Decision

- **Every model draws** (`model_keys.can_draw`) but one on the user's own server, which is small and
  slow enough to be sent the slim prompt: it would take many minutes over something nobody would
  keep. There the setup card shows, as before.
- **`GenerateImage` stays the one way in and picks who makes each picture:**
  - the user's word goes first: "draw it in code", or "use the image model" (`made_by`);
  - an image model the user picked in Settings makes theirs;
  - with none, Atlas draws. On a paid ChatGPT plan, a picture that must pass for a photograph, shows
    a face or hands close up, or is made from the user's own pictures is the plan's instead
    (`like_a_photo`), since that is what drawing in code does worst. ChatGPT Free and a hosted Atlas
    have Atlas draw those as well.
- **Make offers the choice where there is one** ("Made by"): the image model or Atlas's drawing, and
  on a ChatGPT plan Atlas picks unless told. It goes in the ask as words, as the shape does.
- **A picture says which facts nobody gave.** A drawing's words are real text, so the desktop app
  sends them with the picture (`picture.render`'s `words`), and the engine finds the lines with a
  figure, a date or an address that is nowhere in the user's own words (`tools/picture_facts.py`).
  The model is told to take each out unless it looked it up or worked it out from theirs, and to say
  so if one stays. Make lists what stayed under the picture, each a press away from going, until
  the user says it is right. The user's words are read generously (5:30pm is 17:30, 14/3 is 14 March),
  since being told Atlas made up what they typed is worse than a miss.

## Considered options

- **An image model as the default wherever there is one**, ChatGPT plans included. Blind, Claude's
  drawings beat Gemini's image model on 8 of 11 requests and lost the 3 that look like photographs, a drawing's
  parts can be clicked, and it uses less of the plan's limit.
- **Asking a model whether a fact was invented.** Another call, and another judge that can be wrong.
  Comparing words found every invented figure in 69 earlier drawings and flagged nothing else.

## Consequences

- Names and claims in plain words aren't checked, nor words painted on a canvas or drawn as shapes.
- How well a picture is drawn now depends on the user's model. The skill, the looks and the checks
  are the same for all.
- Gemini's free tier counts calls, and a drawing takes about six to ten.
