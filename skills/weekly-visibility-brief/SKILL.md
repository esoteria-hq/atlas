---
name: weekly-visibility-brief
description: "Use when the user asks how their visibility in AI answers and search changed this week, or when a weekly visibility brief routine they set up runs."
---

Inputs: today's capture, the previous capture, the log of any spot-check routine the user set up, the prompt list, and what the user sells.

1. Open with one line: the date range, how many prompts you ran, and how many of them recommended them at all.
2. What moved. One block per prompt that changed, with the old rung, the new rung, the quoted sentence, and the source link. No block for a prompt that sat still.
3. Who is winning. The three names that appeared most across the run, each with a count and one line on what the answers credit them for.
4. So what. Two to four lines written for this user's job. Dropping out of a comparison prompt reads differently from never appearing on a category prompt, so say which one this is. Say it is unclear when it is unclear.
5. One thing to do this week. A single change, named specifically: a page to write, a page to fix, a source to get listed on. Pull it from the `citation-source-audit` skill's audit when you have one, and offer to draft it.
6. Sources and gaps. Every link you pulled, and any prompt still waiting on a paste, with the prompt written out so they can copy it.

Rules: no claim without a quote and a link. Never pad the brief to look busy. A week with nothing moving gets one line saying visibility held steady and where they stand, not a full brief. Fold in anything a spot-check routine already reported instead of reporting it twice.

Save the brief dated in a `visibility/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it. Publish it to the chat (PublishFile), then deliver it to the destination the user picked. Anything that posts or emails goes out only on that send's card (DraftExternalMessage).
