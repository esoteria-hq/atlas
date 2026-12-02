---
name: filler-and-pacing-check
description: "Use when the user wants to sound sharper on calls, or asks about filler words, hedging, rambling, or how they come across: run a fast delivery pass on a transcript or recording."
---

# Filler and pacing check

Inputs: a transcript or a recording. Audio sent in chat is transcribed for you; read it with ReadMessageFile, and say when the transcript came out rough.

Atlas can't do this step yet: video ingest.
## Steps
1. Count filler by exact phrase and show the top five with counts and a rate per minute. Um, uh, like, you know, right, sort of, basically, honestly.
2. Mark the hedges that weaken an ask. Just, kind of, maybe, I was wondering if, sorry to bother, does that make sense. Quote the three worst sentences and rewrite each one flat and direct.
3. Pacing. Longest run without stopping with its timestamp, average turn length, and the two other longest runs. For each, name the sentence where they should have stopped and handed it back.
4. Apologies and permission-asking. Count the times they apologized for taking time or asked permission to ask a question.
5. Rewrite two things word for word: their opening two sentences, and their closing ask.
6. One habit for the next call and how to practice it in thirty seconds before dialing.

Output: the filler counts with the rate, three rewritten sentences, the pacing marks, and one habit.

Rules: count only what is in the text, never estimate a rate you did not measure. Say when the transcript is too rough to trust a count. Report this straight and never make a joke of it.

Save the filler rate dated in the coaching log so the trends read can track it.

The coaching log is a file, `coaching-log.md`, in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.
