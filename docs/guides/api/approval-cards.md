# Approval cards

One reply card per thread, review cards and how each kind reads on the wire, Launch and Finance cards, card reliability and a provider's acceptance of a send. Moved from `atlas/api/AGENTS.md`.

## Needs you words and publication

`card_views` computes row words against `card_scope`'s current visible pending and undismissed
failed cards, even for one-card reads. `row_titles` bounds titles to six words and 60 characters.
Every repeated final title gets distinct leading ordinals and meaningful `row_detail`, bounded
to 140 characters. Full headings stay on opened cards. Known failures have `stopped_on`; unknown
outcomes retain their uncertainty. See `docs/adr/2026-11-14-needs-you-words-follow-current-cards.md`.

`card_publications.CardPublications` owns numbered primary approval requests/updates and a
coalesced `pages.changed` notice naming `approvals`. Peers are reread through `approval.list`,
without a publication-history map or opening peer sessions. Its fixed key per client is separate
from other page changes. A peer refresh never calls the settling `ApprovalDesk.published`.
Connection changes invalidate failed words in `PageChanges`' publication phase; restoration
also invalidates at the sign-in callback. Publication follows the outer commit and never awaits.
This replaces V2(d)'s numbered peer-update mechanism and requires the updated desktop consumer.

## Review cards

- One reply card waits per conversation thread in each account (`one_reply.keep_one_reply`,
  run by the run's card desk, `proposed_cards.DeskCards`, once it has applied the action
  decision when a card is made (`tools.actions.apply_proposed`), and only for a card that
  decision left waiting for the user; `approvals.thread_replies`: an email's `thread_id`, a Slack
  message's channel and thread). A newer reply on the thread withdraws the one still waiting
  (`ApprovalDesk.dismiss(by=None, problem=thread_replies.REPLACED)`, published to every client)
  and the step's result says which (`replaced`); when the waiting one is the user's
  (`thread_replies.theirs`: they changed it, reworded at their word, or have it open in its
  editor now), it stays and the newer one is withdrawn instead, the step answering an error
  that shows theirs. What they type in an editor lives only in the app, so the app holds the card
  with `approval.editing` (no click) while its edits are open: each editor's hold
  (`approvals.editing_holds`, in memory on `ApprovalDesk.editing`, taken and let go through
  `ApprovalDesk.hold_while_editing`) lasts `HOLD_SECONDS`, the app paces its renewals from the
  answer (`RENEWALS_PER_HOLD` within each hold), closing the editor lets go, and one not renewed lapses
  (`docs/adr/2026-10-25-one-reply-card-waits-per-thread.md`). Every step that made a card also hears what else waits about its thread and
  the people it reaches (`also_waiting`: `store.related_work.about`). Find a time's offers and
  links, which start new emails, are not replies.

- Review cards (`approval_cards.py`; their lists `card_lists.py`, a card's thread and files
  `card_reads.py`) show exact pending external actions through history/list
  and publish `approval.request`. Background drafts withheld for the Coordinator publish one
  `approval.update` when revealed (`approval_reveals.py`), with the category their work chose.
  How each kind reads on the wire is its entry in `kind_views.py` (one `KindView` per kind, a
  kind with none failing type checking): the parts its payload fills (`card_bodies`), its
  heading, its yes word and key, its `KindPolicy` (`held_policies.py`) and whether the run's
  tools carry it out; `card_views` puts them on the card.
  What became of it is the card's `outcome` (`outcome_views.py`), on every card `cards_viewed`
  gives: where it stands (waiting, working, went, handed back (`handed_back`: a card the user took
  to send themselves and handed back, which nothing confirms went), saved, expired, cancelled by
  the user's new message, denied, dismissed, withdrawn, failed, can't tell) as `store.card_outcomes.card_outcome`
  decided it from the stored card, with what the view knows besides (a rate limit, Atlas
  checking, a paid quote's work going, stuck, Always allow); the words its pill and settled line
  say (`word`, `why`, `detail`), the yes the user pressed in each form, as the engine names it
  (`yes_forms`: "Booking", "Booked", "Didn't book"; "Sent" for any message, a Slack channel's
  too, a website's own button gone through, "Added rule"; Failed for a held action, but a
  launch a provider takes on says its own yes, "Launched"), and the reason as structure (`reason`: an expiry with its wait, kept in
  `store.card_expiries`; a cancellation by the user's new message, `store.card_cancellations`;
  each kept in the transaction that dismisses the card (`ApprovalDesk.dismiss`'s `ending`) and
  forgotten when it is brought back (`store.approvals.undismiss`); a
  draft saved to a mailbox's Drafts naming the mailbox, Gmail or Outlook, kept in the card's
  `outcome`; a save under way; a rate limit), so the app never reads it out of `problem`, which
  stays as older desktops read it. Its words agree with what the model hears
  (`harness.approval_outcomes`: a launch the app accepted reads Launched, an expired card
  expired, a cancelled one cancelled by the user's new message). The app draws it
  as it comes; its fake engine decides it alike, held to `tests/api/card_outcome_examples.json`
  (real wire cards over every kind and state, cut to what the outcome reads; written by
  `scripts/card_outcome_examples.py`, which `tests/scripts/test_card_outcome_examples.py` keeps
  current): change how an outcome is decided, run the script, and the desktop's
  `card-outcome-examples.test.ts` names what its fake must follow. The yes forms' tables
  (`yes_forms.UNDER_WAY`, `WENT`) and the card refusals' words are generated for the desktop as
  `YES_FORMS` and `CARD_REFUSALS`.
  Each leads with its `heading`: the line Atlas wrote with it, as
  checked, else `kind_views.plain_heading` from its fields (its kind's heading, `plain_headings`). A card holding one action
  (the held-action family, `atlas.card_kinds`, generated for the desktop as `HELD_ACTIONS`; the facts the desktop reads about every kind as `KIND_FACTS`) asks instead, naming the app and the change (`plain_headings.permission_title`:
  "Allow Atlas to update Acme pilot in HubSpot?", "… to make changes in Google?" for a raw request;
  a campaign from Atlas mailboxes names no supplier), its `summary` the line under it, its
  `no_word` Deny and its `yes_word` Allow once only when `always_allow` is offered
  (`held_actions.offers_always`), else Allow. An app permission card (`mac_app.use`, its
  `mac_app` the app's name) asks "Let Atlas use Numbers on your Mac?" over "Atlas can see Numbers
  and click and type in it", from `account` "Your Mac", with Don't allow, Always allow and Allow
  (`held_actions.policy`, its kind's `KindPolicy` in `kind_views`: title, yes, no, Always allow, risk): Allow has the run make its call again for the rest of the
  request, Always allow keeps the app in `store.mac_app_grants`, both through
  `auto_review_cards.carry_run_on` with `mac_app_cards.allowed`'s words, and Don't allow dismisses
  it with the call's refusal as its `problem` (`mac_app_cards.not_allowed`). And `acts_from` names the account
  it acts in only when the user has more than one it could act in (`_acts_from`: Google and
  Microsoft count together for mail and calendar), never on a card whose body names it. Every prepared card carries a `financial` research projection once queued, and an authoritative
  category independent from whether an amount is known. Eligible Grow/Save cards show one
  conditional benefit in its natural cadence and currency, with provenance behind How. Answer
  and informational no-money surfaces have no figure. `value`, execution `worth` and `estimate`
  remain compatibility/history fields and do not supply the new Home lines when financial
  metadata is present. `approval.value` overrides an assessed conditional benefit without
  recognizing money; null restores the latest uncorrected research. Currency and category
  reconciliation are checked, and clients hear the corrected card through `approval.update`.
  A figure on a card of a Rolodex deal also becomes that deal's amount on its company page
  (`card_worth.onto_the_deal`, after the stores commit), the page's words, the deal's people's
  pages and the index's lines for them saying the new amount where they stated the old, one change
  History shows as the user's; undoing it takes the figure
  off the cards too (`rolodex.undo`), and clearing the figure on the card leaves the page as it is.
  The desktop shows Grow or Save only beside a figure, else Answer
  (`docs/adr/2026-10-18-grow-and-save-show-only-beside-a-figure.md`). Atlas's estimated worth
  ({amount_cents, currency, basis, how, source}) stays on the execution card
  (`ExecutionCard.estimate`, `store/card_estimates.py`), never in `card_worth`.
  Cards carry `content_revision` for exact reviewed action details and `state_revision` for
  monotonic projections. `approval.decide.expected_revision` defaults to one for old clients;
  new clients pass their displayed revision, never a freshly read one. One refused for a revision
  the window no longer showed (`approval_authority.Changed`, "This draft changed. Review the
  updated version. Nothing was sent.") is followed by an approval.update of the card as it stands
  (`card_decisions.told_as_it_stands`), so a window that missed the new version (a change made
  elsewhere) shows it with no reload; `approval.revise` does the same. `dismiss`, `not_now` and
  `back_now` read none of the card's words, so they skip the revision check (Needs you's Set
  aside list sends none; before, a revised card could never be brought back). Optional `decision_id`
  records admission atomically with its card transition. Replaying the same request returns its
  current card; changing that request under the same identity is refused. The same request under
  another identity, once the card was decided (Compose and the main window each make their own),
  is answered with the card as it stands, not refused as already decided, and recorded under that
  identity too; who gave it (`by`) doesn't count, while another decision, other edits or another
  revision is still refused (`card_decisions._decided_alike`). A `try_again` is never alike: each
  press on a card that failed again is a new attempt, and one while the card is still going is
  refused, saying why.
  `approval.decision_status` looks up the accepted identity without admitting any action.
  Every card carries its card group (`group`, `card_groups.group_of`, read from its fields each
  time: the same kind, account and session, and a held action's tool and effect; null for a card
  the floor keeps, money, credits and click-only cards), and `approval.decide_all` is a group's
  one press, each card decided as a pressed `approval.decide` in turn, a card no longer in the
  group or refused left waiting and named (`card_decisions.decide_all`; GLOSSARY: Card group;
  `docs/adr/2026-11-09-one-card-for-many-approvals.md`). It takes no `by`: no spoken approve all.
  A press sent again under its `decision_id` is answered as it was, and a chat wakes once per
  press, when every card it decided has its outcome (`group_presses`). The kinds a group can hold
  are `GroupKind` on the wire, which the desktop words.
  `approval.list.include_recent` also returns in-flight actions and fifty recent settled cards;
  default lists and set-aside lists retain their existing waiting semantics.
  Rewrite and Undo compare the starting content revision after awaits, and grouped Apply pins
  every member revision across background execution. Inline quote months use the same check.
  `approval.decide` commits once with allowed edits or dismisses. A card whose yes failed with
  nothing gone (`failed`, never `unknown`) stays in `approval.list` with `stuck` until the user's
  `try_again` (the same approved action once more, checked as any yes) or `dismiss`, which keeps
  it failed for What Atlas did (`store/failed_cards.py`). A draft or held action whose send its
  connection turned back, because the connection needs reconnecting, never fails: it waits again
  with `failed_before` (a Returned card, `store/returned_cards.py`), its old yes spent. A user's
  yes on any card whose connection needs reconnecting is refused with `Reconnect {Name} first.`;
  Atlas's own send under a rule is turned back instead. The connection's stuck card counts the
  cards off a chat waiting on it (`connection_holds`;
  `docs/adr/2026-11-15-a-send-its-lost-connection-turned-back-waits-again.md`). An email, Slack or text card's
  card files show as `CardFile`s (`EmailDraft.attached`, `SlackMessage.attached`,
  `TextDraft.attached`: name, size, source, and for a file Atlas made in the user's Drive its
  `drive_state`, `stale` or `removed` when it goes as the version Atlas made; the only list of
  them a card carries, each the payload's files as `card_files.carried` reads them);
  `approval.card_file {approval_id, index, name?, offset}` (`CardFileReadParams`) reads one in
  1 MiB chunks through file sources as Send would (`card_reads.CardReads.attached`, the last few kept a
  minute), refusing a place that now holds another `name` (a file before it taken off).
  `EmailEdits`, `SlackEdits` and `TextEdits` (`contracts/approval_edits.py`; a text card's words
  and files; `WordsEdits` is a note's) take `files`: the positions of the card files that stay (`atlas.approvals.card_files`).
  Every card carries `click_only`, set by the engine (`approvals.click_only`: the kinds whose
  `KindFacts.click_only` is set, money and spending cards and "Add rule?" cards, and any other card that spends, one with
  a `charge`; who a card reaches, which no longer
  decides it, is `store.card_recipients`, the rule its worth and What Atlas did's receipt read). `approval.decide` takes `by` (`pressed`, the default,
  or `spoken`), kept as the card's `decided_by` (null when Atlas withdrew it or Link paid it); a
  spoken approve or retry on a click-only card is refused with `NEEDS_A_CLICK` (4011) and
  changes nothing. Initial approval checks the edited payload; retry checks the already-approved
  payload through the same authorization rules (`docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`).
  A pressed or typed decision goes at once: no window waits out an Undo, none is confirmed or
  counted. A spoken approve or dismiss carries `lit` (`arrival`, `opened`, or `drafted`, checked
  against the card's Compose session's latest run), kept as `decided_lit`; a
  click-only card refuses a spoken dismiss too. The first three accepted spoken approvals per
  kind are refused with `NEEDS_A_CONFIRM` (4015), whose `data` holds `question`, `confirm_id`
  and `expires_at` (30 seconds on the engine's clock); the second yes sends that `confirm_id`,
  bound to the card, its revision, its effect and its `lit`, and any other id is refused with
  none new. Its use, the kind's count (`store.spoken_approvals`) and the decision's receipt
  commit with the decision, before its send starts; `lit` and `confirm_id` are no part of the
  decision's identity. `spoken_confirm` on a card is set while its next spoken yes will ask.
  A spoken approve or dismiss with no `lit`, as an older desktop sends it, is refused with
  `NEEDS_A_CLICK` and changes nothing (`spoken_approval.SPOKEN_NEEDS_LIT`, on since V7b,
  `docs/adr/2026-11-16-a-spoken-yes-needs-a-lit-card-and-first-three-confirmation.md`).
  A card that spends money or credits (`finance.buy`, `credits.spend`, `sales.quote`, a Finance
  change that moves money, an app or MCP call whose effect check read it as spending, a website
  send whose button pays) carries its
  `charge` (`CardCharge`: shop, exact amount, payment method; `approvals.spend_approval.charge_of`;
  for a website send also the page's total when it names another amount, `cancels` when its
  button cancels what is paid, and `refused`, the refusal its yes would meet,
  `spend_approval.refusal`, so the card says it before any press and offers no yes)
  and is the floor's: its approve or try_again goes only pressed and with `passkey`, the signature
  of the computer's registered passkey over a `passkey.begin` challenge
  (`passkey_handlers.py`: canonical JSON naming the card, its revision, the charge as the edits
  make it, the device and a nonce, good once for five minutes, `store.passkeys`); without it the
  decision is refused with `NEEDS_A_PASSKEY` (4012), a bad or stale one with invalid params, and a
  scoped run (`by` None, which an Always allow level or an allowed review would take) never pays
  (`stacked_sales` leaves a spend on its card). `passkey.begin {approval_id, expected_revision,
  device_id, edits?}` answers `registered` false with no challenge while that computer has none;
  `passkey.register {device_id, public_key, algorithm}` keeps one per computer, once (es256, a
  Mac's Secure Enclave P-256 key; rs256, Windows Hello's RSA key, verified but not yet made by a
  desktop), refusing a second or a key that isn't one of its algorithm. The first registration is
  trusted as the signed-in user's
  (`.scratch/approvals-auto-review/issues/11-purchases-need-a-passkey.md`).
  Allow once or Always allow on the Auto Review card of a call only Atlas's run can make
  (`Task`, `MessageSubagent`, `routine_schedule`, `routine_manage`, `UpdateSkill`:
  `auto_review_blocks.RETRIED_IN_ITS_RUN`; or any call of a Subagent's, `payload.in_run`, whose
  card waits in the root's chat but wakes the Subagent, which alone hears it)
  runs nothing itself (`auto_review_cards.carry_run_on`): once the run that made it has ended,
  the card is done saying to make the exact call again, the turn that waited on it
  (`action_reviews.carries_on_waiting`) carries on, and that identical call passes review once
  (`auto_review_blocks.use_allowance`, `tools.auto_review_gate`).
  `approval.revise {approval_id, words, edits}` (`approval_revise.py`) changes a waiting card in
  the user's words, made over their unsent `edits` when they have some (checked as
  `approval.decide`'s are: the model rewrites what they see, the new version keeps the rest of
  their edits, and `revised_from` holds their edited version, so Undo goes back to it, as a
  card's edits travel with its Send):
  `approvals.revising.revisable` gives the fields words may change (an email's subject and body, an invite's title, times, location and description, a Slack message's, a
  note's or a text's words, a CRM card's new values and note, a web page's text fields, a
  prospect spend's count, a Sales quote's plan: who it's for and how many at most each step, 0
  leaving it out, and for a campaign Atlas runs the emails each person gets over how many days,
  never a price or the mailbox it sends from; never who it reaches), one strict-JSON side call rewrites them
  (`harness/draft_revising.py` through `Agent.revise_draft`: `revised` with the fields, or
  `unclear` with a question back or `cannot` with what couldn't be done, which is refused in
  those words, invalid params, the card as it was), and the changed ones are checked
  as `approval.decide`'s edit model for the kind and then `approvals.edited` (a Sales quote's
  plan instead priced afresh by `approvals.sales_quotes.requoted` into a new revision, payable for
  another day), kept on the card
  (`store.approvals.revise`: Atlas's proposal stays in `proposed_payload`, the version before in
  `revised_from`, migration `202610132215_approvals_keep_the_draft_before_a_revise.sql`), still
  pending, and published as approval.update. A kind words can't change, an answer that isn't the
  fields, a change the card won't take (a plan Atlas can't quote) or no change at all (but on a
  quote gone stale, which the same plan renews at today's prices) is refused (invalid params) in
  the user's words; a decided card (already decided). `approval.revise_undo` puts back
  `revised_from` only when its reviewed revision still matches.
  Task-bound cards reject Stop and changed directions before approval and provider retries.
  Embedded and standalone review projections share `store.review_visibility`, which excludes
  internal requested receipts and active preparation. Event-derived cards also bind exact source
  identities through `store.review_sources`; a later distinct verified observation of the same
  resource fences its old review at decision and dispatch. Duplicate deliveries and unrelated
  resources leave it valid. The task's receipt-sequence snapshot is pinned before awaited context
  preparation or model execution, inherited by helpers and retained across restart. A fresh
  event-source read may refresh it for a new draft, while saved cards remain fenced. Execution
  discussions pin before retained-evidence extraction; selected workflow siblings retain their
  owning card's sources. See `2026-10-15-new-source-observations-fence-action-reviews.md`.

- Launch and Finance cards (`instantly.send`, `app.launch`, `finance.write`, `finance.buy`)
  wait for their specific action decision. Requested connected research credit use can execute
  after scope verification; uncovered `credits.spend` effects retain review or refusal.
  Supported requested ordinary edits execute with internal `requested_actions` receipts,
  hidden from approval lists/history and attributed in the activity trail to what let them go
  (`store.requested_actions`: a rule's sentence, the account's Always allow, Auto Review, or the
  request, `asked`) and marked `went_without_card` for Home's Results
  (.scratch/approvals-auto-review/issues/07), while Needs approval cards stay visible. Scoped sales preparation uses the
  same internal marker. In-progress tool preparation is also hidden until the step records
  its outcome, so a scope check cannot briefly expose an ordinary receipt as a pending review.
  A recovered task waiting for approval still shows its pending card even if interruption left
  its step started; only actively running preparation is hidden.
  See `docs/adr/2026-10-15-requests-authorize-ordinary-work.md`
  (`docs/adr/2026-10-11-spending-credits-and-launching-a-campaign-still-wait-for-the-rep.md`,
  `docs/adr/2026-10-12-every-finance-change-waits-for-a-finance-card.md`), so
  they publish `approval.request`, wait on the Approvals page and in the session, and execute
  only on `approval.decide`. A spend a previous process left `sending` whose runs Clay may still
  be working on is carried on when the app starts (`approvals.carried_on`,
  `ApprovalDesk.carry_on` from the lifespan), checking the runs already started and starting
  none again. `spend`: a `credits.spend` card's app, action, prospect list, count and the most,
  credits each, estimate, balance (null: unknown), how many people on the list the user left out
  were dropped from it first (`left_out`), warnings while pending and, once done, its `outcome`
  (words, credits spent, balance after), editable as `CountEdits`; `app_action`, instead of
  `spend`, on a `credits.spend` card whose work is an app action (`approvals.app_spends`): the
  app, the action, what it runs on (`ActionArgument`s: each argument's name and value, words as
  given, anything else as JSON), the estimate (null: unknown) and whether it is `up_to` (the app
  charges only when it finds something), the balance, warnings while pending and, once done, its
  `outcome` (words, what the app answered, its start when long, credits spent, balance after),
  with no edits (`approval.decide` refuses any); `campaign`: an
  `instantly.send` card's `CampaignSend`, `launch` or `add_people`: the workspace, the campaign
  and its status when proposed, how many people, who is added and who was left out (on a
  launch: who in the campaign the user left out, which Approve won't launch with), its sequence's
  emails (`SequenceEmail`, every version of each as an `EmailVariant`), who every email is
  copied to (`cc`, `bcc`), sending accounts, schedule (with the days it starts and ends), daily
  limit, stop-on-reply and, once done, `outcome` (what Instantly says now), with no edits;
  `app_launch`: an `app.launch` card's `AppLaunch` (`approvals.app_launches`): the app, the
  action, what the app calls what it launches (`called`, such as sequence), the campaign the call
  names (null: none), how many people it adds (null: none named, a start sends to everyone in
  it), what it runs on (`ActionArgument`s) and, once done, its `outcome` (`AppLaunchOutcome`:
  words, and what the app answered, its start when long), with no edits.
  `finance`: a `finance.write` card's `FinanceChange`, the app, Atlas's action name, the record
  as it stood and the change as labelled `lines`, the money involved (`FinanceMoney`, null when
  none), warnings while pending and, once done, `outcome` (what the app says), with no edits;
  `purchase`: a `finance.buy` card's `FinancePurchase` (who pays, `provider` "ramp" or "link";
  the app, item, merchant and site, amount, the lines, the card paying as "Ramp Agent Card
  (Software)" or "Visa ending 4242", `pay_with`, every card the user could pay with, the Ramp Agent
  Card first; a `status` line, following Link for a Link purchase; Link's test mode; and once paid
  what the site said and the confirmation page's words, its picture by `approval.picture`, and its
  `receipt` (`PurchaseReceipt`, `purchases.receipt`: the card that paid, "Ramp ·· 5678" by the
  Agent Card's one-time digits or the Link card "Visa ·· 4242"; the order number the
  confirmation page names after its label, `purchases.order_named`, else null, never made up; the
  confirmation page's https address, else null), which the chat's receipt card shows). A Link
  purchase card is never approved here (`approval.decide` approve is refused: the user allows it
  in Link); dismiss is its Cancel, which cancels the spend request at Link. The engine's
  `link.purchases` job (`engine_jobs.py`) moves it as Link answers and
  publishes each change through `ApprovalDesk.published`. Ramp asks nobody, so a Ramp purchase
  card is approved here like a Finance card: Approve fetches the Agent Card and pays
  (`approvals.ramp_purchases`), dismiss buys nothing.

Card reliability (`docs/adr/2026-10-26-card-decisions-bind-reviewed-content.md`): required chat
answers use exact `task.answer`, including file IDs. Question attention carries the exact
`question_id` (and `question_task_id` for a helper); stale controls cannot hide or stop another
ask. Root question snoozes are scoped to that ask. Connect callbacks bind the task, instruction
revision and original tool call; unbound legacy cards settle without resuming work. Late
meaningful settled outcomes clear their report marker and reach the model again; Atlas
withdrawal is distinguished from user dismissal. Preserved new-email drafts still deduplicate
across chats and repeated work; a changed proposal in a later user turn in the same chat can
replace an earlier one through the existing desk, unless the earlier draft belongs to the user's
edits or open editor. See `.scratch/card-reliability/spec.md` for limits and proof.

`ApprovalCard.provider_accepted` names a messaging provider only after its reviewed send response
was validated. It pairs with the stored `result_id`; it records acceptance, not delivery.
