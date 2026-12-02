// Mail.app on this Mac (`apple_mail`), read at the moment the engine asks, as Grok Bot's MacReadMail
// and MacDraftMail reach it: the fixed scripts run through osascript, their answers checked for the
// device line, and Mail's errors turned into refusals in the user's words. Every account set up in
// Mail.app is reached (iCloud, IMAP, Exchange). Nothing is marked read and nothing is sent.
import type {
  MailAccount,
  MailDraftResult,
  MailMessage,
  MailSummary,
} from "../../contract/generated";
import { isRecord, readJson } from "../../shared/narrow";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { type ScriptRun, scriptRefusal } from "../osascript";
import { MAIL_SCRIPTS } from "./scripts";

export { MAIL_SCRIPTS };

type MailHandlers = Pick<
  DeviceHandlers,
  "mail.accounts" | "mail.search" | "mail.read" | "mail.draft"
>;

export function appleMail(run: ScriptRun): MailHandlers {
  const script = async (name: keyof typeof MAIL_SCRIPTS, ...args: string[]) => {
    // osascript reads options after the script too: `--` keeps a model-chosen value from being one.
    const done = await run(["-l", "JavaScript", "-e", MAIL_SCRIPTS[name], "--", ...args]);
    if (done.code !== 0) throw scriptRefusal(done.stderr, "Mail", "Mail couldn't do it");
    const answer = readJson(done.stdout);
    if (!isRecord(answer)) throw unreadable();
    if (answer.refused === "not_found")
      throw new DeviceRefused("not_found", "That message isn't in Mail on this Mac any more.");
    return answer;
  };
  return {
    "mail.accounts": async () => {
      const { accounts } = await script("accounts");
      if (!Array.isArray(accounts) || !accounts.every(isAccount)) throw unreadable();
      return { accounts };
    },
    "mail.search": async ({ query, mailbox, unread_only, days, limit }) => {
      const answer = await script(
        "search",
        query ?? "",
        mailbox ?? "",
        String(unread_only),
        String(days),
        String(limit),
      );
      const { messages, more } = answer;
      if (!Array.isArray(messages) || !messages.every(isSummary) || typeof more !== "boolean")
        throw unreadable();
      return { messages, more };
    },
    "mail.read": async ({ id, max_chars }) => {
      const { message } = await script("read", id, String(max_chars));
      if (!isMessage(message)) throw unreadable();
      return { message };
    },
    "mail.draft": async (draft) => {
      const answer = await script("draft", JSON.stringify(draft));
      if (!isDraft(answer)) throw unreadable();
      return answer;
    },
  };
}

/** Whether macOS lets Atlas control Mail; the probe shows macOS's prompt the first time. */
export async function mailAccess(run: ScriptRun): Promise<"allowed" | "needs_permission"> {
  const done = await run(["-l", "JavaScript", "-e", MAIL_SCRIPTS.probe]);
  if (done.code === 0) return "allowed";
  return scriptRefusal(done.stderr, "Mail", "").code === "no_permission"
    ? "needs_permission"
    : "allowed";
}

function unreadable(): DeviceRefused {
  return new DeviceRefused("failed", "Mail couldn't do it: its answer couldn't be read");
}

const strings = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every((each) => typeof each === "string");

function isAccount(value: unknown): value is MailAccount {
  return (
    isRecord(value) &&
    typeof value.name === "string" &&
    strings(value.addresses) &&
    typeof value.enabled === "boolean"
  );
}

function isSummary(value: unknown): value is MailSummary {
  return (
    isRecord(value) &&
    ["id", "subject", "sender", "received", "mailbox", "account", "snippet"].every(
      (field) => typeof value[field] === "string",
    ) &&
    typeof value.read === "boolean"
  );
}

function isMessage(value: unknown): value is MailMessage {
  return (
    isSummary(value) &&
    isRecord(value) &&
    strings(value.to) &&
    strings(value.cc) &&
    typeof value.body === "string" &&
    typeof value.truncated === "boolean"
  );
}

function isDraft(value: unknown): value is MailDraftResult {
  return (
    isRecord(value) &&
    typeof value.saved === "boolean" &&
    typeof value.subject === "string" &&
    typeof value.account === "string"
  );
}
