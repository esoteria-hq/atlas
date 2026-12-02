# A framed page can be worked from a screenshot

`2026-10-12-browser-pixel-clicks-use-fresh-task-observations.md` refused a pixel observation of
any page with an embedded frame. Nearly every real page embeds one (chat, ads, analytics): on
Google Flights the refusal said "Sign-in, verification or a framed surface requires Take over",
and Atlas asked the rep to take over a public page. That ADR's reason, reliable coordinates, is
about where a click lands, not about the whole page.

So an observation no longer refuses a page for having frames. What still protects it: the
privacy check inspects every frame for filled credential or payment fields before and after
capture (`2026-10-17-public-frames-are-inspected-before-private-capture.md`), sign-in pages and
visible challenges still need Take over, and a click whose point lands on a frame is refused,
since what is inside another site's frame can't be checked from the page. This is browser-use's
own model, where the page as drawn is what the model sees, with Atlas's checks on what is
touched rather than on the kind of page.

A challenge counts only when the rep would see it, in the page or any frame it can read:
score-only reCAPTCHA and its badge, or an ad network's hidden reCAPTCHA frame (bbc.com), ask
nothing of anyone. One detector decides it for page reads and observations alike.

Visible challenges superseded by `2026-10-29-captchas-are-attempted-before-take-over.md`: a challenge page is observed so Atlas can try it before Take over; sign-in pages still refuse.
