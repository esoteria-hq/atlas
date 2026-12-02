// Sending an approved text from Messages on this Mac, as the rep: fixed AppleScripts, the words, the
// files' paths and the handle or chat only as arguments. A one-to-one goes to its person over the
// service it already uses (iMessage, SMS or RCS), a group to its chat by id, and a person with no
// conversation yet over iMessage. The words go first, then each file staged in Atlas's folder in
// Messages' attachments (stage.ts) as its own bubble, sent as an alias; a file anywhere else is
// refused before anything goes. The words and each file are confirmed by the outgoing rows Messages
// writes for them in chat.db, looked for for about 10 seconds, and a send that went part way, or
// whose rows don't show, answers unconfirmed rather than refused, since something may have gone.
// Someone new iMessage can't reach (-1728, -1700) is sent to over SMS, as Grok Bot's SendIMessage
// does; a conversation keeps the service it uses.
import { lstat, realpath } from "node:fs/promises";
import { isAbsolute, join, relative, sep } from "node:path";
import type { DatabaseSync } from "node:sqlite";
import type {
  ImessageSendParams,
  ImessageSendResult,
  ImessageService,
} from "../../contract/generated";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { type ScriptRun, scriptRefusal } from "../osascript";
import { apple, chatsOf, reading, sameHandle } from "./messages";
import { wordsOfAttributedBody } from "./typedstream";

/** The account a one-to-one goes over, by the service in argv's item `at`: SMS, RCS or iMessage.
 * RCS by its raw code, so the scripts still compile where Messages predates RCS. */
const account = (at: number) => `
    if item ${at} of argv is "SMS" then
      set theAccount to 1st account whose service type = SMS
    else if item ${at} of argv is "RCS" then
      set theAccount to 1st account whose service type = «constant ****srcs»
    else
      set theAccount to 1st account whose service type = iMessage
    end if`;

/** argv: the person's handle, the words, the service. */
const PERSON = `on run argv
  set theHandle to item 1 of argv
  set theWords to item 2 of argv
  tell application "Messages"${account(3)}
    send theWords to participant theHandle of theAccount
  end tell
  return "sent"
end run`;

/** argv: the group's chat id (its guid), the words. */
const GROUP = `on run argv
  tell application "Messages" to send (item 2 of argv) to chat id (item 1 of argv)
  return "sent"
end run`;

/** argv: the person's handle, the staged file's path, the service. */
const PERSON_FILE = `on run argv
  set theFile to (POSIX file (item 2 of argv)) as alias
  tell application "Messages"${account(3)}
    send theFile to participant (item 1 of argv) of theAccount
  end tell
  return "sent"
end run`;

/** argv: the group's chat id (its guid), the staged file's path. */
const GROUP_FILE = `on run argv
  set theFile to (POSIX file (item 2 of argv)) as alias
  tell application "Messages" to send theFile to chat id (item 1 of argv)
  return "sent"
end run`;

export const SEND_SCRIPTS = {
  person: PERSON,
  group: GROUP,
  personFile: PERSON_FILE,
  groupFile: GROUP_FILE,
} as const;

/** How long Messages has to write each file's outgoing row, and how often it is looked for. */
export const CONFIRM_MS = 10_000;
const LOOK_MS = 500;
/** A row written up to this long before the send began still counts: clocks step. */
const EARLIER_MS = 60_000;

/** The newest message row before a send: only rows after it can be the send's own. */
const NEWEST_ROW = "SELECT COALESCE(MAX(ROWID), 0) AS id FROM message";

/** The user's outgoing rows written since a send began, each with the conversation it is in. */
const SENT_WORDS = `
  SELECT m.text AS text, m.attributedBody AS body, c.guid AS guid,
    c.chat_identifier AS identifier
  FROM message m
  JOIN chat_message_join cmj ON cmj.message_id = m.ROWID
  JOIN chat c ON c.ROWID = cmj.chat_id
  WHERE m.is_from_me = 1 AND m.ROWID > ? ORDER BY m.ROWID DESC LIMIT 50`;

const SENT_FILE = `
  SELECT 1 FROM attachment a
  JOIN message_attachment_join maj ON maj.attachment_id = a.ROWID
  JOIN message m ON m.ROWID = maj.message_id
  WHERE m.is_from_me = 1 AND a.filename IN (?, ?) AND m.date >= ?
  LIMIT 1`;

export interface SendPorts {
  open(): DatabaseSync;
  run: ScriptRun;
  /** Atlas's own folder in Messages' attachments, the only place a file is sent from. */
  folder: string;
  /** The rep's home folder, which Messages writes a file's path from as `~/…`. */
  home: string;
  now(): Date;
  wait(ms: number): Promise<void>;
}

/** Who it goes to: a person over a service, or a group by its chat id. */
type Target =
  | {
      kind: "person";
      handle: string;
      service: ImessageService;
      label: string;
      /** False for someone new, whose service Atlas chose rather than their conversation. */
      pinned?: false;
    }
  | { kind: "group"; guid: string; label: string };
type PersonTarget = Extract<Target, { kind: "person" }>;

/** Touches Messages through Apple events, so macOS asks the user to let Atlas control it the first
 * time; what it answers doesn't matter, and a refusal shows again on a send. */
export async function askToControlMessages(run: ScriptRun): Promise<void> {
  await run([
    "-l",
    "JavaScript",
    "-e",
    'function run() { return Application("Messages").accounts.length; }',
  ]);
}

export function textSender(ports: SendPorts): Pick<DeviceHandlers, "imessage.send"> {
  return { "imessage.send": (params) => send(ports, params) };
}

async function send(
  ports: SendPorts,
  params: ImessageSendParams,
  service: ImessageService = "iMessage",
): Promise<ImessageSendResult> {
  const { chat_id, to, text } = params;
  const target = chat_id ? targetOf(ports, chat_id) : to ? newPerson(to, service) : null;
  if (!target) throw new DeviceRefused("bad_request", "Say who the text goes to.");
  const files = await stagedFiles(ports.folder, params.files ?? []);
  const words = text.trim() ? text : "";
  if (!words && files.length === 0) throw new DeviceRefused("bad_request", "Say what to send.");
  const began = ports.now().getTime();
  // Read before anything goes: a row Messages writes for this send comes after it.
  const newest = seenNewest(ports);
  const runs = [
    ...(words ? [wordsRun(target, words)] : []),
    ...files.map((path) => fileRun(target, path)),
  ];
  for (const [index, args] of runs.entries()) {
    const done = await ports.run(args);
    if (done.code === 0) continue;
    if (index === 0 && overSms(target, done.stderr)) return send(ports, params, "SMS");
    // Nothing has gone yet: Messages' refusal stands. Once something went, it may have gone.
    if (index === 0) throw scriptRefusal(done.stderr, "Messages", "Messages couldn't send it");
    return { sent_to: target.label, confirmed: false };
  }
  const confirmed =
    (!words ||
      (newest !== null &&
        (await shown(ports, began, (db) => wordsSent(db, { words, target, newest }))))) &&
    (files.length === 0 || (await shownSent(ports, files, began)));
  return { sent_to: target.label, confirmed };
}

// osascript reads options after the script too: `--` keeps a handle or the words from being one.
function wordsRun(target: Target, text: string): string[] {
  return target.kind === "group"
    ? ["-e", SEND_SCRIPTS.group, "--", target.guid, text]
    : ["-e", SEND_SCRIPTS.person, "--", target.handle, text, target.service];
}

function fileRun(target: Target, path: string): string[] {
  return target.kind === "group"
    ? ["-e", SEND_SCRIPTS.groupFile, "--", target.guid, path]
    : ["-e", SEND_SCRIPTS.personFile, "--", target.handle, path, target.service];
}

function person(handle: string, service: ImessageService = "iMessage"): PersonTarget {
  return { kind: "person", handle, service, label: handle };
}

/** Someone with no conversation yet: over iMessage, or over SMS once iMessage couldn't reach
 * them. */
function newPerson(handle: string, service: ImessageService): PersonTarget {
  return { ...person(handle, service), pinned: false };
}

/** Whether to try someone new again over SMS: iMessage couldn't reach them (-1728: no such
 * participant, -1700: a type it couldn't make). */
function overSms(target: Target, stderr: string): boolean {
  return (
    target.kind === "person" &&
    target.pinned === false &&
    target.service === "iMessage" &&
    /\(-17(28|00)\)/.test(stderr)
  );
}

function targetOf(ports: SendPorts, chatId: string): Target {
  const chat = reading(ports, (db) => chatsOf(db).get(chatId));
  if (!chat) throw new DeviceRefused("not_found", "That conversation isn't in Messages any more.");
  if (chat.group) return { kind: "group", guid: chat.guid, label: chat.name };
  const handle = chat.people[0];
  if (!handle) throw new DeviceRefused("not_found", "That conversation has nobody in it.");
  return person(handle, chat.service);
}

/** Each path as given, once it is a regular file inside `folder` (links followed, so none leads
 * out); refused before anything is sent otherwise. */
async function stagedFiles(folder: string, paths: string[]): Promise<string[]> {
  const root = await realpath(folder).catch(() => null);
  for (const path of paths) {
    const real = root && (await realpath(path).catch(() => null));
    const file = await lstat(path).catch(() => null);
    if (!root || !real || !isWithin(root, real) || !file?.isFile()) {
      throw new DeviceRefused(
        "bad_request",
        "Atlas sends a file in a text only once it is staged in its folder in Messages'" +
          " attachments.",
      );
    }
  }
  return paths;
}

/** The newest message row now; null when chat.db won't open, so nothing can confirm the send. */
function seenNewest(ports: SendPorts): number | null {
  try {
    return reading(ports, (db) => Number(db.prepare(NEWEST_ROW).get()?.id ?? 0));
  } catch {
    return null;
  }
}

/** Whether `found` sees what was sent in chat.db within CONFIRM_MS of `began`; a database that
 * won't open counts as not shown. */
async function shown(
  ports: SendPorts,
  began: number,
  found: (db: DatabaseSync) => boolean,
): Promise<boolean> {
  const deadline = began + CONFIRM_MS;
  for (;;) {
    if (seenIn(ports, found)) return true;
    if (ports.now().getTime() >= deadline) return false;
    await ports.wait(LOOK_MS);
  }
}

function seenIn(ports: SendPorts, found: (db: DatabaseSync) => boolean): boolean {
  try {
    return reading(ports, found);
  } catch {
    return false;
  }
}

/** Whether an outgoing row written after `newest` holds exactly `words` in the conversation the
 * text went to: the same words sent earlier, or to someone else, never confirm it. */
function wordsSent(
  db: DatabaseSync,
  { words, target, newest }: { words: string; target: Target; newest: number },
): boolean {
  const said = words.trim();
  return db
    .prepare(SENT_WORDS)
    .all(newest)
    .some((row) => {
      const into =
        target.kind === "group"
          ? row.guid === target.guid
          : typeof row.identifier === "string" && sameHandle(row.identifier, target.handle);
      const text = typeof row.text === "string" && row.text.trim() ? row.text : null;
      const body = row.body instanceof Uint8Array ? row.body : null;
      return into && (text ?? wordsOfAttributedBody(body) ?? "").trim() === said;
    });
}

/** Whether Messages wrote an outgoing row for every one of `files` within CONFIRM_MS; a database
 * that won't open counts as not shown. */
async function shownSent(ports: SendPorts, files: string[], began: number): Promise<boolean> {
  const since = apple(began - EARLIER_MS);
  const deadline = began + CONFIRM_MS;
  for (;;) {
    if (sentAll(ports, files, since)) return true;
    if (ports.now().getTime() >= deadline) return false;
    await ports.wait(LOOK_MS);
  }
}

function sentAll(ports: SendPorts, files: string[], since: bigint): boolean {
  try {
    return reading(ports, (db) => {
      const found = db.prepare(SENT_FILE);
      return files.every((path) => !!found.get(path, homeShown(ports.home, path), since));
    });
  } catch {
    return false;
  }
}

/** `path` as Messages writes it in chat.db, from the home folder: `~/Library/…`. */
function homeShown(home: string, path: string): string {
  return isWithin(home, path) ? join("~", relative(home, path)) : path;
}

/** Whether `path` is inside `folder`, never the folder itself. */
function isWithin(folder: string, path: string): boolean {
  const within = relative(folder, path);
  return !!within && within.split(sep)[0] !== ".." && !isAbsolute(within);
}
