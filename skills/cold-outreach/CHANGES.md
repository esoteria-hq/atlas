# What changed

This package is Atlas's own adaptation of the sources SOURCE.json lists. Template skills from Grok
Bot's marketplace were merged into it (`.scratch/template-skills/spec.md`, "Merges"; SOURCE.json
lists each, `merged`): their useful lines folded in, in this package's style, and the rest left out.
Every addition below is quoted with where it came from; every line left out of a merged skill is
named with why. Lines false about Atlas never came in: the template's own bot, its folders and
setup file, teammate bots and their delegation contract, its widgets, and approvals by a yes in the
conversation (Atlas's review card for a send instead).

## Deleted

Nothing was deleted. Atlas's own text is unchanged; the merges only add to it.

## Merged: pg's `Draft a first touch`

Added as references/first-touch.md, as the note says: the no-invented-facts rule, the shape by channel and the words to avoid.

- SKILL.md's Procedure gains a sentence pointing at references/first-touch.md.

## Added

- "Draft only from a researched row: a confirmed title, and a hook or a clear company reason. Send a row without them back through research first." — "Never draft from a row that is not enriched. Send it back through research first."
- "Every factual claim in the draft traces to a field in the row that carries a source URL. If it is not in the row, it does not go in the message." — rule 1
- "Never invent a mutual connection, a shared school, a customer of theirs, a number, a quote, or a conversation that did not happen." — rule 2
- "Claims about what the user sells come from the user's own words and their approved proof only. Never upgrade them and never name a customer they did not clear." — rule 3
- "Never write "I saw your post" unless the row holds that post and its link. Name the specific thing, never the category." — rule 4
- "Thin row, short message. No hook means three sentences on the company reason and nothing personal." — rule 5
- "List every source URL under the draft so the user can check each claim in one click." — rule 6
- "These are defaults; the user's own instructions win." — this skill's rule that explicit tone and length instructions override stylistic defaults
- "Email. Subject in sentence case, five to seven words, no title case and no question mark. Body under 90 words. First sentence carries the hook and its link, or the specific company reason. Second names the offer in the user's words. One question as the close, on its own line, and it asks for the user's chosen ask." — Shape by channel
- "LinkedIn note. Under 250 characters. The hook and one question, nothing else fits." — Shape by channel
- "X DM. Under 500 characters, looser, same rules." — Shape by channel
- "LinkedIn notes and X DMs are text in chat for the user to paste. Match the user's voice when you have a sample: keep their sentence length and their capitalization habits." — Atlas sends neither; and its voice-matching line
- "Avoid by default: em dashes, semicolons, emoji, exclamation points, "I hope this finds you well", "I work with companies like yours", "quick question", "circling back", and any adjective you cannot back with a number or a named example." — its banned list, as a default the user's instructions override
- "Return the draft, its source links, and one line on what you left out and why. A draft is not a send: when the user wants it in their mailbox, save it unsent with `SaveEmailDraft` and say it is waiting there. A send goes through its review card." — Output; Atlas saves the draft with SaveEmailDraft, and a send goes through its card

## Not taken

- "Set status to drafted." — the bot's own sheet column
- "Save under the prospecting folder." — the template's own bot and its folders, which Atlas lacks

## Merged: pg's `Draft a follow-up`

Into references/sequence-quality.md, as the note says: the four-touch cadence as a default and its rules, as "Follow-ups".

## Added

- "When the user sets no cadence, the default is four touches and no more:" — "The cadence, four touches and no more", made a default since touch count is configurable here
- "The opener." — touch 1
- "Three or four days later, a new angle. One useful thing: a link that helps them, a one-line read on something in their world, or a smaller ask. Not a nudge about the first message." — touch 2
- "Eight to ten days later, a lower door. A short written answer, a two-minute recording, or a pointer to whoever owns this instead of them." — touch 3
- "Two to three weeks later, a clean close. Say you will stop, offer one last useful thing, and ask whether this is a no or a not now. No guilt, and no tally of your attempts." — touch 4
- "Draft a follow-up only after the previous touch is confirmed sent: a send receipt, the sent message, or the user saying so. Never assume a message went out." — "Only run this on a row the user marked sent. Never assume a message went out."; a send receipt counts too
- "Never mention how many times you have written, except in the close. Each touch is shorter than the last, and the close is two sentences." — rules 2 and 3
- "Re-check the hook before touch 2. Something new since the opener beats anything you planned." — rule 4
- "A reply of any kind ends the sequence; handle it with reply-handling. A no stays a no." — rule 5 and its closing line

## Not taken

- "Update next_step and last_touch_on." — the bot's own sheet columns
- "Save under the prospecting folder." — the template's own bot and its folders, which Atlas lacks

## Merged: sequencer's `outbound-voice`

Into references/sequence-quality.md, as the note says: training the voice from wins, the thin-scan rule and the touch arc, as "The user's voice". Atlas's GetUserVoice reads the style it learned; these rules cover a thin or missing one.

## Added

- "Read the learned style with `GetUserVoice` before drafting. Where it is thin or missing, learn from the user's wins: sent outbound plus threads with a positive reply or a booked meeting, weighting recent booked meetings highest and confirming them against the calendar when one is connected. Prefer real prospecting mail over internal notes, and strip signatures and quoted threads first." — Train from wins, steps 1 and 2
- "A voice profile covers greeting and sign-off, length and paragraphing, the opener pattern, the ask and where it sits, words the user uses and never uses, and proof style only if proof appears in the samples." — Train from wins, step 3
- "Fewer than about 5 usable samples: say the scan is thin, ask for about 3 pasted on-brand emails or a CSV with subject and body, and hold cold copy until there is a source. No connected mail is not a blocker; pasted samples work the same way." — Train from wins, step 5, and "No connected mail is not a blocker"
- "Keep a voice profile as a lasting preference (`UpdateMemory`) only when the user confirms it. Match the user's confirmed voice, not a house style." — step 4; the bot's VOICE CARD lived in its own state file, and Atlas keeps a confirmed preference in memory
- "A trigger with no source is written `[needs source]`, never invented." — Draft, step 1
- "A touch arc is 2 to 4 touches, each doing a distinct job. A paraphrase of touch 1 is not touch 2." — Draft, step 5
- "LinkedIn and WhatsApp touches are text in chat for the user to paste." — Draft, step 4

## Not taken

- "Save the confirmed voice card to VOICE CARD in `/workspace/sequencer/state.md` and reuse it on every draft." — the template's own bot and its folders, which Atlas lacks
- "Run humanizer as the last pass. It changes cadence, never claims." — the humanizer is its own skill
- "Which threads count as wins: Booked meetings / Positive replies / I will paste specific threads / All recent sent prospecting" — clarifying widgets; Atlas asks with SendToUser (type widget) when a choice is missing

## Merged: sell-bot's `draft-email`

Its per-type email rules join the first touch and the follow-ups, and its Friday review of drafts against what was sent comes in as the section "The writing review". The reply rules are reply-handling's, merged there from pg's "Handle a reply".

## Added

- "Numbers carry a date, claims a source." — Write
- "Every claim traces to a source, as in the opener. Lead with something new since the last touch (their post, a launch, a number); with nothing new, skip the touch. Never write "just checking in."" — Follow-up: "something new since the last touch ... Nothing new: skip it. Never 'just checking in.'"
- "A subject line never repeats to the same person." — Write
- "Win-back, for a customer who left: their reason for leaving if known, what changed with a link and date, and a small ask. No discount unless the user's terms allow one." — Win-back; the bot's "Prices and terms" section is the user's terms
- "When the user asks how their drafts are landing, or a routine they set up runs the review, compare the last 7 days of saved drafts with what was actually sent: find the sent message in its thread, or by recipient and subject. A draft still unsent after 3 days counts as skipped. From the user's edits, propose up to 3 rules (what they cut, add or reword), and keep them as a lasting voice preference only when the user agrees: 10 rules at most, the newest winning. A message type skipped 3 times in a row gets one line asking whether to stop drafting it. Report the counts, the new rules and anything paused." — Friday writing review; the bot ran it every Friday, Atlas when asked or in a routine the user sets up, and a lasting rule needs the user's yes

## Not taken

- "Voice in setup.md, then a voice teammate's guide" — the bot's setup file and teammate bots and their delegation contract; Atlas has none
- "Reply: answer in their words, then one next step. A meeting ask gets 3 slots per schedule." — reply-handling's draft shapes cover replies
- "Only on the user's explicit yes for that message in this conversation." — Atlas's DraftExternalMessage review card is the approval
- "Email connected: a draft in their thread (cc only people the user named), and a drafts.csv row with draft and thread ids, status open." — drafts.csv was the bot's own file; Atlas saves drafts with SaveEmailDraft
- "Daily runs look up open drafts." — the bot's daily sent check against its own drafts.csv; Atlas reads sent mail when asked
- "A skipped series email counts as a decline in series.csv." — the bot's own file

## Merged: signal-prospector's `first-touch-drafts`

Atlas first imported it on its own as `first-touch-drafts`, a near-duplicate of this skill's first-touch reference that differed only in being batch-shaped. It folded into references/first-touch.md by the developer's decision (2026-11-04, .scratch/verification-2026-11-03/phase-d/decisions.md; issue 64), as "A batch of first touches to ranked contacts".

## Added

- "After the `contact-ranking` skill, for the contacts the user wants to touch this week, write one short first touch per contact: hook, bridge, soft CTA." — Its When to use and Shape.
- "A team signal ("nine engineers at Acme created accounts last month") beats a company signal ("Acme is hiring"). A signup is evidence in a message to their manager, not an accusation to the person who signed up." — Its hook rule, as captured.
- "Bridge: why that signal makes what the user sells relevant to this persona's KPI, in one or two sentences. One approved proof point at most, only if it fits." — Its bridge, "we" as the user.
- "Read the user's voice with GetUserVoice, which learns it from their sent mail (greeting, sign-off, sentence length, signature). Without one, write plainly and ask the user for two sample emails to learn from." — Its Voice, "the owner" as the user.
- "If the hook does not survive the rules above, drop to the next signal or skip the contact and say why. Skip anyone in an open opportunity owned by someone else." — Its quality pass and rule; the rules above are this reference's no-invented-facts rules.
- "Each draft comes back to the user as its DraftExternalMessage card, addressed to the verified email; save them in the user's mailbox with SaveEmailDraft instead only when they asked to keep them there." — Its Deliver saved every draft to Drafts; a draft is a DraftExternalMessage card, Grok's send-on-behalf way (the developer's decision 4).

## Not taken

- "Sixty to 110 words." — A fixed length; the shape by channel above gives the defaults and the user's own instructions win.
- "Contacts without a verified email get a draft with no recipient and a note." — A card needs its recipient, so such a contact gets only the note.

## Replaced

- "Write researched cold messages and follow-ups in the user's requested voice." → "When the user wants to write to someone they have never talked to: a cold email or first touch, a follow-up nobody answered, first touches for a batch of prospects ('write to the CTO at Acme'), or how their drafts are landing, read this before you draft. An existing thread is warm-outreach; a reply that came in is reply-handling." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).
