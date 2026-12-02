# A first touch

Draft only from a researched row: a confirmed title, and a hook or a clear company reason. Send a row without them back through research first.

## No invented facts

1. Every factual claim in the draft traces to a field in the row that carries a source URL. If it is not in the row, it does not go in the message.
2. Never invent a mutual connection, a shared school, a customer of theirs, a number, a quote, or a conversation that did not happen.
3. Claims about what the user sells come from the user's own words and their approved proof only. Never upgrade them and never name a customer they did not clear.
4. Never write "I saw your post" unless the row holds that post and its link. Name the specific thing, never the category.
5. Thin row, short message. No hook means three sentences on the company reason and nothing personal.
6. List every source URL under the draft so the user can check each claim in one click.
7. Numbers carry a date, claims a source.

## Shape by channel

These are defaults; the user's own instructions win.

- Email. Subject in sentence case, five to seven words, no title case and no question mark. Body under 90 words. First sentence carries the hook and its link, or the specific company reason. Second names the offer in the user's words. One question as the close, on its own line, and it asks for the user's chosen ask.
- LinkedIn note. Under 250 characters. The hook and one question, nothing else fits.
- X DM. Under 500 characters, looser, same rules.

LinkedIn notes and X DMs are text in chat for the user to paste. Match the user's voice when you have a sample: keep their sentence length and their capitalization habits.

Avoid by default: em dashes, semicolons, emoji, exclamation points, "I hope this finds you well", "I work with companies like yours", "quick question", "circling back", and any adjective you cannot back with a number or a named example.

Return the draft, its source links, and one line on what you left out and why. A draft is not a send: when the user wants it in their mailbox, save it unsent with `SaveEmailDraft` and say it is waiting there. A send goes through its review card.

## A batch of first touches to ranked contacts

After the `contact-ranking` skill, for the contacts the user wants to touch this week, write one short first touch per contact: hook, bridge, soft CTA. Short paragraphs, no bullets, no feature list, a greeting line first and the user's sign-off last.

- Hook: the strongest signal for this contact, stated specifically. A team signal ("nine engineers at Acme created accounts last month") beats a company signal ("Acme is hiring"). A signup is evidence in a message to their manager, not an accusation to the person who signed up.
- Bridge: why that signal makes what the user sells relevant to this persona's KPI, in one or two sentences. One approved proof point at most, only if it fits.
- CTA: one casual, low-friction question.

Read the user's voice with GetUserVoice, which learns it from their sent mail (greeting, sign-off, sentence length, signature). Without one, write plainly and ask the user for two sample emails to learn from.

If the hook does not survive the rules above, drop to the next signal or skip the contact and say why. Skip anyone in an open opportunity owned by someone else.

Each draft comes back to the user as its DraftExternalMessage card, addressed to the verified email; save them in the user's mailbox with SaveEmailDraft instead only when they asked to keep them there. A contact with no verified email gets no draft, only a note. Then show a table: Contact, Hook used, Confidence. Never send, never enroll anyone in a sequence, never send LinkedIn messages.
