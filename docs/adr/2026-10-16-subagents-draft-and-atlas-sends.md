# Subagents draft and Atlas sends

A Subagent no longer runs a send, a launch or a spend (`email.send`, `instantly.send`,
`app.launch`, `credits.spend`) even where the scope check would let its parent's request run it
Stacked: the exact draft comes back in its report and Atlas, which put the parts together, turns it
into a card or runs it within the request itself. Ordinary edits and free app changes still run
from a Subagent within the root task's scope. Atlas's own lookups stay a Subagent's only while its
task family has a paid Sales quote that still covers them, named in its assignment from the
server's records. This narrows `docs/adr/2026-10-14-subagents-report-to-the-agent-that-assigned-them.md`,
where requested Stacked sales work still executed from a Subagent: a Subagent sees one part of the
task, so what reaches people or spends the user's money is decided where the whole task is seen
(`.scratch/instructions-rewrite/design/part2/group_2.json`, entry 2.0). A computerUse Subagent's
website send goes its own way since 30 Oct 2026
(`docs/adr/2026-10-30-website-sends-from-computeruse-go-grok-bots-way.md`).
