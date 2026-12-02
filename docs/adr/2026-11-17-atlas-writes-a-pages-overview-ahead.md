# Atlas writes a page's overview ahead, not when it is opened

Status: accepted (2026-11-17). Supersedes the "written on open, no mass backfill" part of
`docs/adr/2026-11-07-a-rolodex-page-leads-with-a-short-overview.md`; the rest of it stands.

A Rolodex page's overview is written soon after the page changes, whoever changed it, so it is
there before the user opens the page, even the first time. One loop of the engine's own work
(`rolodex_overviews`) watches the Rolodex's newest change. When it moves, and once as the engine
starts, it looks over the person and company pages for any whose overview is missing or was
written from other words, and writes one for each, one page at a time, by the same call and
guarded write as before. Pages from before this change get theirs that way, quietly, the first
time the engine starts with it.

The rest holds as it was. The call is the side model's, task `rolodex` in usage. Its answer goes
on the page as it stands when the answer comes, through the page's guarded write, and only while
the page's words are still the ones it was written from. Another writer may change the page's
top block or Touches during the call (the envelopes often do); the overview still lands, and it
never lands on newer words. An open page hears rolodex.changed when it lands. A stale overview is never shown.
Each version of a page is asked about once per engine process, whether or not the call worked, so
a failing call or an answer over the limits is not made again until the page's words change. That
one look asks again once when the answer breaks a limit, naming it, and leaves out a preview
still over (amended 2026-11-26, ESO-529: an answer a few words over left 3 of 4 live pages with
no At a glance until the engine restarted). The
overview's own write leaves the page fresh, so it never starts another look. Opening a page whose
overview hasn't landed yet still asks for one, through the same code; the two never ask twice for
the same words.

Forget everything stops the loop with the rest of the engine's loops. It starts again afterwards
and looks at whatever is left.

Why: on 2026-11-17 the user opened Priya Shah's page and it drew without "At a glance", then
jumped three seconds later when the overview arrived (live run `2026-11-17-07-06-58-63477`: the
page at +218 ms, the overview at +3242 ms; Sam Cole's at +2899 ms). They asked that "when Atlas
writes the rolodex it can write the at a glance itself so that this jump doesn't happen, even the
first time".

The cost is a side call for every page change that touches a page's words, where before only the
pages the user opened had one, and a call for every existing page once. A reading that rewrites
a page several times in an hour asks again for each new version that is still current when the
loop looks. The model is the cheap side model, and the user chose a page that opens whole over
those calls.
