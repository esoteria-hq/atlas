// Mail.app on this Mac: its accounts, recent messages found by subject or sender and read without
// marking them read, and drafts saved, never sent; the fixed scripts take the user's words only as
// arguments after `--`, and macOS refusing Atlas control of Mail is no permission.
import { describe, expect, it } from "vitest";
import { appleMail, mailAccess, MAIL_SCRIPTS } from "../../src/main/apple-mail/mail";
import { DeviceRefused } from "../../src/main/device/asks";
import type { ScriptRun } from "../../src/main/osascript";

const FOUND = {
  id: '["iCloud","INBOX",42]',
  subject: "Acme renewal",
  sender: "Sam <sam@acme.com>",
  received: "2026-10-09T09:00:00.000Z",
  mailbox: "INBOX",
  account: "iCloud",
  read: false,
  snippet: "Can we talk pricing?",
};

/** osascript that answers each script with `answer`, keeping what it was run with. */
function mail(answer: object | { code: number; stderr: string }) {
  const runs: string[][] = [];
  const run: ScriptRun = async (args) => {
    runs.push(args);
    return "code" in answer
      ? { code: answer.code, stdout: "", stderr: answer.stderr }
      : { code: 0, stdout: JSON.stringify(answer), stderr: "" };
  };
  return { handlers: appleMail(run), run, runs };
}

describe("Mail.app", () => {
  it("finds recent messages by their words, the words only as arguments", async () => {
    const { handlers, runs } = mail({ messages: [FOUND], more: true });

    const found = await handlers["mail.search"]({
      query: "-e acme",
      mailbox: null,
      unread_only: true,
      days: 14,
      limit: 10,
    });

    expect(found).toEqual({ messages: [FOUND], more: true });
    expect(runs).toEqual([
      ["-l", "JavaScript", "-e", MAIL_SCRIPTS.search, "--", "-e acme", "", "true", "14", "10"],
    ]);
  });

  it("reads a message whole up to the most characters, and refuses one that isn't there", async () => {
    const message = { ...FOUND, to: ["rowan@example.com"], cc: [], body: "Hi", truncated: false };
    const read = mail({ message });
    const gone = mail({ refused: "not_found" });

    expect(await read.handlers["mail.read"]({ id: FOUND.id, max_chars: 20_000 })).toEqual({
      message,
    });
    expect(read.runs[0]?.slice(-2)).toEqual([FOUND.id, "20000"]);
    await expect(gone.handlers["mail.read"]({ id: FOUND.id, max_chars: 20_000 })).rejects.toEqual(
      new DeviceRefused("not_found", "That message isn't in Mail on this Mac any more."),
    );
  });

  it("saves a draft, never sending it, and says whether it showed in Drafts", async () => {
    const { handlers, runs } = mail({
      saved: true,
      subject: "Re: Acme renewal",
      account: "iCloud",
    });
    const draft = {
      reply_to: FOUND.id,
      to: [],
      cc: ["priya@acme.com"],
      subject: null,
      body: "Yes, Thursday works.",
      sender: null,
    };

    expect(await handlers["mail.draft"](draft)).toEqual({
      saved: true,
      subject: "Re: Acme renewal",
      account: "iCloud",
    });
    expect(runs[0]?.slice(0, 5)).toEqual(["-l", "JavaScript", "-e", MAIL_SCRIPTS.draft, "--"]);
    expect(JSON.parse(runs[0]?.[5] ?? "")).toEqual(draft);
  });

  it("macOS refusing Atlas control of Mail is no permission, and its probe says so", async () => {
    const refused = mail({
      code: 1,
      stderr: "execution error: Not authorized to send Apple events to Mail. (-1743)",
    });

    await expect(refused.handlers["mail.accounts"]({})).rejects.toMatchObject({
      code: "no_permission",
    });
    expect(await mailAccess(refused.run)).toBe("needs_permission");
    expect(await mailAccess(mail({ accounts: 2 }).run)).toBe("allowed");
  });
});
