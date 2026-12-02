# A changing page is rechecked within its time

`2026-10-17-public-frames-are-inspected-before-private-capture.md` retries a failed frame
inspection from the beginning at most four times. On ad-heavy pages (Amazon, 2026-10-21) ad frames
reload faster than four tries settle, so every read of the page said "A frame navigated during its
privacy check" and Atlas could not see it.

A check that failed because the page changed (a frame navigated, loaded or was replaced) is now
retried, still from the beginning and with the same backoff, for half of the time its caller has
for the whole action; any other failure keeps the four tries. Every caller passes its own time.
Nothing is released from a partial inspection, and a page that never settles is still refused with
the same words, only later.
