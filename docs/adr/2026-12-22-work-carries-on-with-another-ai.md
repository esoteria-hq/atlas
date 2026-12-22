# Work carries on with another AI

A user brings Claude, ChatGPT and Gemini, and each has a limit. When one ran out, or they wanted
another's judgment, the work stopped or started over. Atlas Code's switch sent the next program only
the newest message, so it knew nothing of what came before.

## Decision

Atlas's own record of a chat is the whole of it. Whichever AI works next is told from that record.

- **A chat** already goes to each plan with everything said and done in it. One pinned to a plan's
  model now carries on with the other plan at a limit, as every other chat does, on that plan's own
  model. The user's choice is kept for when it resets.
- **An Atlas Code chat** keeps one row for each program that worked in it
  (`store.code_program_sessions`): that program's own conversation, and how far into the chat it has
  read. Its next turn is told what it missed, then what the user asks (`harness.code_handover`). So a
  new program hears all of it, one switched back to resumes and hears the rest, and one that worked
  all along hears only the new message.
- **At a coding program's limit the user presses to carry on**; Atlas doesn't switch by itself. The
  next program has its own permissions and account, and sends the code to another company.
  Pressing sends a message of its own. Asking the question again would take back what the stopped
  turn had done.
- A turn a program refused doesn't count as read: it is told that part again.
- The prompt goes on stdin. A command line is cut at 32 KiB on Windows and any program can read it.
- A program that no longer has its conversation (they are cleaned up after some weeks) is started
  afresh on the record.
- A model is passed only to a program that runs it.

**Gemini.** In chats, a Gemini plan can't be used and an API key can: Google's terms bar its plans'
sign-ins outside its own programs. In Atlas Code its own Antigravity CLI runs unmodified over the
Agent Client Protocol, which section 6 of the Antigravity terms and its FAQ permit by name (read 22
December 2026, antigravity.google/terms and /docs/faq). A reply on Google's developer forum says
otherwise for consumer plans, from an account not marked as staff. The developer should get it in
writing before promoting it.

## Considered options

- **Have the last program write a summary.** Rejected: it is asked when it has just run out.
- **Give the next program the last one's own transcript.** Rejected: three formats, on another
  company's terms, holding file contents the next one can read from disk.
- **Send every tool result.** Rejected: long, soon out of date, and the files are there. The record
  names each file changed and command run.
- **Switch coding programs by itself at a limit.** Rejected for now, as above.

Measured on a real Claude Code (haiku) taking over five jobs: 5 right with the record both
times, 0 and 1 without (`evals/code_handover`).
