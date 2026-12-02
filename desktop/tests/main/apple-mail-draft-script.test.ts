// The draft script itself, run against a stand-in for Mail.app: a draft counts as saved only when
// one more draft with its subject shows in Drafts after saving (an older draft with the same
// subject doesn't count), and a reply's account is the account of the message it answers.
import { runInNewContext } from "node:vm";
import { describe, expect, it } from "vitest";
import { MAIL_SCRIPTS } from "../../src/main/apple-mail/scripts";

interface Draft {
  subject: string;
}

/** Mail.app as the draft script touches it: two accounts (iCloud first), a message in Work's
 * Inbox to reply to, Drafts holding `drafts`, and a save that keeps the draft when `keeps`. */
function fakeMail({ drafts, keeps }: { drafts: Draft[]; keeps: boolean }) {
  const account = (name: string) => ({
    name: () => name,
    mailboxes: { byName: () => null },
  });
  const accounts = [account("iCloud"), account("Work")];
  const message = { id: () => 7, subject: () => "Pricing" };
  const inbox = {
    name: () => "INBOX",
    account: () => accounts[1],
    messages: { whose: () => () => [message] },
  };
  const outgoing = (subject: string) => ({
    subject: () => subject,
    content: () => "",
    ccRecipients: { push: () => undefined },
    toRecipients: { push: () => undefined },
    save: () => {
      if (keeps) drafts.push({ subject });
    },
    close: () => undefined,
  });
  const Mail = {
    accounts: Object.assign(() => accounts, {
      byName: (name: string) => accounts.find((each) => each.name() === name),
    }),
    inbox: { mailboxes: () => [inbox] },
    reply: () => outgoing("Re: Pricing"),
    OutgoingMessage: (props: { subject: string }) => outgoing(props.subject),
    outgoingMessages: { push: () => undefined },
    Recipient: () => ({}),
    CcRecipient: () => ({}),
    draftsMailbox: {
      messages: {
        whose:
          ({ subject }: { subject: string }) =>
          () =>
            drafts.filter((each) => each.subject === subject),
      },
    },
  };
  return Mail;
}

function draft(mail: ReturnType<typeof fakeMail>, given: object): Record<string, unknown> {
  const out: unknown = runInNewContext(`${MAIL_SCRIPTS.draft}\nrun([given]);`, {
    Application: () => mail,
    given: JSON.stringify(given),
  });
  return JSON.parse(String(out)) as Record<string, unknown>;
}

const REPLY = {
  reply_to: JSON.stringify(["Work", "INBOX", 7]),
  to: [],
  cc: [],
  subject: null,
  body: "Thursday works.",
  sender: null,
};

describe("the draft script", () => {
  it("saves a reply in the account of the message it answers", () => {
    const result = draft(fakeMail({ drafts: [], keeps: true }), REPLY);

    expect(result).toEqual({ saved: true, subject: "Re: Pricing", account: "Work" });
  });

  it("isn't saved when Mail drops the draft, though an older one has its subject", () => {
    const result = draft(fakeMail({ drafts: [{ subject: "Re: Pricing" }], keeps: false }), REPLY);

    expect(result).toMatchObject({ saved: false });
  });
});
