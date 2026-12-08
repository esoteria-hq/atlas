# Security

Atlas reads people's mail, calendars and apps, keeps their passwords in a Vault, and can send,
pay and change things for them. A security hole in Atlas reaches all of that, so please report
one privately.

## Report a problem

**Don't open a public issue.** Report it through GitHub's private reporting:
[Report a vulnerability](https://github.com/esoteria-hq/atlas/security/advisories/new) (the
Security tab, then **Report a vulnerability**). If you can't use GitHub, email
support@esoteria.ai with "Security" in the subject.

Tell us:

- what an attacker can do, and what they need first (a stolen token, a page Atlas opens, a
  message in the user's inbox, access to the same computer);
- the steps to make it happen, or a proof of concept;
- the Atlas version (About Atlas in the app menu) and where it runs (Mac, Linux, Windows, Docker).

Leave out any real person's mail, keys or data. If you need to show Atlas reading something,
use an account and a message of your own.

## What happens next

We reply within three working days to say we have it, then keep you told as we fix it. Once a
fix is released, we publish an advisory and credit you, unless you'd rather we didn't.

Please give us a reasonable time to release a fix before you talk about it publicly.

## What counts

In scope: the engine, the desktop app, the installers (`scripts/install.sh` and `scripts/install.ps1`),
the Docker image, Atlas's own Chrome and its cloud computer, and the skills and prompts in this
repository. For example:

- a way past a card: Atlas sending, paying, deleting or changing access without the user's yes;
- a page, email or document that makes Atlas act for someone other than its user (prompt
  injection that crosses that line);
- a key, token or Vault secret leaving the user's computer, reaching the model, or landing in a
  log, trace or debug report;
- another program or another user on the network reaching the engine without its token.

Out of scope: the services Atlas connects to (report those to their owners), problems that
need the attacker to already control the user's account on their computer, and a model saying
something wrong when nothing acted on it.

## Supported versions

We fix the newest release. Update with the installer, or let the desktop app update itself, before
reporting.
