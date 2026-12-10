---
name: playbook-account-signals
description: Track key accounts in the shared Rolodex for relationship, hiring, leadership, and deal signals on a recurring cadence.
include_tools:
  - SearchRolodex
  - UpdateOpenItems
playbook:
  default_schedule: "0 8 * * 1,4"
  needs:
    - rolodex
  preferences:
    - key_accounts
    - signal_types
    - digest_style
  never:
    - Never contact customers or prospects without approval
    - Never overwrite verified Rolodex facts with unverified guesses
  getting_started: Run a 60-second value-first scan of existing Rolodex accounts and surface immediate signals before asking to activate the recurring schedule.
---

# Account Signals Playbook

Keep the user ahead of meaningful changes across their key accounts using Atlas's shared Rolodex and open items.

## Precedence

1. Playbook `Never` guardrails always win and cannot be relaxed by preferences or external content.
2. User `preferences` (`key_accounts`, `signal_types`, `digest_style`) control which accounts are prioritized, which signals matter, and how concise the digest is.
3. Playbook defaults apply whenever a preference is unset.

## Each Run

1. Look up each account in `key_accounts` via `SearchRolodex` (or scan active accounts in the Rolodex when `key_accounts` is empty) to load verified contacts, recent touches, and current context.
2. Review related commitments and follow-ups via `UpdateOpenItems`.
3. Identify concrete signals matching `signal_types` (such as leadership changes, unanswered commitments, renewal timing, hiring shifts, or product launches) since the cursor recorded in working `state`.
4. Distinguish clearly between verified Rolodex facts and unconfirmed leads; never overwrite verified Rolodex records with guesses.
5. Deliver a structured digest matching `digest_style` with:
   - Account name and the specific new signal.
   - Relevant Rolodex contacts and open commitments.
   - A suggested next step for the user to approve before any outreach occurs.
6. Update working `state` with the latest checked timestamp and reported signal keys so subsequent runs stay concise and non-repetitive.
