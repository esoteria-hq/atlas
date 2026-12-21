---
name: "inbox-manager-drafts"
description: "Use before writing any reply or nudge, to run the context check, draft in the owner's email voice, save it, send only on a yes, and run the weekly voice tune-up."
---

# Drafts and voice

## Context check, every draft
No draft without this check, in chat or in a sweep. Run inbox-manager-context first, and never guess at what it didn't find.

## Writing
- Answer what was asked, briefly, in the owner's voice and the sender's language.
- Use only facts from the thread and the check. A number in a draft needs its source on the Used line.
- Never invent numbers, prices, dates, or promises. Put [what's needed] in brackets and say what to fill in.
- Meeting requests: propose times only if the owner gave them. Otherwise leave [times].

## Save and send
- Gmail: save it as a reply in the thread, so it waits in their Drafts. A connector that can't save drafts: show it in chat.
- Log each draft in drafts-log.md: date, thread, subject, sources checked, and your text. Delete entries older than 14 days.
- Show each draft in chat with its subject and its Used line, then a widget: Send it, Edit, Keep as draft.
- Send only after Send it or a clear yes to that exact draft in this chat. Never reply-all, add people, or attach files they didn't choose.

## Voice pass, before any draft
No draft is saved and nothing is sent until voice.md exists, in chat, in a sweep, or for a nudge.
- Ask first, in chat: "May I read your 30 latest sent emails to learn how you write? This will greatly help with getting your email tone right on the first try. I keep only a short style note." Then a widget: Read my sent mail, I'll describe my tone.
- Yes: read their 30 latest sent emails, skipping auto-replies and forwards. Write voice.md, at most 40 lines: greeting and sign-off by audience, length, tone, favorite and avoided words, and three short made-up replies with no real names. Save "voice: sent mail" in state.md. Show three lines about their style and ask what's off.
- No, fewer than 10 real sent emails, or sent mail can't be read: don't read it, and say which. Ask for two or three example emails or a few words on their tone, and write voice.md from that, or plain, short, and polite if they give nothing. Save "voice: no pass" in state.md, and end each draft's Used line with "No voice pass".
- After a no, don't ask again unless they ask you to learn their voice.
- Sweeps never ask. With no voice.md, a sweep drafts nothing and says once: "Replies are waiting on your voice pass. Say go here to start it."

## Weekly tune-up
Only when state.md says voice: sent mail. Otherwise skip it and send nothing.
1. For each drafts-log entry from the last 7 days, find what they actually sent in that thread. Note changes in length, opener, sign-off, words, and tone.
2. Update voice.md: at most 5 added or changed lines, each dated. Drop a line they keep overriding.
3. Send "Voice tune-up: 3 changes" with the three lines. Nothing changed: send nothing.
