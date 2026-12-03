# 08: Questions follow Grok Bot

**What to build:** The question tool always takes 2 to 4 one-line options (or a choose-all-that-apply list), keeps "Or write your own answer", marks a destructive option red, and drops text-only and file questions, option descriptions and the optional (non-blocking) question. A question ends Atlas's turn, and a second one in the same turn is refused. The answer arrives as the user's visible message `[Answering your question <id>: "<quote>"]` and the choice; Dismiss in chat produces the dismissed note; a typed reply instead produces the typed-instead note. The prompt takes Grok Bot's rule: decide and proceed, ask only when a wrong guess has real consequences, and use the card, never a question in prose. Dismiss on Approvals still stops the work.

**Blocked by:** 01, 03

**Status:** done

- [x] A question with fewer than 2 or more than 4 options, or with no options, is refused
- [x] Multi-select returns one choice per line
- [x] The question ends the turn; a second in the same turn is refused with Grok Bot's text
- [x] Answer, Dismiss and typed-instead each give the model the exact text
- [x] Prompt text updated and covered by the prompt tests
