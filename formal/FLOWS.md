# The user's main flows

Each chart below is drawn by `/statechart` from a formal model in `formal/`, so it shows every
state and step the model allows within its flow's bounds, in the user's words. TLC checked each
model's rules on these states; none breaks. The charts are copied from each model's
`flow/chart.mmd`: after a model or its `flow/view.ts` changes, regenerate the chart with the
command in that folder's `README.md` and copy it here. The model's skill (`.claude/skills/formal-*`)
says what each model checks and what it leaves out.

## 1. The draft card in a chat

The user asks Atlas to email someone, and the draft waits in the chat for their Send, an edit or
Discard. Once it went or didn't, Atlas is woken in the chat to carry on, or a turn still going
reads it before its next step, or wakes the chat as it ends having missed it.

Model: [`formal/chat_cards/`](chat_cards/). Skill: [`formal-chat-cards`](../.claude/skills/formal-chat-cards/SKILL.md). Steps the chart hides: [`flow/README.md`](chat_cards/flow/README.md).

```mermaid
---
title: "You ask Atlas to email someone: the draft card in your chat"
---
stateDiagram-v2
  state "Legend" as legend {
    lg0: waiting
    lg1: on its way
    lg2: set aside
    lg3: Atlas told
    lg4: Atlas not told
  }
  class lg0 blue
  class lg1 yellow
  class lg2 tan
  class lg3 teal
  class lg4 orange
  s0: Draft waiting
  s1: Discarded
  s2: Sending
  s3: Didn't go, Atlas's turn still going
  s4: Sent, Atlas's turn still going
  s5: Not sure it went, Atlas looks
  s6: Not sure it went, asks you
  s7: Didn't go, Atlas told
  s8: Sent, Atlas told
  [*] --> s0
  s0 --> s1: Atlas sets it aside (Stop, a newer draft) or you press Discard
  s0 --> s2: you press Send or type #8220;send it#8221;
  s1 --> s0: you bring it back
  s2 --> s3: the send fails#59; [while Atlas's turn is going]
  s2 --> s0: the mailbox needs reconnecting
  s2 --> s4: the mailbox takes it#59; [while Atlas's turn is going] or Atlas finds the last try went
  s2 --> s5: no answer from the mailbox
  s3 --> s2: you press Try again
  s3 --> s7: Atlas's turn reads it before its next step or Atlas's turn ends having missed it#59; Atlas is woken
  s2 --> s7: the send fails#59; Atlas is woken
  s2 --> s8: the mailbox takes it#59; Atlas is woken or Atlas finds the last try went
  s4 --> s8: Atlas's turn reads it before its next step or Atlas's turn ends having missed it#59; Atlas is woken
  s5 --> s3: Atlas finds it didn't go#59; [while Atlas's turn is going]
  s5 --> s6: Atlas can't tell
  s5 --> s4: Atlas finds it sent#59; [while Atlas's turn is going]
  s5 --> s7: Atlas finds it didn't go#59; Atlas is woken
  s5 --> s8: Atlas finds it sent#59; Atlas is woken
  s6 --> s7: you say it didn't
  s6 --> s8: you say it went
  s7 --> s2: you press Try again
  class s0 blue
  class s1 tan
  class s2 yellow
  class s3 orange
  class s4 orange
  class s5 yellow
  class s6 yellow
  class s7 teal
  class s8 teal
```

## 2. A piece of work and its runs

The user asks, Atlas works, and the work ends done or failed, or waits on a card the run left
them. The user can Stop it, answer the card, or press Try again or Continue, and a stopped piece
of work stays stopped until they do.

Model: [`formal/task_runs/`](task_runs/). Skill: [`formal-task-runs`](../.claude/skills/formal-task-runs/SKILL.md). Steps the chart hides: [`flow/README.md`](task_runs/flow/README.md).

```mermaid
---
title: "Your work and Atlas's runs"
---
stateDiagram-v2
  state "Legend" as legend {
    lg0: before
    lg1: Atlas works
    lg2: waits on you
    lg3: ended
  }
  class lg0 tan
  class lg1 blue
  class lg2 orange
  class lg3 purple
  s0: Not asked yet
  s1: Atlas is working
  s2: Stopping
  s3: Done
  s4: Failed
  s5: Queued to carry on
  s6: Waiting on your card
  s7: Stopped
  s8: Doing what you approved
  [*] --> s0
  s0 --> s1: you ask
  s1 --> s2: you press Stop
  s1 --> s3: Atlas finishes
  s1 --> s4: Atlas fails
  s2 --> s5: you press Continue
  s4 --> s5: you press Try again
  s2 --> s7: its run ends
  s1 --> s6: Atlas leaves you a card
  s6 --> s8: you answer the card
  s6 --> s7: you press Stop
  s7 --> s5: you press Continue
  s5 --> s7: you press Stop
  s1 --> s8: Atlas leaves you a card
  s5 --> s1: Atlas picks it up
  s8 --> s7: you press Stop
  s8 --> s5: the card's action ends
  class s0 tan
  class s1 blue
  class s2 purple
  class s3 purple
  class s4 purple
  class s5 blue
  class s6 orange
  class s7 purple
  class s8 orange
```

## 3. A new email, its Wake-up, and the check that comes back

A new email reaches Atlas, the Decision model wakes Atlas or leaves it asleep, and the Wake-up
works and lands as a card on Needs you, a Finding or a result in Today's output, or nothing. The
Next check that Wake-up set on the Open item comes due later and comes back in the user's chat
that opened the item (a Comeback) or starts a Wake-up, and ends, or fails and tries again later.

Model: [`formal/wake_ups/`](wake_ups/). Skill: [`formal-wake-ups`](../.claude/skills/formal-wake-ups/SKILL.md). Steps the chart hides: [`flow/README.md`](wake_ups/flow/README.md).

```mermaid
---
title: "A new email, its Wake-up, and the check that comes back"
---
stateDiagram-v2
  direction LR
  state "Legend" as legend {
    lg0: Atlas works
    lg1: waiting to start
    lg2: quiet
  }
  class lg0 blue
  class lg1 yellow
  class lg2 tan
  state "At the same time" as all {
    state "The new email" as r0 {
      s0: No new email
      s1: The Decision model judges it
      s2: Left asleep
      s3: Wake-up waits to start
      s4: Atlas works on it
      s5: Landed: a Finding in Today's output
      s6: Landed: a card on Needs you
      s7: Ended showing nothing
      s8: Landed: a result in Today's output
      [*] --> s0
      s0 --> s1: a new email arrives
      s1 --> s2: the Decision model leaves Atlas asleep
      s1 --> s3: it wakes Atlas
      s3 --> s4: Atlas picks it up
      s3 --> s2: the Decision model leaves Atlas asleep
      s4 --> s5: it notes a Finding
      s4 --> s6: it leaves you a card
      s4 --> s7: it ends with nothing to show
      s4 --> s8: it acts and records the result
    }
    --
    state "The item's Next check" as r1 {
      s9: No check: waits for news
      s10: Item closed
      s11: Next check set for later
      s12: Next check due
      s13: Check's Wake-up waits to start
      s14: Comeback waits for its turn
      s15: Atlas checks the item
      s16: Atlas comes back in your chat
      [*] --> s9
      s9 --> s10: the run closes the item [when Atlas works on it]
      s9 --> s11: the run sets a later check [when Atlas works on it]
      s11 --> s12: time passes
      s12 --> s13: it starts a Wake-up
      s12 --> s14: it comes back in your chat
      s13 --> s15: Atlas picks the check up [unless Atlas works on it]
      s14 --> s16: Atlas picks the check up [unless Atlas works on it]
      s15 --> s9: the check ends
      s15 --> s11: the check fails: it tries again later
      s16 --> s9: the check ends
      s16 --> s11: the check fails: it tries again later
    }
  }
  class s0 tan
  class s1 yellow
  class s2 tan
  class s3 yellow
  class s4 blue
  class s15 blue
  class s16 blue
```

## 4. Atlas at a sign-in

Atlas hits a sign-in a saved Vault login doesn't pass, and asks the user once: a Secure Form for a
password or code, a Connect card for an app it can connect, or the Screen to sign in themselves.
The user fills it, connects, hands back, writes in the chat or stops, and Atlas carries on, or
stays stopped.

Model: [`formal/sign_ins/`](sign_ins/). Skill: [`formal-sign-ins`](../.claude/skills/formal-sign-ins/SKILL.md). Steps the chart hides: [`flow/README.md`](sign_ins/flow/README.md).

```mermaid
---
title: "Atlas at a sign-in it can't pass alone"
---
stateDiagram-v2
  state "Legend" as legend {
    lg0: you
    lg1: atlas
    lg2: ended
  }
  class lg0 orange
  class lg1 blue
  class lg2 tan
  s0: Atlas works
  s1: Secure Form waits on you
  s2: Connect card waits on you
  s3: Done
  s4: Stopped
  s5: Asks you to take over
  s6: Typing what you entered
  s7: You hold the Screen
  s8: Atlas carries on
  s9: Stopped while what you typed goes in
  [*] --> s0
  s0 --> s1: Atlas needs a password or code: a Secure Form
  s0 --> s3: a saved login signs in, or none is needed: Atlas finishes
  s0 --> s5: nothing else signs in: Atlas asks for the Screen
  s0 --> s2: the app can be connected: a Connect card
  s1 --> s6: you press Submit
  s1 --> s7: you choose Do it on the screen
  s1 --> s8: you press Dismiss or you write in the chat
  s2 --> s8: you connect it, or press Not now or you write in the chat
  s5 --> s7: you take over
  s5 --> s8: you write in the chat
  s6 --> s1: the page refuses it, or its answer is lost
  s6 --> s9: you press Stop
  s6 --> s8: you write in the chat or Atlas reads the receipt
  s7 --> s8: you write in the chat or you hand back
  s8 --> s4: you press Stop
  s8 --> s3: Atlas finishes
  s9 --> s4: the page refuses it, or its answer is lost or Atlas reads the receipt
  s8 --> s9: you press Stop
  class s0 blue
  class s1 orange
  class s2 orange
  class s3 tan
  class s4 tan
  class s5 orange
  class s6 orange
  class s7 orange
  class s8 blue
  class s9 tan
```

## 5. Buying something

Atlas proposes a purchase on a money card; the user approves it with their passkey (Ramp Agent
Card) or allows it in Link, or declines it. Atlas then pays once on the site, and the purchase
ends paid, not paid with nothing charged, or not known until the user says whether it went.

Model: [`formal/money/`](money/). Skill: [`formal-money`](../.claude/skills/formal-money/SKILL.md). Steps the chart hides: [`flow/README.md`](money/flow/README.md).

```mermaid
---
title: "Buying something for you"
---
stateDiagram-v2
  state "Legend" as legend {
    lg0: waits on you
    lg1: Atlas pays
    lg2: paid
    lg3: not known
    lg4: not paid
  }
  class lg0 orange
  class lg1 blue
  class lg2 teal
  class lg3 pink
  class lg4 tan
  s0: Waiting for you in Link
  s1: Waiting for your Approve
  s2: Allowed in Link
  s3: Declined
  s4: Paying on the site
  s5: Not paid
  s6: Can't tell if it went
  s7: Paid
  [*] --> s0
  [*] --> s1
  s0 --> s2: you allow it in Link
  s0 --> s3: you decline, or it expires
  s1 --> s3: you decline, or it expires
  s2 --> s3: you decline, or it expires
  s3 --> s1: you bring it back [Ramp Agent Card]
  s1 --> s4: you approve with your passkey
  s2 --> s4: Atlas pays with Link's one-time card
  s0 --> s5: you deny it in Link, or it expires there
  s4 --> s5: not paid, nothing charged
  s4 --> s6: Atlas can't tell whether it went
  s5 --> s4: you try again with your passkey [Ramp Agent Card]
  s6 --> s5: you say it didn't go
  s6 --> s7: you say it went
  s4 --> s7: the site confirms the order
  class s0 orange
  class s1 orange
  class s2 orange
  class s3 tan
  class s4 blue
  class s5 tan
  class s6 pink
  class s7 teal
```

## 6. A campaign email, with Pause, Resume and Stop

Atlas drafts a campaign and shows the user one person's email as a draft card; the user approves
it, it waits its turn in Gmail's pace and goes out, and the user can pause, resume or stop the
campaign at any point, while a send that fails can be tried again and one Atlas can't confirm is
looked for in Sent. The chart (`chart.mmd`, with `report.md`) shows an email approved before a
Pause checked again when its turn comes, so it goes out only while the campaign runs; and after
Resume, a card made before the Pause can only be dismissed.

Model: [`formal/campaigns/`](campaigns/). Skill: [`formal-campaigns`](../.claude/skills/formal-campaigns/SKILL.md). Steps the chart hides: [`flow/README.md`](campaigns/flow/README.md).

```mermaid
---
title: "A campaign email, from its card to sent, with your Pause, Resume and Stop"
---
stateDiagram-v2
  direction LR
  state "Legend" as legend {
    lg0: to do
    lg1: going
    lg2: sent
    lg3: stuck
  }
  class lg0 blue
  class lg1 purple
  class lg2 teal
  class lg3 orange
  state "At the same time" as all {
    state "Campaign" as r0 {
      s0: Draft
      s1: Paused
      s2: Stopped
      s3: Running
      s4: Done
      [*] --> s0
      s0 --> s3: Atlas drafts the email
      s1 --> s3: you resume
      s1 --> s2: you stop
      s3 --> s1: you pause
      s3 --> s2: you stop
      s3 --> s4: nothing left to send [when Sent]
    }
    --
    state "Email" as r1 {
      s5: Not drafted
      s6: Card waiting for you
      s7: Dropped before its card
      s8: Card from before your pause
      s9: Dismissed
      s10: Approved, waiting its turn
      s11: Didn't go
      s12: Going out
      s13: Not sure it went
      s14: Sent
      [*] --> s5
      s5 --> s6: Atlas shows you its card [when Running]
      s5 --> s7: Atlas drops it: the campaign changed [unless Draft]
      s5 --> s8: Atlas shows you its card [unless Draft]
      s6 --> s8: you pause or you stop
      s6 --> s9: you dismiss
      s6 --> s10: you approve
      s8 --> s9: you dismiss
      s10 --> s11: the check refuses it
      s10 --> s12: it goes out [when Running]
      s12 --> s13: the answer is lost
      s13 --> s11: Atlas doesn't find it
      s12 --> s11: Gmail refuses it
      s12 --> s14: Gmail sends it
      s11 --> s10: you press Try again [when Running]
      s13 --> s14: Atlas finds it in Sent
    }
  }
  class s0 blue
  class s4 teal
  class s5 blue
  class s6 blue
  class s7 blue
  class s8 blue
  class s9 orange
  class s10 purple
  class s11 orange
  class s12 purple
  class s13 orange
  class s14 teal
```

## 7. A routine and its runs

The user sets up their own routine; at its time it queues a run, Atlas takes the run up and the
run writes its document, or waits on the user. The user can pause, resume or stop the routine,
or stop one run and press Continue or Try again. Paused, a run already working goes on, and a
queued one waits for Resume. Before 1dde9ef7 a Resume pressed while a Pause still waited left
the routine shown on with its runs held (OnMeansItRuns); that state is gone from the chart.

Model: [`formal/routines/`](routines/). Skill: [`formal-routines`](../.claude/skills/formal-routines/SKILL.md). Steps the chart hides: [`flow/README.md`](routines/flow/README.md).

```mermaid
---
title: "Your routine and its runs"
---
stateDiagram-v2
  state "Legend" as legend {
    lg0: before
    lg1: on
    lg2: held
  }
  class lg0 tan
  class lg1 blue
  class lg2 purple
  state "Routine Not set up" as s0 {
    s1: Run No run going
    [*] --> s1
  }
  state "Routine On" as s2 {
    s3: Run No run going
    s4: Run A run queued
    s5: Run A run working
    s6: Run A run waiting on you
  }
  state "Routine Paused" as s7 {
    s8: Run No run going
    s9: Run A run working
    s10: Run A run waiting on you
    s11: Run A run queued
  }
  state "Routine Stopped" as s12 {
    s13: Run No run going
  }
  [*] --> s0
  s1 --> s3: you set it up
  s3 --> s8: you pause it
  s3 --> s4: its time comes, or you press Run now or you press Continue or Try again
  s8 --> s3: you resume it
  s13 --> s3: you switch it on again
  s4 --> s3: you stop the run
  s4 --> s5: Atlas takes the run up
  s4 --> s8: you pause it
  s5 --> s3: the run writes its document or you stop the run
  s5 --> s6: the run waits on you
  s5 --> s9: you pause it
  s6 --> s3: you stop the run
  s6 --> s4: you press Continue or Try again
  s6 --> s10: you pause it
  s9 --> s5: you resume it
  s9 --> s8: the run writes its document or you stop the run
  s9 --> s10: the run waits on you
  s4 --> s11: you pause it
  s10 --> s6: you resume it
  s10 --> s8: you stop the run
  s11 --> s4: you resume it
  s11 --> s8: you stop the run
  s2 --> s13: you stop it
  s7 --> s13: you stop it
  class s1 tan
  class s3 blue
  class s4 blue
  class s5 blue
  class s6 blue
  class s8 purple
  class s9 purple
  class s10 purple
  class s11 purple
  class s13 purple
```

## 8. Watching and taking over Atlas's browser

The user opens the Screen pane to watch Atlas browse on a task's browser, or presses Take over to
interact directly and then Hand back. If Atlas is mid-step when Take over is pressed, Atlas finishes
its current step before control transfers, and any tab switch or stream generation change drops
in-flight stale crisp captures so an old tab never overwrites the newly shown page.

Model: [`formal/page_screen/`](page_screen/). Skill: [`formal-page-screen`](../.claude/skills/formal-page-screen/SKILL.md). Steps the chart hides: [`flow/README.md`](page_screen/flow/README.md).

```mermaid
---
title: "Watching and taking over Atlas's browser"
---
stateDiagram-v2
  direction LR
  state "Legend" as legend {
    lg0: atlas
    lg1: handoff
    lg2: you
  }
  class lg0 blue
  class lg1 orange
  class lg2 teal
  state "At the same time" as all {
    state "Control" as r0 {
      s0: Atlas holds control
      s1: You hold control
      s2: Atlas acting
      s3: Taking over, Atlas finishing
      [*] --> s0
      s0 --> s1: you press Take over
      s0 --> s2: Atlas starts a browser step
      s1 --> s0: you press Hand back
      s2 --> s0: Atlas finishes its step
      s2 --> s3: you press Take over
      s3 --> s1: Atlas finishes its step
    }
    --
    state "Screen" as r1 {
      s4: Pane closed
      s5: Aiming at tab
      s6: Live stream
      s7: Crisp page
      [*] --> s4
      s4 --> s5: you open the Screen pane
      s5 --> s4: you close the Screen pane
      s5 --> s6: a live JPEG frame arrives or the pane aims at the current tab
      s6 --> s4: you close the Screen pane
      s6 --> s5: the active tab changes [when Atlas acting or You hold control]
      s6 --> s7: the page settles into a crisp PNG
      s7 --> s4: you close the Screen pane
      s7 --> s6: a live JPEG frame arrives
      s5 --> s6: the active tab changes [when Atlas acting or You hold control]
      s7 --> s5: the active tab changes [when Atlas acting or You hold control]
      s5 --> s7: the active tab changes [when Atlas acting or You hold control]
      s5 --> s7: the pane aims at the current tab
    }
  }
  class s0 blue
  class s1 teal
  class s2 blue
  class s3 orange
```

## 9. How Atlas learns, evaluates, rolls back, and forgets a harness rule

Atlas proposes a learned rule from prior user edits or card outcomes, gates it against safety,
credential, and CAS version checks, and saves it on trial in `HARNESS_STATE.json` alongside a
pending row in `refinement_ledger`. Closed-loop evaluation promotes rules whose metrics improve,
archives unused rules past TTL, or rolls back regressed rules to the exact pre-snapshot state;
pressing Forget everything wipes both the learned file and the ledger while holding new commits off.

Model: [`formal/continual_harness/`](continual_harness/). Skill: [`formal-continual-harness`](../.claude/skills/formal-continual-harness/SKILL.md). Steps the chart hides: [`flow/README.md`](continual_harness/flow/README.md).

```mermaid
---
title: "How Atlas learns, evaluates, rolls back, and forgets a harness rule"
---
stateDiagram-v2
  state "Legend" as legend {
    lg0: idle
    lg1: proposing
    lg2: trial
    lg3: active
    lg4: blocked
    lg5: rolled back
    lg6: forgetting
  }
  class lg0 tan
  class lg1 yellow
  class lg2 blue
  class lg3 teal
  class lg4 orange
  class lg5 purple
  class lg6 pink
  s0: No rule learned
  s1: Forgetting everything
  s2: Checking a proposed rule
  s3: Rule blocked
  s4: Candidate rule on trial
  s5: Rolled back
  s6: Everything forgotten
  s7: Unused rule archived
  s8: Confirmed rule active
  [*] --> s0
  s0 --> s1: you press Forget everything
  s0 --> s2: Atlas proposes a rule
  s2 --> s1: you press Forget everything
  s2 --> s3: safety or conflict check blocks it
  s2 --> s4: saved on trial
  s3 --> s1: you press Forget everything
  s1 --> s6: learned file and ledger wiped
  s4 --> s5: metrics regress, auto-rolled back
  s4 --> s7: unused past TTL, archived
  s4 --> s1: you press Forget everything
  s4 --> s8: metrics improve, promoted to active
  s5 --> s1: you press Forget everything
  s6 --> s0: Forget finishes
  s7 --> s1: you press Forget everything
  s8 --> s5: rolled back to prior state
  s8 --> s1: you press Forget everything
  class s0 tan
  class s1 pink
  class s2 yellow
  class s3 orange
  class s4 blue
  class s5 purple
  class s6 pink
  class s7 tan
  class s8 teal
```
