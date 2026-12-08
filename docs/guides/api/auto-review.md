# Auto Review and permission levels

Settings → Auto-review (its rules, Apps on your Mac, Texts), the "Add rule?" card, the Auto Review card, a connector page's permission levels and draft modes, and `auto_review.numbers`. Moved from `atlas/api/AGENTS.md`.

- Settings → Auto-review is `auto_review_handlers.py` (`registry_auto_review.py`): `auto_review.read`
  answers the user's Auto Review rules in two lists, Allow automatically and Ask first, each
  oldest first with its source (`settings`, `card`, `chat`, `draft_card`), where its words came
  from (`text_source`: `USER_TYPED`, `SERVER_PROPOSAL` from Always allow, `RECIPIENTS_RULE`
  from a draft card, `CHAT_REQUEST` from an "Add rule?" card; an edit in Settings makes it
  `USER_TYPED`, an "Update rule?" card `CHAT_REQUEST`) and when it was made
  (`atlas.store.auto_review_rules`, which Auto Review reads through `auto_review_rules(database)`;
  every card that saves to Allow automatically asks it whether a rule is already there, `allows`,
  and whether one more fits, `check_room`);
  `add_rule`, `edit_rule` and `remove_rule` change them and answer the same shape. Auto Review is
  always on: there is no switch (the old `auto_review_switch` table is left unread). They are the
  user's own requests: a rule added here is always `settings` (the params carry no source), and no
  tool writes a rule. Same words in the same
  list add nothing; a rule with no words, an edit of one that is gone, or a rule added or moved into
  a list already holding 20 (the cap, `MOST_RULES`, `RulesFull`) is refused (invalid
  params); removing one already gone changes nothing. Always allow on an Auto Review card whose
  sentence rewords a saved Allow rule (the card's `replaces`, the verdict's
  `proposed_allow_rule_replaces`) edits that rule in place, its words `SERVER_PROPOSAL`, so it never
  needs room; one whose new sentence finds Allow automatically full is refused before anything
  runs (`ALLOW_FULL`), and so is a draft card's rule (`approval.save_send_rule`, and a Send
  carrying `allow_recipients`).

- An "Add rule?" card (`rule.change`, `atlas/approvals/rule_changes.py`) carries `rule` on the wire
  (`RuleChange`: add, update or remove, the exact sentence, its list, and on an update the rule as
  it stood): heading "Add rule?", "Update rule?" or "Remove rule?", yes word Add rule, Update rule
  or Remove rule, no word Not now, click-only (a spoken approve is refused, `NEEDS_A_CLICK`), no
  edits. Either press wakes Atlas in its chat to confirm in a line (`chat_wakes`). Its yes is
  the only writer: an add is saved with source `chat`, an update or remove by the rule's id (failed,
  "That rule is no longer in Settings, so nothing was changed.", when it is gone). The desktop reads
  `auto_review.read` again once one is `sent`.

- An Auto Review card (`auto_review.action`, `auto_review_cards.py`, `auto_review_views.py`)
  carries `auto_review` on the wire (`AutoReviewBlock`: the reviewer's reason, the rule Always
  allow saves or null, whether the review failed and why in the user's words (`why_failed`, null
  for a run with no reviewer or a card kept before Atlas recorded why), where it acts (the app its tool's card names,
  an `RunAppAction`'s HubSpot or Copper, never "Atlas" for one), the call's arguments as lines);
  its heading a title naming the app and what the action does there (`auto_review_title`:
  "Allow Atlas to make changes in Copper?", "… to act on calendly.com?"); yes word Allow once beside Always allow (a rule to save), else Allow, not click-only, no edits. `approval.decide` `always_allow` saves its rule
  (`add_rule`, source `card`; requires a pressed decision, and is refused with nothing changed
  when it has none) and runs it as
  `approve` (Allow once) does; `dismiss` is its Deny. Its yes carries out the card it holds
  (`payload.holds`, the card Atlas would have run at once: approved as the user decided this one,
  never shown, its outcome told to the model only through this card) or else the exact call
  through the reviewed-call executor. Each decision is kept in `store.auto_review_blocks`
  (`allowed_once`, `always_allowed`, `denied`). Expired in a chat (`chat_approvals.expire`, its
  words `expired_cards.expired_problem`, kept as expired in `store.card_expiries` with how long it waited), one whose Always allow could have saved a rule carries
  `allow_next_time` "offered" (`expired_cards.allow_next_time`; "saved" once that rule is in Allow
  automatically, null on any other card), and `approval.decide` `always_allow_next_time` saves it
  through the same rule save (source `card`), runs nothing and wakes nobody; it is click-only
  (spoken: `NEEDS_A_CLICK`), and refused with nothing changed on a card that waits, was decided,
  isn't a chat's, has no rule or finds Allow automatically full.

- A connector page's actions are `permission_level_handlers.py` (`registry_permission_levels.py`):
  `permission_levels.read` answers the account's actions (`atlas.tools.connector_actions`), each
  with its toggle, level (`always_allow`, `auto_review`, `needs_approval`; kept while off) and,
  on one that makes drafts, `drafts_off` (`atlas.store.permission_levels`); `permission_levels.set`
  changes one row. Off also fences cards already waiting and every later provider request
  (`store.action_permissions`, `action_reviews.check`), including after a readback or retry.
  A level on a row that only reads or keeps a private draft (effect `drafts`), or that always asks
  (`always_asks`: `leveled` false, the floor keeping its every card), Drafts off on
  one that makes none, or an
  action the account lacks is refused; a custom MCP tool's toggle is its selection, and switching
  one on must name the `revision` the page read. `approval.drafts_off` is Send without a
  draft from now on, on an email or Slack draft card: Drafts off for that account's send action,
  the card still waiting for Send; any other card is refused. A card outlives its account, so
  Send without a draft or Always allow on a card whose account isn't connected any more is
  refused with nothing changed, in words that say to connect it again on the Connectors page
  (`permission_levels.AccountGone`; a reconnected account is a new connection, and a level
  belongs to one). Every card view carries
  `draft_mode` ("draft" or "send" on an email or Slack card with an account, else null) and
  `auto_review_reason` (the reviewer's reason on a card reaching people that a block brought the
  user instead of letting it go at once) and `paused_by_rule` (the user's Ask first rule, as
  saved, that paused the card's action, on an Auto Review card or a card a block kept; the
  window's "Paused by your Ask first rule", `draft_mode.paused_by_rule`), which withholds
  `always_allow` (`held_actions.offers_always`; `always_allow` on it is refused with nothing
  changed) and so makes a held card's yes word Allow, all from `draft_mode.py`, which also gives a draft
  card in "draft" mode its `draft_rule` (an Allow automatically sentence for exactly its
  recipients, "Send emails from rep@acme.com to sam@acme.com without a draft card"; null past the <!-- allow-word: rep -->
  floor's 10 people or with no one to name) and `draft_rule_saved`. The desktop's Needs approval
  menu offers it as Allow these recipients, which rides with the Send: `approval.decide` `approve` with
  `allow_recipients` keeps the rule for exactly who the send goes to, its edits applied
  (`draft_mode.send_rule_to_carry`, `store.draft_rule_choices`), and adds it to Allow
  automatically (source `draft_card`) only once that send settles `sent`; failed, or unknown once
  Atlas has looked for it, the rule is dropped (`draft_mode.settle_send_rule`, called by
  `approval_cards._execute`, `_broke` and `_carry_on`). Startup also settles choices left behind
  after a card reached its final status, once any send reconciliation finishes. The card view's
  `draft_rule_outcome` says
  which: "on_send" while it goes, "added", "not_sent", or "not_saved" when Allow automatically
  filled meanwhile; null when the Send carried none. Allow these recipients is refused with nothing
  sent on a spoken approve (`NEEDS_A_CLICK`), with any other decision, on a card that offers no
  rule for who it goes to, or when Allow automatically is full. A text card (`imessage.send`)
  offers `always_allow` for its one person ("Always allow Sam Ortiz" on the desktop) when it is
  clear of the floor (`floor.send_clear`: not a group, no files, no private file link), a click
  only: `approval.decide` `always_allow` sends it and carries that person (the payload's `to`,
  named as its `conversation`) as Allow these recipients carries its rule, added to the allowed
  recipients once the text went and dropped if it didn't (`text_always`, settled beside the rule
  in `approval_cards._settle_rule`, `store.text_allowances`). The card view's
  `allowed_recipient_outcome` says which: "on_send", "added" or "not_sent"; null when the user
  didn't press it. It saves no Auto Review rule. A later text to that person goes with no card,
  Auto Review still checking it (`action_decision.sends`). A group text or one with a file keeps its
  card, offers no Always allow, and refuses it with nothing sent. `approval.send_rule` reads the
  sentence it would save for the recipients typed on the card (`edits`, applied as a Send applies
  them; `draft_mode.offered_send_rule`, the one builder the card view, the Send and this share),
  null when it would save none, with why in a few of the user's words (`why_not`: "no one to
  name", "more than 10 people"; `draft_mode.why_no_send_rule`), changing nothing.
  `approval.save_send_rule` still
  saves the rule at once (source `draft_card`), the card still waiting for Send, for desktops from
  before the menu; any other card is refused.

- `auto_review.numbers` (`auto_review_numbers_handlers.py`, `store.auto_review_numbers`): Auto
  Review's last 30 days, the actions checked (ALLOWs in the Trace plus blocks and failed reviews
  in `auto_review_blocks`), let go and stopped, and of those stopped how many the user then
  allowed (Allow once, Always allow, Send on the held card), turned down, or has waiting.

Settings › Auto-review › Apps on your Mac: `mac_app_grants.list` (the apps the user always
allows, by name) and `mac_app_grants.remove` (by `bundle_id`, answering the apps left; one not
always allowed is `INVALID_PARAMS`) (`mac_app_grant_handlers.py`,
`contracts/registry_mac_app_grants.py`).

Settings › Auto-review › Texts: `text_sends.read` (whether Text anyone without asking is on, and
the allowed recipients by name, each with the `handle` their texts go to),
`text_sends.without_asking` (`on`, the switch; off by default) and `text_sends.remove_recipient`
(by `handle`; one not allowed is `INVALID_PARAMS`), each answering how texts go now
(`text_send_handlers.py`, `contracts/registry_text_sends.py`, `store.text_allowances`).
