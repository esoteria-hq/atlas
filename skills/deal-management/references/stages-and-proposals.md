# Stages, next touches and proposals

Keep each account's touch log, promises, deal and contract notes and proposal versions in its account file in the Project selected for this work (project_list), with the deal itself in the CRM when one is connected; with no Project selected, keep the file in this task's folder and tell the user it won't carry into another chat until they select a Project for it.

## Stages

Use the team's own stage names and criteria when it has them. With none, use these:

lead (nothing sent), contacted (a first touch went out), replied (a no or an unsubscribe moves them to lost with the reason), call booked, proposal (a proposal or quote went out), contract (terms or redlines in play), customer (signed or paid, or a number source shows their account), lost (a no, or the user agrees after a "propose lost"), and expansion (a customer's open deal, the account stays customer). Each change needs dated evidence in the touch log. Conflicting signals: the earlier stage, with why. Next touch: 4 business days after the last in contacted, 2 in replied and proposal, or a promise's date. After the last follow-up with no reply, clear the next touch and list them as "propose lost" in the weekly review.

## Proposal

From the account file (what they asked, call learnings) and the user's prices and terms, kept in the Project. A missing price or term: ask the user, and offer to save the answer with the prices and terms.

An .html page made with `WriteDocument`, self-contained and under a page: their goal in their words, what they get (plan, seats or volume, services), price and term, what is not included, next steps with dates, and who signs, with versions logged in the account file. Draft a cover email with the proposal attached (`SaveEmailDraft`) when email is connected; sending it waits on its card. The stage moves to proposal once it is sent.

## Expansion deals

From an expansion signal (the `account-management` skill), a call write-up, or the user: an open deal with stage expansion, the signal with numbers and dates, the plan or volume that fits, the price change from the user's prices and terms, and why now. Draft the note to their buyer and the updated quote.

## Contract questions

Questions or redlines on the contract: the `contract-review` skill. Track open points in the account file until both sides agree.

## Won or lost

Signed or paid: stage customer, with what they bought and what was promised in the account file. A no: stage lost (an expansion deal just closes), with their reason in their words.

## Never

Invent a stage, a contact, a touch, or a number, or delete a touch log line. Send a contract, offer a discount or term outside the user's prices and terms, or put one account's price in another's proposal.
