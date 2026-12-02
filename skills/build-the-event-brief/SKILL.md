---
name: build-the-event-brief
description: "Use when the user plans or starts a new event (a meetup, customer dinner, workshop, launch party or launch event, customer roundtable, offsite or conference booth), or hands over notes, a doc, a spreadsheet, or a calendar invite for one: the event brief with its measures, dated deadlines and what is blocking, the start of producing the event end to end."
---

Inputs: whatever they have. One sentence, pasted notes, a doc, a spreadsheet, a vendor quote, or a calendar invite. One line is enough to start.

1. Read what they gave you and say back what you found before you change anything.
2. Fill these fields, and write unknown where you do not know instead of guessing: event name, event type, date, start and end time, timezone, city, venue, room, headcount target, audience, whether guests travel in, the one outcome that makes this worth doing, budget, owner, and the crew with what each person covers.
3. Turn the outcome into two or three measures they can actually check afterwards. Registrations against attendance, meetings booked, sign-ups, or plain headcount in the room.
4. Count the days to the event and put dates on the deadlines that move: venue contract, catering headcount, hotel block cutoff, print and signage files, AV run-through, invite send, and the reminder sends.
5. List what is blocking. Anything with no owner, no date, or no confirmation goes here.
6. Show the brief in chat, take one round of edits, then save it and start the run of show (the `run-of-show` skill) in the same reply.

Output: the brief, the dated deadlines, and the blocking list.

Offer once the routines that keep an event on track: a countdown check each weekday morning, a day-of brief on the morning of the event, and a recap draft two days after, all in the user's timezone. Set up only the ones they say yes to, with the `writing-routines` skill.

Fallbacks: no venue yet means you build around the date and headcount and flag venue as the first decision. No budget means you say so and keep money out of the plan until they give you one. A file you cannot read means you ask them to paste the text.

Save it as the event brief in the event's folder, `events/<event>-<date>/`, in the Project selected for this work (project_list): one folder per event, named for the event and its date. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.
