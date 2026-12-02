# What changed from the captured text

The text is the 'humanizer' skill of Grok Bot's marketplace template follow-through-agent, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "- Match the installer's greeting, CTA, punctuation, and sign-off when real samples exist." → "- Match the user's greeting, CTA, punctuation, and sign-off when real samples exist; GetUserVoice reads them from the user's sent mail." — The installer was the person who set the bot up, the user in Atlas; Atlas learns the user's voice from their sent mail with GetUserVoice.
- "- Keep external communication and system updates in draft form until the user confirms the exact action." → "- Keep external communication in draft form: it goes out only through its send review card. Make no system update the user didn't ask for." — Atlas sends through the send's review card, not on a yes in the chat, and makes the system updates the user asked for without another confirmation (docs/adr/2026-10-15-requests-authorize-ordinary-work.md).

## Frontmatter

- `name` is humanizer, Atlas's name for the template's 'humanizer'.
- `description` was rewritten: the template's ("Make drafts sound natural and specific while preserving every sourced fact, number, commitment, and uncertainty.") didn't name the AI writing tells that sequencer's, product-marketer's and webby's passes, merged in, cut; Skill finds a skill by its description.

## Merged: sequencer's `humanizer`

Sequencer's humanizer is the same pass for outbound drafts with a richer Cut list. Its announced structure, hedge stacks, copula avoidance, inflation words, uniform blocks and self-reference join the Remove list; its thin-evidence marker and its "nothing needed changing" line join the rules they extend.

## Added

- "- If a line is weak because the evidence is thin, mark it `[needs source]` and say so; never add a claim to make a sentence land better." — Sequencer's rule for a weak line, the one place its Rules go beyond the base's.
- "- Announced structure: "here is what I found," "two things," "let me break this down" - Hedge stacks: "might possibly," "could potentially." One hedge or none. - Copula avoidance: "serves as," "stands as," "boasts." Use is and has. - Inflation: comprehensive, robust, seamless, powerful, supercharge - Uniform paragraph blocks and symmetrical fake balance - Assistant self-reference and any mention of how the draft was produced" — Sequencer's Cut list items the base lacks, in the base's Remove list (the manifest's note: copula avoidance, hedge stacks, announced structure).
- "If nothing needed changing, say so in one line rather than rewriting for the sake of it." — Sequencer's Output rule for a draft that is already fine.

## Not taken

- "The last pass on any outbound draft, run after outbound-voice has produced it. Outbound-voice decides what the copy says and whose voice it is in." — outbound-voice is sequencer's own skill, merged into cold-outreach; the humanizer runs on any draft.
- "Em dashes and semicolons. Use a comma, a period, or the word and." — The semicolon ban is one template's house style; the base's dash rule stays.
- "Prefer the user's own confirmed voice card over any general notion of good writing." — The base says the same of a voice sample; the voice card is sequencer's own.
- "## Keep - The useful point first. - Plain verbs and varied sentence length. - One clear ask. - Uncertainty said once, plainly." — Sequencer's Keep list; the base's Default voice already says it.

## Merged: product-marketer's `anti-slop`

Product Marketer's anti-slop pass overlaps the humanizer's lists. Its dash-substitute rule, its slop phrases and marketing verbs, its banned sentence shapes with their strip test, its positioning tells and its read-aloud check come in; what the base already says, and the lines about product-marketer's own skills and voice profile, don't.

## Added

- "Not the double or triple hyphen standing in for one either: use a period, a comma, a colon or parentheses, or write two sentences." — Anti-slop's first hard rule, which also catches the hyphens a dash ban leaves.
- "- Slop on sight: "please don't hesitate," "just circling back," "Great question," "As an AI," "Whether you're...," "It's worth noting," "Think of it as...," "Short answer:," "Bottom line:," "In short," - Empty marketing verbs and adjectives: leverage, unlock, empower, streamline, cutting-edge, best-in-class, next-generation - Question echoes ("Regarding your question about...") and validation then delivery ("your read is right, and here is...") ## Banned shapes, including close variants - Contrast couplet: "it's not X, it's Y," "this isn't just X, it's Y," "rather than X, we Y" - Cleft emphasis: "it's exactly X," "what we're really doing is," "that's precisely why" - Alignment theater: "that's exactly what we're solving," "you've hit on something," "this is the problem we're built for" - Earnest importance: "here's why this matters," "the key insight is," "what this really means," "the reality is" - Empty reassurance: "you're in good hands," "we've got you covered," "rest assured" Test: strip "exactly," "precisely," "really," "incredibly," "that's the thing," "here's why." If the sentence collapses, delete it. If a fact remains, keep only that fact. ## Positioning copy Cut these unless the source already uses them and the user wants them kept: - Category poetry with no concrete claim ("reimagine," "transform how teams," "the future of") - Feature lists dressed as benefits with no who and no when - Competitor digs that invent a weakness. Only contrast on verified points. - Slogan stacking, three taglines fighting over the same line Prefer: who it is for, what changes for them, the proof you have, and one clear wedge against the alternatives. ## How to cut - Read it aloud. If it is trying to convince or to sound impressive, flatten it. - Never flatten a rule the user set because it reads unusual." — Anti-slop's slop list, banned shapes, strip test, positioning tells and read-aloud check, which the base lacks; the humanizer is Atlas's one style pass (the manifest's note).

## Not taken

- "Use as the last step of every drafting or revising pass. draft-copy and copy-review both end here, and the setup test drive runs it before showing anything." — draft-copy, copy-review and the setup test drive are product-marketer's own skills and setup.
- "Never invent a fact. No names, numbers, prices, quotes, customers, logos, metrics, or claims that are not in the source. A gap stays a visible gap, `[need: metric]`, never filled with a plausible invention." — The base's Preserve meaning says the same, with its needs-input markers.
- "Keep their voice. An edit tightens, a rewrite rebuilds in their register. Do not sand everything into generic smooth." — The base's voice-sample rule covers it.
- "Check the voice still matches the voice profile, not generic LinkedIn." — The voice profile is product-marketer's own; the base matches the user's real samples.
- "Return the copy ready to paste. Do not narrate the anti-slop pass unless the user asked for a change list." — The base's Return says the same.

## Merged: webby's `Strip AI-isms`

Webby's kill list is a near-duplicate of the humanizer's. Its puff words, negative parallelisms, bold takeaways, weasel phrases and chatbot residue join the Remove list, and its rule against synonym swaps and its field guide join How to cut; its urgent-explainer voice and on-camera test are one creator's and stay out.

## Added

- "- Puff and significance filler: pivotal, testament, underscore, delve, tapestry, landscape (abstract), vibrant, meticulous, fostering, showcasing, indelible mark, evolving landscape - Negative parallelisms: "not only X, but Y" - Boldface "key takeaways" and inline-header bullet lists - Weasel attribution: "observers note," "broader debates" - Chatbot residue: "Certainly!" and knowledge-cutoff disclaimers" — Webby's kill list items the humanizer lacks (the manifest's note).
- "- Prefer deletion over synonym swaps that keep the same filler structure. Swapping buzzwords while keeping a hollow structure is not a fix. - Field guide: [Wikipedia:Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing)" — Webby's process rule and its field guide.

## Not taken

- "Urgent explainer with stakes. Concrete nouns. Specific numbers/names when known. Short sentences. Use the owner's display name, not a full legal name unless legally required." — One creator's voice (the manifest's note); the humanizer follows the user's voice.
- "Read aloud test: would the owner say this on camera?" — One creator's on-camera test (the manifest's note); How to cut keeps a read-aloud check.

## Description

- `description` rewritten in Grok Bot's built-in pattern (the moment, what it comes before, the neighbouring skill by name): it opens with anti-slop-pass's "Use when…" wording, which folded in here, the developer's decision (2026-11-04, .scratch/verification-2026-11-03/phase-d/decisions.md; issue 64).

## Merged: human-copywriter's `Anti-slop pass`

Atlas first imported it on its own as `anti-slop-pass`, a duplicate of this pass (both claimed every draft before you show it). It folded in here by the developer's decision (2026-11-04, .scratch/verification-2026-11-03/phase-d/decisions.md; issue 64): its "Use when" wording leads the description, and its spoken-prose rewrites, examples and edit-a-draft rule come in; its cut list was already this skill's Remove list.

## Added

- "1. One idea per sentence. Break anything that needs a comma to stay standing." — Its four spoken-prose rewrites, as captured.
- "2. Vary the length. Two long sentences in a row get one of them cut in half." — The same.
- "3. Active voice and a real subject. Somebody does something." — The same.
- "4. Read it aloud in your head. Anything you would not say to the person, rewrite." — The same.
- "After: "It does the repeat work for you, so your team stops doing it by hand."" — Its first before and after, as captured.
- "After: "Checking in on the Q3 partnership. Got 20 minutes this week?"" — Its second before and after, as captured.
- "When you run this inside the `edit-a-draft` skill, be stricter about the user's own phrasing. Cut the slop, leave the quirks." — Its last rule, as it was renamed when imported.

## Not taken

- "Run this on anything before it leaves your hands, including a draft the user says is already fine." — The description says it runs on every draft.
- "Em dashes, en dashes, and semicolons. A period or a comma does the job." — The semicolon ban is one template's house style; the dash rule is already here.
- "The hard rule: this pass changes wording, never meaning." — Preserve meaning says it.
