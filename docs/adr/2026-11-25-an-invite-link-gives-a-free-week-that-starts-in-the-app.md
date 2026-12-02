# An invite link gives a free week that starts in the app

Status: accepted (2026-11-25).

Every Account has one invite link, good for ten guests (Linear ESO-405). A guest who opens it
signs in with Google or Microsoft and holds a place; nothing else happens then. Their free week, a
Free plan of seven days, starts the first time they sign in to the desktop app, or when they ask
for it in the browser because they have no Mac. Their Atlas is built at that moment, not before,
and the inviter earns 3 days (ESO-407, An inviter's 3 days below).

Until now the only way in without paying was the guest list: Esoteria typing emails into
`profilectl free-plan`, each Free plan ending on a fixed calendar date
(`docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md`). That stays, for
testers Esoteria picks. The invite link is for users to pass Atlas on themselves, in person as a
QR code or as a link.

## Why the week starts in the app

An invite is mostly opened on a phone, away from the guest's Mac, often days before they install
anything. A week counted from the scan would be half gone before they saw Atlas work. So joining
only records the guest (`guests`, in the Accounts store) and the week's clock starts at the trade
that makes their first desktop Device (`POST /desktop/token`).

It also keeps the server's room for people who turn up. Each Atlas takes a profile and a cloud
computer; a guest who scans and never installs holds neither.

## What follows from it

- **A guest has no Plan until they start.** Between joining and starting, the Account is signed in
  with no Plan, as any newcomer is; the Plan's page sends them back to the invite's own page
  instead of showing a price or putting them on a full server's waiting list. Delete my account
  still reaches its form there. A guest who gets a Plan before starting has nothing left to start:
  their invite link opens their Plan, and no reminder to start goes out.
- **Only someone new gets a free week.** An email that joined through an invite link, or had a
  Plan, is kept as not new for good (`not_new`, in the Accounts store), even once its Account is
  deleted, and can't join through any link: a link is no way to restart an ended Plan for free,
  and deleting the Account and signing in again is no way to a second week. The place it took
  stays taken. Starting the week never replaces a Plan the guest got some other way.
- **A place is taken at joining, not at starting**, so ten scans use an invite up even if only
  three install. The count is what the inviter sees and keeps a link from being posted publicly
  for an unbounded number of Atlases on Esoteria's model key.
- **On a full server the week waits.** A guest who starts with no room joins the waiting list with
  the week not started, and the builder starts it when it offers them the room.
- **The builder sends the emails** (the download link at joining, a reminder 18 hours later if the
  week hasn't started, the end of the week two days ahead), since only it can send mail. They go
  within its one-minute sweep.
- **The week's model spend has a limit**, its Model allowance
  (`docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md`).
- **The guest outlives the inviter.** A guest keeps their place and week when the Account that
  invited them is deleted.

## The invite on the user's phone

Atlas runs on a Mac or in a browser on a computer, and a user passing Atlas on at a party has
neither in their hand. So each invite link has a phone page (`/invite/<code>/show`, Linear
ESO-406): the invite link's QR code filling a phone's screen, with its places left, made to be
saved to the home screen as "My Atlas invite". Settings › Invite puts it on the user's phone by a
second QR code to scan from the screen, or by email.

- **The phone page needs no sign-in.** Its address carries the invite's code, and anyone holding
  the code can already join through `/invite/<code>`, so showing the code's QR to whoever opens the
  page reveals nothing the code didn't. A sign-in would also break the page saved to the home
  screen, which opens with no cookie of the browser's on an iPhone.
- **Its QR is always the invite link, never its own address**, so a guest who scans it lands on the
  invite, not on a page for the user.
- **The QR codes on server pages are drawn on the server** (segno, as SVG), never by an outside
  service that would see every invite link.
- **The gateway records the ask to email it, and the builder sends it** within its minute sweep,
  since only the builder sends mail. Asks made between sweeps are one email.

## An inviter's 3 days

Each guest whose week starts earns their inviter 3 days, once (Linear ESO-407). The days count at
the same moment the week does, so a link opened and never installed earns nothing, and a faked
invite earns nothing either.

- **The builder grants them, not the sign-in.** A sign-in only records that the week started, as
  before. The builder's sweep finds each started guest with no reward settled and settles it.
  So a slow or broken Stripe can never fail a guest's sign-in. The cost is up to a minute's wait
  for the days.
- **A Free plan with an end gets 3 days on that end.** The new end and the guest's settled reward
  are written in one transaction.
- **A paid Plan's next charge moves 3 days later.** The subscription's `trial_end` is set to the
  current period's end plus 3 days, with `proration_behavior=none`. Stripe documents this as the
  way to move a billing date: the days already paid for are kept, a $0 invoice is made now, and
  the monthly charge falls on the new day from then on. Stripe's pause (`pause_collection`) was
  the other choice. It voids or holds whole invoices while it lasts, so it can't move a date by
  3 days.
- **Asking Stripe twice moves the date once.** The date asked for is kept on the guest before
  Stripe is called. A retry asks for the same date. A push that landed but whose answer was lost
  shows as a trial ending on that date, and is settled with no second call. A failed call leaves
  the reward owed and is tried again at the next sweep. The inviter's later guests wait behind it,
  so two guests can't both aim at the same date.
- **A failure never stops the sweep, and a refusal stops being retried.** A timeout, a lost
  connection or a 5xx from Stripe is retried at every sweep for as long as it lasts; Slack hears
  of it once. So is anything else that goes wrong in the step. A refusal is different: a 4xx that
  isn't a conflict or a rate limit, which asking again won't change. After Stripe refuses the same
  guest 5 sweeps in a row (5 minutes), the reward settles as nothing, Slack hears it once, and the
  inviter's later guests go on. Retrying it forever would hold every later guest of that inviter.
- **No days where nothing would change, and none back for an ended Plan.** A Free plan with no end
  already has none to extend. A Plan that ended doesn't restart for free. A paid Plan in its
  payment grace or set not to renew waits: once it pays up or renews again the days are given,
  and if it ends they are not.
- **The inviter is told** by email when days are given, and Slack hears it. `profilectl invite`
  lists what each guest earned, and the app's Invite section can read the same row once it shows
  it.

## Considered Options

- **The week starts at joining**: one step fewer, but the guest loses the days before they reach
  their Mac, and every scan would build an Atlas whether or not it is ever opened.
- **An invite code typed into the app**: works without a browser sign-in on the phone, but the
  guest must keep a code from the party to their Mac; signing in on the phone ties the invite to
  their email, so the Mac needs nothing but the same sign-in.
- **A Stripe trial on the paid Plan**: gives the end-of-week charge for free, but asks for a card
  at a party, which is the step most likely to lose the guest.
- **A phone page behind the website's sign-in**: no one but the user could open it, but it hides
  nothing the code doesn't, and the page saved to an iPhone's home screen would ask to sign in
  again, at the party.
- **A screenshot of Settings' QR on the phone**: needs nothing built, but its places left go
  stale, and it is lost among the user's photos.
