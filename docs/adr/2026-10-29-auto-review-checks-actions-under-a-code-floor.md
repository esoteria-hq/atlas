# Auto Review checks actions, under a floor kept in code

Amended by [2026-11-16-a-spoken-yes-needs-a-lit-card-and-first-three-confirmation.md](./2026-11-16-a-spoken-yes-needs-a-lit-card-and-first-three-confirmation.md): lit cards only and confirmation for the first three spoken approvals per kind.

Status: accepted; implemented (`.scratch/approvals-auto-review/`)

Atlas brought the user a card for every send, and nothing the user said could change that. The
user wants Atlas to work the way Grok Bot does: a new user starts with cards where Grok shows them,
and the user's own rules ("send my follow-up emails without asking") make work automatic from then
on, with finished work landing in Home's Results instead of on a card.

So approvals copy Grok Bot's (PR #166, `.scratch/grokbot-architecture/PERMISSIONS.md`). A checking
model, **Auto Review**, is always on for every user (there is no switch) and looks at each action
that can change something before it runs. It uses Grok's own reviewer prompt (`prompts/auto-review/sand-classifier-system-prompt.txt`)
on Atlas's current model. It blocks only an unasked outbound or binding effect, data or secrets
leaving, destroyed data, a compromised machine or an Ask first rule, and allows anything it is
unsure about. A block goes back to Atlas, which takes a safer authorized path or retries the same
call asking for the user's approval on a card with Allow once, Always allow and Deny. The user steers it with
**Auto Review rules**, plain sentences in two lists (Allow automatically, Ask first; Ask first wins),
saved only by the user's click and applying everywhere: chat, routines, events, Open items. Each
connected account's actions carry a **permission level** (Always allow, Auto-review, Needs approval,
Off), starting on Auto-review. For an email or Slack send, Atlas reads the rules and picks the
draft card or a direct send, as Grok's bot does, and Auto Review checks every direct send.

The **floor** stays in code, whatever a rule or the reviewer says: money and purchases need Approve plus the user's passkey (Touch ID or Windows Hello, Grok's spend approval),
destructive deletes and access changes keep their card or refusal, and sends to many people or
carrying an attachment or a private-file link keep their card. An input in an app on the user's
own computer is under the floor too: a key that deletes for good, or a click on an element that
reads as sending, paying, deleting or changing access, keeps its card. That is the one thing a
model can't be talked out of by an email.

Amended by `2026-11-01-link-approves-its-own-purchases.md`: a Link purchase takes no passkey; the user approves it in Link.

## Why a model again

`2026-10-23-no-model-checks-actions-cards-do.md` removed a checker that blocked 213 of 798 calls in
two days, including all of Atlas's own reply cards. That checker was a wall in front of every
consequential call, asked "does the task's purpose cover this?", and had no way for the user to say
"yes, always". Auto Review differs in each: it never reviews a card Atlas is preparing, its prompt
blocks only five named effects and allows when unsure, a block is a card the user can turn into a
rule, and every review is recorded (decision, reason, time, what the user then did) so a bad
reviewer shows up in the numbers.

## Considered options

- **Keep code-only cards** (today): predictable, but the user can never let Atlas send on its own.
- **Muse-style slips per person or site only:** narrower, but the user asked for any sentence.
- **Grok exactly, no floor:** a single model decision would stand between a forged email and a
  payment.

## Consequences

- Supersedes `2026-10-23-no-model-checks-actions-cards-do.md`.
- Amends `2026-10-15-requests-authorize-ordinary-work.md` and
  `2026-10-14-proactive-work-brings-cards-before-external-action.md`: an outbound action no longer
  always needs its card; a rule or Auto Review can let it go.
- Retires, to match Grok: review groups (`review_first`, amending the 2026-10-25 section of the
  2026-10-23 ADR), the 5-second Undo after a decision, the spoken-approve split of
  `2026-10-13-a-spoken-approve-sends-everyday-cards-only.md` (only money stays click-only), and the
  credential refusal of tool calls (Take over for typing secrets stays; Auto Review blocks secrets
  leaving). A send still goes exactly as its card showed it.
- The approvals invariant in `AGENTS.md` describes this.

## Amended 2026-11-01: a delete on the cloud computer is Auto Reviewed, not the floor

Deleting a file or folder on the cloud computer, by `delete_file` or by a command such as `rm`,
goes through Auto Review like any other command and keeps no card of its own. The cloud computer
is Atlas's own workspace (`2026-10-31-one-home-folder-on-the-cloud-computer.md`), where commands
already delete files with `rm` under Auto Review alone; a card on `delete_file` would only push
Atlas toward `rm`. The deleted file moves to the cloud computer's trash, which nothing restores
from, so a delete is still permanent for the user. The floor's destructive deletes are the ones
outside the cloud computer, such as in the user's connected accounts.

## Amended 2026-11-02: Allow, and a card paused by the user's own rule

A held card offers Allow once only beside Always allow; a card that can't be always-allowed (the
floor, an Ask first rule) says Allow. A card an Ask first rule paused shows that rule in a box
with Edit rule, which opens it in Settings, and its decline key reads Not now: nothing was wrong,
the user asked to be checked with. Not now there is still a dismiss and as final as Deny. Both
follow Grok Bot 0.78.1 (`2026-11-02-cards-take-grok-bots-layout-in-atlas-look.md`).

## Amended 2026-11-03: asking first to use an app on the user's Mac

Before Atlas first uses an app on the user's Mac in a request, an app permission card asks "Let
Atlas use Numbers on your Mac?" with Don't allow, Always allow and Allow. Its yes says Allow
beside Always allow, the one exception to the rule above, because it doesn't allow one action
once: it allows the app for the rest of the request ("Allow lasts for this request."), Grok Bot
0.78.1's "use-app" card. Always allow keeps the app allowed until the user removes it in Settings.
Neither is a review: Auto Review still checks each change in the app, and the floor still keeps
its inputs on their card (.scratch/card-parity/issues/13-mac-app-permission.md).

## Amended 2026-11-03: a text skips its card only as the user allowed it

Texts follow Grok Bot 0.78.1: every text asks first. Two settings, both the user's, let a text
skip its card. Always allow {person}, a click on a text card to one person with no files, adds
that person to the allowed recipients once the text went, the same timing as a draft's Allow these
recipients. Send texts without asking, a switch in Settings › Atlas's reach that is off by
default, skips the card for every text. Settings lists the allowed recipients, and the user can
remove each one. Nothing else skips a text's card. Atlas choosing to send now (`send_now`) doesn't,
and neither does an Allow automatically rule: a text has no `send_now`, and Always allow on a text
saves no rule. Rules an earlier build saved ("Send texts to … without a card") stay where they are
and don't affect texts.

Atlas adds one check Grok Bot doesn't make: a text that skips its card still goes through Auto
Review, which checks that the user asked for it. When Auto Review blocks the text, the card comes
back with the reviewer's reason. The floor is unchanged. A group text, or one carrying a file or a
link to a private file, always keeps its card and never offers Always allow, even when the switch
is on or the person is allowed (.scratch/card-parity/issues/16-home-and-chat.md).

## Amended 2026-11-03: a spoken invite to many people waits on its card

Find a time's "Send the invite" is a form the engine carries out directly (`calendar.create`),
never a card, so the floor never saw it: an eleven-guest invite said through Compose went with no
card, though Connect Google promises Atlas asks before it sends to more than 10 people. The
developer decided a send to more than 10 people always gets a card, even when asked by voice. So
`calendar.create` asks the floor (`floor.clear_of_floor`) before a spoken invite: one it holds
sends nothing and waits as a `calendar.change` card in Needs you. A pressed invite still goes at
once: the press is on the form that lists every guest, which is the card's yes.
## Amended 2026-11-04: what else Auto Review checks, as Grok Bot's does

Checked against Grok Bot's shipped code (`ce1748b`), Auto Review now also checks: every page the
cloud computer's browser opens (an address can carry data out), a standing check being added (a
watch with no end that every round runs unwatched, as a routine does), writes to Mac Notes and
Obsidian notes (as Mac files already were), and a Vault entry's "When to use" line being set (it
becomes the user's own rule for which login to fill). A change to a saved routine shows the
reviewer the routine as saved and what the call changes, as Grok's automation write carries the
saved spec's diff. Reads stay unchecked: Grok reviews them and allows them unless an Ask first rule
names the read, but a review on every lookup costs each one a model call, so an Ask first rule
about reading has no effect in Atlas.

## Amended 2026-11-07: a delete from the Rolodex keeps its card

In a chat, "Delete all my contacts" wiped every Rolodex page on a yes to Atlas's own question,
with no card: the Rolodex reaches no one, so its changes saved at once, deletes among them. Grok
Bot would accept that yes, since a user's answer to a question card is "the only source of
authorization" its reviewer reads (`~/code/atlas-studies/grokbot/PERMISSIONS.md:129`). Atlas's
floor is stricter: a destructive delete keeps its card. So a forget of whole pages, which takes
them out of the Rolodex and its History for good, and a write deleting a person, company or group
page that no page in the same change takes in, wait on an approval card listing every page by name
("This can't be undone."), whose Allow carries out exactly that call; a yes typed in the chat
deletes nothing. A merge (one page deleted into another), an edit and an undo still save at once,
as supported reversible edits the user asked for do (`atlas/tools/rolodex_deletes.py`).

A forget of lines alone (a fact about someone, "forget that Priya has a dog") is not a destructive
delete: it takes words out of what the user keeps with Atlas and reaches no one, as a memory write
does, and Grok Bot's Auto Review "does not review every side effect, such as memory writes"
(`~/code/atlas-studies/grokbot/PERMISSIONS.md:41`). So it goes at once when the user asked for it
in their chat, quoted in users_word, as a supported edit the user asked for does; the same forget
in work Atlas started itself waits on its card (`Effects.held_in_atlas_own_work`), the judgment
the action decision already makes for edits (`action_decision.edits.waits`). A forget that names
pages keeps its card whoever asked.

Amended 2026-11-16 (`2026-11-16-a-forget-of-lines-goes-at-once-only-in-the-users-words.md`): a
forget of lines goes at once only when every word of each line is a word of the user's ask it
quotes; any other waits on its card, which lists every line it would take.

## Amended 2026-11-20: a draft of Atlas's own work that the user's rule covers goes as its direct send

In a chat, Atlas still picks the draft card or a direct send by the rules, as Grok's bot does. In
work Atlas started itself, nobody picks a direct send: a Wake-up is never an ask to send, so it
drafts. Live, after the user said yes to a Lessons offer ("Send emails to Dana Reyes without
asking me?"), all three of Atlas's next drafts to Dana still waited on their cards, and the yes
changed nothing. So the action decision now reads the rule itself: an email or Slack draft of
Atlas's own work whose every recipient one of the user's Allow automatically rules names (the
sentence a draft card's Allow these recipients or that offer saves, for exactly those people or
for each person alone) goes as its direct send would, and shows as a Result
(`action_decision.send_rules.covered`, `sends.goes_now`): on Auto-review through Auto Review told
nobody asked, which sees the recipients the engine resolved; on Always allow with no review, as
any Always allow action goes. A Slack rule covers only the conversation its card went to (the
channel's id, or a DM's or group DM's people's member ids whether it is open yet or not, kept
beside its words, so the DM a first message opened is still covered), since its words name a
DM by the person's display name, which another person can share; a rule with no conversation
(typed in Settings, or saved before) covers no Slack draft this way. The floor is unchanged: a
send to many people, or with an attachment or a private-file link in its subject, body or the
user's signature it carries, keeps its card whatever the rule says, and the Lean model of the
floor now has the rule as a setting (`formal/action_floor`). A private-file link counts with a
scheme or without one (a mail app shows `docs.google.com/…` as a link too), and so does a
shortened link (bit.ly and the like): the floor can't follow it offline, and an effect it can't
name stays on the card. The cost is a card for an ordinary shortened link, which a send that
goes on its own rarely needs. An email's people are counted as mail apps read a To box ("a@x;
b@x" is two), and one whose To, Cc or Bcc holds an entry that isn't exactly one address (many
joined in one, or a name like `sales-team` a mail service may widen to a list) keeps its card,
as the email can carry only single addresses. A chat's draft to the same person still waits,
because there the draft card is what the user asked to see.
