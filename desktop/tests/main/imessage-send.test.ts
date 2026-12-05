// Sending an approved text from Messages on this Mac: fixed AppleScripts with the words, the files'
// paths and the handle or chat only as arguments; a one-to-one over the service it uses (iMessage,
// SMS or RCS), a group by its chat id, a new person over iMessage; the words then each staged file,
// sent as an alias, a file outside Atlas's folder in Messages' attachments refused before anything
// goes; each file confirmed by its outgoing row in chat.db within about 10 seconds; Messages'
// refusals in the rep's words.
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, relative } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { beforeEach, describe, expect, it } from "vitest";
import { answerer, DeviceRefused } from "../../src/main/device/asks";
import { localApps } from "../../src/main/device/local-apps";
import { CONFIRM_MS, SEND_SCRIPTS, textSender } from "../../src/main/imessage/send";
import type { ScriptRun } from "../../src/main/osascript";
import { addAttachment, addRows, chatDbFixture, NOW, PRIYA } from "./chat-db-fixture";
import { SYMLINKS_REFUSED } from "./symlinks";

let path: string;
let home: string;
/** A file's path as Messages writes it in chat.db: from the home folder, as `~/Library/…`. */
const fromHome = (path: string) => join("~", relative(home, path));
let folder: string;
let staged: string;

beforeEach(() => {
  path = chatDbFixture();
  const db = new DatabaseSync(path);
  db.exec("UPDATE chat SET service_name = 'SMS' WHERE ROWID = 42");
  db.close();
  home = mkdtempSync(join(tmpdir(), "atlas-home-"));
  folder = join(home, "Library", "Messages", "Attachments", "Atlas");
  mkdirSync(join(folder, "c0ffee42"), { recursive: true });
  staged = join(folder, "c0ffee42", "One-pager.pdf");
  writeFileSync(staged, "%PDF-1.7 the one-pager");
});

type Reply = { code: number; stdout: string; stderr: string };
const SENT: Reply = { code: 0, stdout: "sent\n", stderr: "" };

/** The conversation Messages writes a sent row into: a group by its guid, a person's one-to-one by
 * their handle, made for someone new as Messages makes one. */
function chatOf(to: string): number {
  const db = new DatabaseSync(path);
  try {
    const found = db
      .prepare("SELECT ROWID AS id FROM chat WHERE guid = ? OR chat_identifier = ?")
      .get(to, to);
    if (found && typeof found.id === "number") return found.id;
    const made = db
      .prepare(
        "INSERT INTO chat (guid, chat_identifier, display_name, service_name) VALUES (?, ?, '', 'iMessage')",
      )
      .run(`any;-;${to}`, to);
    return Number(made.lastInsertRowid);
  } finally {
    db.close();
  }
}

/** The sender over the fixture's chat.db, whose osascript answers each run with what `reply`
 * says for its arguments; Messages writes the words' row, and a file's, as it takes them when
 * `writesRows`. The clock moves on with each wait. */
function sender({
  reply = () => SENT,
  writesRows = true,
}: { reply?: (args: string[]) => Reply; writesRows?: boolean } = {}) {
  const runs: string[][] = [];
  let clock = NOW.getTime();
  let row = 100;
  const run: ScriptRun = async (args) => {
    runs.push(args);
    const answer = reply(args);
    const file = args[1] === SEND_SCRIPTS.personFile || args[1] === SEND_SCRIPTS.groupFile;
    const words = args[1] === SEND_SCRIPTS.person || args[1] === SEND_SCRIPTS.group;
    if (answer.code === 0 && words && writesRows) {
      addRows(path, [
        {
          id: (row += 1),
          chat: chatOf(args[3] ?? ""),
          at: new Date(clock).toISOString(),
          fromMe: true,
          text: args[4],
        },
      ]);
    }
    if (answer.code === 0 && file && writesRows) {
      const filename = fromHome(args[4] ?? "");
      addAttachment(path, {
        id: (row += 1),
        chat: 42,
        filename,
        at: new Date(clock).toISOString(),
      });
    }
    return answer;
  };
  const send = textSender({
    open: () => new DatabaseSync(path, { readOnly: true }),
    run,
    folder,
    home,
    now: () => new Date(clock),
    wait: async (ms) => {
      clock += ms;
    },
  });
  return { send: send["imessage.send"], runs, waited: () => clock - NOW.getTime() };
}

describe("sending a text", () => {
  it("into a one-to-one goes to its person over the service it uses, words as arguments", async () => {
    const { send, runs } = sender();

    expect(await send({ chat_id: "42", to: PRIYA, text: 'Thursday "3pm" works' })).toEqual({
      sent_to: PRIYA,
      confirmed: true,
    });
    expect(runs).toEqual([["-e", SEND_SCRIPTS.person, "--", PRIYA, 'Thursday "3pm" works', "SMS"]]);
  });

  it("into an RCS one-to-one goes over RCS, not iMessage", async () => {
    const db = new DatabaseSync(path);
    db.exec("UPDATE chat SET service_name = 'RCS' WHERE ROWID = 42");
    db.close();
    const { send, runs } = sender();

    await send({ chat_id: "42", to: PRIYA, text: "Hi" });

    expect(runs).toEqual([["-e", SEND_SCRIPTS.person, "--", PRIYA, "Hi", "RCS"]]);
  });

  it("into a group goes to the group by its chat id", async () => {
    const { send, runs } = sender();

    expect(await send({ chat_id: "43", to: null, text: "Pricing attached" })).toEqual({
      sent_to: "Acme deal",
      confirmed: true,
    });
    expect(runs).toEqual([
      ["-e", SEND_SCRIPTS.group, "--", "iMessage;+;chat99", "Pricing attached"],
    ]);
  });

  it("to someone with no conversation yet goes over iMessage", async () => {
    const { send, runs } = sender();

    await send({ chat_id: null, to: "+447700900123", text: "Hi" });

    expect(runs).toEqual([["-e", SEND_SCRIPTS.person, "--", "+447700900123", "Hi", "iMessage"]]);
  });

  it("a recipient or words that look like an osascript option reach the script after `--`", async () => {
    const asAnOption = '-edo shell script "x"';
    const { send, runs } = sender();

    await send({ chat_id: null, to: asAnOption, text: "-e quit", files: [staged] });

    expect(runs).toEqual([
      ["-e", SEND_SCRIPTS.person, "--", asAnOption, "-e quit", "iMessage"],
      ["-e", SEND_SCRIPTS.personFile, "--", asAnOption, staged, "iMessage"],
    ]);
  });

  it("a conversation that isn't there any more is refused before Messages is asked", async () => {
    const { send, runs } = sender();

    await expect(send({ chat_id: "999", to: null, text: "Hi" })).rejects.toEqual(
      new DeviceRefused("not_found", "That conversation isn't in Messages any more."),
    );
    expect(runs).toEqual([]);
  });

  it("macOS refusing Atlas control of Messages is no permission; any other failure says why", async () => {
    const blocked = sender({
      reply: () => ({
        code: 1,
        stdout: "",
        stderr: "execution error: Not authorized to send Apple events to Messages. (-1743)",
      }),
    });
    const broken = sender({
      reply: () => ({
        code: 1,
        stdout: "",
        stderr: "execution error: Messages got an error: Can't get participant. (-1728)",
      }),
    });

    await expect(blocked.send({ chat_id: "42", to: null, text: "Hi" })).rejects.toEqual(
      new DeviceRefused(
        "no_permission",
        "Atlas isn't allowed to control Messages on this Mac. Allow it in System Settings," +
          " Privacy & Security, Automation, under Atlas.",
      ),
    );
    await expect(broken.send({ chat_id: "42", to: null, text: "Hi" })).rejects.toEqual(
      new DeviceRefused(
        "failed",
        "Messages couldn't send it: Messages got an error: Can't get participant. (-1728)",
      ),
    );
  });
});

describe("confirming a text and reaching someone new", () => {
  it("confirms a text of words alone by the outgoing row Messages writes for them", async () => {
    const shown = sender();
    const unshown = sender({ writesRows: false });

    expect(await shown.send({ chat_id: "42", to: null, text: "See you at 3" })).toEqual({
      sent_to: PRIYA,
      confirmed: true,
    });
    expect(await unshown.send({ chat_id: "42", to: null, text: "Running late" })).toEqual({
      sent_to: PRIYA,
      confirmed: false,
    });
    expect(unshown.waited()).toBeGreaterThanOrEqual(CONFIRM_MS);
  });

  it("is unconfirmed when only the same words went elsewhere or earlier", async () => {
    // The user texted the same words to the group a moment ago, and to Priya before the send.
    addRows(path, [
      {
        id: 90,
        chat: 43,
        at: new Date(NOW.getTime() - 30_000).toISOString(),
        fromMe: true,
        text: "Thanks!",
      },
      {
        id: 91,
        chat: 42,
        at: new Date(NOW.getTime() - 20_000).toISOString(),
        fromMe: true,
        text: "Thanks!",
      },
    ]);
    const unshown = sender({ writesRows: false });

    expect(await unshown.send({ chat_id: "42", to: null, text: "Thanks!" })).toEqual({
      sent_to: PRIYA,
      confirmed: false,
    });
  });

  it("sends to someone new over SMS when iMessage can't reach them", async () => {
    const { send, runs } = sender({
      reply: (args) =>
        args.at(-1) === "iMessage"
          ? {
              code: 1,
              stdout: "",
              stderr: "execution error: Messages got an error: Can't get participant. (-1728)",
            }
          : SENT,
    });

    expect(await send({ chat_id: null, to: "+447700900123", text: "Hi" })).toEqual({
      sent_to: "+447700900123",
      confirmed: true,
    });
    expect(runs.map((run) => run.at(-1))).toEqual(["iMessage", "SMS"]);
  });
});

describe("sending a text's files", () => {
  it("sends the words, then each staged file as an alias over the conversation's service", async () => {
    const { send, runs } = sender();

    expect(await send({ chat_id: "42", to: PRIYA, text: "Here it is", files: [staged] })).toEqual({
      sent_to: PRIYA,
      confirmed: true,
    });
    expect(runs).toEqual([
      ["-e", SEND_SCRIPTS.person, "--", PRIYA, "Here it is", "SMS"],
      ["-e", SEND_SCRIPTS.personFile, "--", PRIYA, staged, "SMS"],
    ]);
  });

  it("sends a group's file to its chat id, with no words when there are none", async () => {
    const { send, runs } = sender();

    expect(await send({ chat_id: "43", to: null, text: "", files: [staged] })).toEqual({
      sent_to: "Acme deal",
      confirmed: true,
    });
    expect(runs).toEqual([["-e", SEND_SCRIPTS.groupFile, "--", "iMessage;+;chat99", staged]]);
  });

  it("is unconfirmed when Messages writes no row for a file within about 10 seconds", async () => {
    const { send, waited } = sender({ writesRows: false });

    expect(await send({ chat_id: "42", to: PRIYA, text: "Here it is", files: [staged] })).toEqual({
      sent_to: PRIYA,
      confirmed: false,
    });
    expect(waited()).toBeGreaterThanOrEqual(CONFIRM_MS);
    expect(waited()).toBeLessThan(CONFIRM_MS + 1_000);
  });

  it("an incoming file at the same path doesn't confirm it", async () => {
    addAttachment(path, {
      id: 99,
      chat: 42,
      filename: fromHome(staged),
      at: NOW.toISOString(),
      fromMe: false,
    });
    const { send } = sender({ writesRows: false });

    expect((await send({ chat_id: "42", to: PRIYA, text: "", files: [staged] })).confirmed).toBe(
      false,
    );
  });

  it("a file failing after the words went is unconfirmed, not refused", async () => {
    const failsFiles = (args: string[]) =>
      args[1] === SEND_SCRIPTS.personFile
        ? { code: 1, stdout: "", stderr: "execution error: Can't send it. (-1700)" }
        : SENT;
    const { send } = sender({ reply: failsFiles });

    expect(await send({ chat_id: "42", to: PRIYA, text: "Hi", files: [staged] })).toEqual({
      sent_to: PRIYA,
      confirmed: false,
    });
  });

  it("a first file failing with no words is Messages' refusal: nothing went", async () => {
    const { send } = sender({
      reply: () => ({ code: 1, stdout: "", stderr: "execution error: Can't send it. (-1700)" }),
    });

    await expect(send({ chat_id: "42", to: PRIYA, text: "", files: [staged] })).rejects.toEqual(
      new DeviceRefused("failed", "Messages couldn't send it: Can't send it. (-1700)"),
    );
  });

  it.skipIf(SYMLINKS_REFUSED)(
    "a file outside Atlas's folder in Messages' attachments is refused before anything goes",
    async () => {
      const elsewhere = join(home, "Desktop.pdf");
      writeFileSync(elsewhere, "%PDF");
      const linked = join(folder, "c0ffee42", "link.pdf");
      symlinkSync(elsewhere, linked);
      const { send, runs } = sender();
      const refusal = new DeviceRefused(
        "bad_request",
        "Atlas sends a file in a text only once it is staged in its folder in Messages' attachments.",
      );

      for (const file of [elsewhere, linked, join(folder, "c0ffee42"), join(folder, "gone.pdf")]) {
        await expect(send({ chat_id: "42", to: PRIYA, text: "Hi", files: [file] })).rejects.toEqual(
          refusal,
        );
      }
      expect(runs).toEqual([]);
    },
  );

  it("nothing to send is refused", async () => {
    const { send, runs } = sender();

    await expect(send({ chat_id: "42", to: PRIYA, text: "" })).rejects.toEqual(
      new DeviceRefused("bad_request", "Say what to send."),
    );
    expect(runs).toEqual([]);
  });
});

describe.runIf(process.platform === "darwin")("on this Mac", () => {
  it.each(Object.entries(SEND_SCRIPTS))("the %s script compiles", (_name, script) => {
    const out = join(mkdtempSync(join(tmpdir(), "atlas-send-")), "send.scpt");
    expect(() => execFileSync("/usr/bin/osacompile", ["-o", out, "-e", script])).not.toThrow();
  });

  it("staging and sending a text's files is iMessage's, refused while it is switched off", async () => {
    const device = {
      deviceId: "mac-1",
      connectors: [],
      foldersOff: [],
      macRoute: false,
      glancesDefaulted: true,
    };
    const answer = answerer(
      () => [],
      localApps(() => device, home),
    );
    const params = { card: "c0ffee42", name: "One-pager.pdf", offset: 0, data: "", end: true };

    await expect(
      answer({ type: "ask", id: "1", method: "imessage.stage", params }),
    ).rejects.toEqual(
      new DeviceRefused("switched_off", "iMessage is switched off on this computer."),
    );
  });
});
