# Captchas are attempted before Take over

Atlas used to hand every captcha to the user: the tool descriptions said "Never automate a
CAPTCHA", every challenged page read said "Do not automate the challenge", and a pixel
observation refused any page showing one
(`2026-10-21-a-framed-page-can-be-worked-from-a-screenshot.md`). Grok's agent tries every captcha
itself (an "I'm not a robot" checkbox, a press-and-hold, a puzzle, a picture, a slider) and hands
the screen over only after it tried and could not get past it. Most checkboxes and holds clear
for a real Chrome on the first try, so asking the user for each one cost them a trip to the
Screen for nothing.

So Atlas now tries first. Cloudflare's check and a CAPTCHA come back on the page with words that
say to try them; the browser tools gained a press-and-hold (mode `hold` with `hold_ms`, on a
numbered element or an observed pixel); a challenge page can be observed, so a puzzle or picture
is worked through the pixel tools. Take over follows only a failed attempt. A sign-in page still
refuses observation, and the user still signs in themselves.

What stays: no paid solving service, browser-use's paid cloud included; every input keeps its
evidence, privacy and control checks; pixel input inside another site's frame is still refused,
so a captcha in such a frame is clicked by its snapshot number or, failing that, handed over.
The cloud computer counts per site and day how many challenges Atlas attempted, passed and handed
over (`challenges.json`'s `outcomes`), so how often trying pays off rests on data. Trying is
capped in code, not left to the prompt: after two clicks, holds or drags leave the same challenged
page standing, the cloud computer refuses another and tells the run to hand the user the Screen.
