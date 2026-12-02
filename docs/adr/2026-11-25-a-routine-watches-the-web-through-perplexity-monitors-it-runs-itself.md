# A routine watches the web through Perplexity monitors it runs itself

A routine's schedule can watch the web for a topic (a company raising money, a competitor's
launch, news about a person or a market): a `web` watch, one more kind beside a public page, a
feed, Hacker News and a mailbox. Its looking is done by a monitor of Perplexity's Monitor API
(<https://docs.perplexity.ai/docs/monitors/overview.md>), which searches the web for the watch's
query, keeps only results new to that monitor and judges each against what the user is looking
for. The watch's snapshot is the newest findings the monitor has turned up, so the free
comparison every watch has stays as it is: a run with nothing new finishes quiet with no model
call, and new findings wake the run with Atlas's change message, where the model decides what
the user hears.

Atlas runs the monitor itself. Each run of the routine resumes the monitor, runs it once, reads
the run and pauses it again; the monitor's own schedule, which Perplexity requires, is the
longest it allows (31 days) and only fires if Atlas left it running. Perplexity bills each
succeeded run, and a paused monitor runs nothing and doesn't count toward the account's cap on
active monitors. So nothing bills on a schedule Atlas doesn't hold, which is what
[Xquik remote monitors require a provider total charge cap](2026-10-11-xquik-remote-monitors-require-a-provider-total-charge-cap.md)
asks of a provider's monitor: a monitor Atlas loses track of costs nothing. Each run is charged
against its task's allowance like a web read.

Stop and Delete leave the routine's monitor paused, since Switch on and Undo bring the routine
back with its history. A watch that changes gets a new monitor and starts a new baseline; the old
monitor is deleted on the routine's next run.

Considered: Perplexity's webhooks, with the monitor on its own schedule. They need a public
door on the server routed to each profile, and a monitor on its own schedule bills whether or
not Atlas still holds it. Parallel's Monitor API has no pause and no single-page target, and
costs three to ten times more per run. Watching a page stays on Tavily's fresh read; anything
behind a sign-in (LinkedIn profiles) no web monitor can see.
