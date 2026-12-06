"""Real-shaped emails for the tests: raw RFC 822 files in `tests/fixtures/emails`, each built the
way its kind of sender builds mail, to read through `Mail.from_raw` (the Gmail fake) or
`OutlookMail.from_raw` (the Outlook fake). The user is rowan@example.com.

- promo-mailchimp: Mailchimp. A plain part of `( https://… )` tracking links, table HTML, a
  `<style>` block, a remote banner and social icons, a 1x1 open pixel, a button link, an emoji
  subject.
- promo-hubspot: HubSpot. `<https://…>` plain links, a hidden preheader, `hs-` classes, a remote
  stylesheet, an open pixel.
- outlook-reply-logo-disclaimer: Outlook. MsoNormal HTML, a `From: … Subject:` quoted reply, a
  signature logo shown by `cid:` (image001.png, inline), a legal footer, one real PDF.
- gmail-thread-1 … 6: a Gmail back-and-forth between Priya Shah and the user (who sent 2 and 4),
  each quoting the whole history (`gmail_quote` blockquotes, "On … wrote:" in plain), Priya's
  Gmail signature.
- iphone-reply: iPhone. Plain text only, "Sent from my iPhone", `> ` quotes, a long link wrapped
  by quoted-printable.
- apple-mail-inline-photo: Apple Mail. A photo inline with a Content-ID that no `cid:` shows, so a
  real attachment, between two HTML parts.
- forwarded: Gmail's "---------- Forwarded message ---------" block.
- calendar-invite: Google Calendar. text/calendar beside the HTML, invite.ics attached, RSVP links.
- calendar-invite-updated: Google Calendar's updated invitation (SEQUENCE 1) to a daily call set on
  New York time (DTSTART with TZID, RRULE, a VTIMEZONE), sent before New York's clocks went back;
  its words give the new and old times on the guest's Kolkata clock as they were then.
- plain-text-only: Mutt. Plain text, a very long bare link, a "-- " signature.
- non-english-emoji: German, quoted-printable UTF-8, an RFC 2047 emoji subject and sender.
- newsletter-links: Substack. Many long links, bare and in words, a footnote, an open pixel.
- html-only: one base64 text/html part, no plain alternative.
- signature-remote-logo: a Gmail signature with a remote logo, social icons and a banner.
"""

from pathlib import Path

CORPUS_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "emails"


def names() -> list[str]:
    """Every sample's name, without `.eml`."""
    return sorted(path.stem for path in CORPUS_DIR.glob("*.eml"))


def raw(name: str) -> bytes:
    return (CORPUS_DIR / f"{name}.eml").read_bytes()
