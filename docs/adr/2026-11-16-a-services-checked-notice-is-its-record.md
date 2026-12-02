# A service's checked notice is its record

Status: accepted (2026-11-16).

Every email the model reads carries a `sender_check`: the receiving mail server's word on who
sent it, from the first Authentication-Results header (`mail_evidence.sender_check`, by
`mail_authentication.verdict`). It reads "passed" or "failed" for the From address's domain,
"missing" when no server checked it, or "the user's own mail". It replaces the raw header in a
Wake-up's preview and fresh read, and is new in ReadEmailThread and first discovery's snapshots.
The run's Untrusted content says what it settles (`prompt_sentences.CHECKED_NOTICES`, in the
chat's, Compose's and the Subagents' prompts). An automated notice from a service whose
sender_check passed for that service's own domain is the service's record: the people it names
by address did what it says. Atlas takes it as done and redoes any waiting work it changes. None
of these is a reason to doubt it: it overtakes older mail, Atlas finds no trace of the steps
before it, or whoever used the service chose the document's name. A notice is doubted only for
a sign Atlas can name: the check failed or is missing, the domain isn't the service it names, or
that service's own record disagrees. Then Atlas keeps the work as it was and says which sign it
showed. A Wake-up on an email also says the changed email's
sender check again under its first look, with what it settles
(`event_messages.checked_sender`), since that is where the run weighs the change.

Why: in live run `2026-11-15-22-41-22-33155`, DocuSign's "All parties have completed" woke Atlas
and withdrew Dana's draft as news should
([News never waits behind the user's decision](2026-11-16-news-never-waits-behind-the-users-decision.md)).
The Wake-up's preview held "dmarc=pass header.from=docusign.net", and the run cited it, yet it
called the notice a possible lure. Its reasons were that Dana had asked for the form a minute
before, and that the user's Sent mail held no envelope, which a service's own sends never put
there. Its new draft still promised the form "by Friday" and asked Dana about the envelope. The
same mail in run `2026-11-15-22-40-52-32950` closed the item as signed, and in run
`2026-11-15-21-22-35-75457` the card asked whether the notice was "a spoof". The evidence was
there as a raw header. No rule said what it settles, so each run decided by feel.

With the sender_check and the first rule, three of four live runs took the notice as done
(`2026-11-16-06-13-25-76076`, `2026-11-16-06-17-14-78312`, `2026-11-16-06-40-58-94806`). In
`2026-11-16-06-42-51-95365` the run quoted the passed check and still doubted it: "that only
proves DocuSign's own platform sent it: an envelope can be created with any document name and
any signer's name". It also leaned on Dana's earlier email and on finding no earlier envelope
mail, which the rule already ruled out. So the rule now says what a passed notice settles and
what doesn't count against it, and the Wake-up's own message repeats the check.

## Considered options

- **Trust mail from known services by name.** Rejected: a forged From line passes a name check,
  and a list of services is one more thing to keep up. The receiving server's check is evidence
  any notice carries.
- **Fix the fixture's notice alone.** Rejected: its sender (`dse_NA3@docusign.net`) and its
  passing check are what a real DocuSign notice carries, so a real one would meet the same doubt.
- **Keep the raw header beside the verdict.** Rejected: it gives the model a header to parse and
  misread, and nothing reads it but the verdict. The observation's own `message` keeps
  `authentication_results` for the routine filters.

## Consequences

- A notice read only through Mail.app on the Mac carries no sender_check, since its helper reports
  no headers. By the rule it stays unconfirmed.
- A forged notice whose domain passed for itself (`docusign-secure.example`) is still doubted,
  because its domain isn't the service it names.
