// Help › Save a debug report…: the user chooses whether the open chat goes in and where the file
// goes.
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { gunzipSync } from "node:zlib";
import { describe, expect, it, type Mock, vi } from "vitest";
import {
  ISSUE_URL,
  REPORT_SAID,
  type ReportDialogs,
  type ReportPorts,
  saveDebugReport,
  scriptedAnswers,
  scriptedDialogs,
} from "../../src/main/debug-report";
import { DESKTOP_VERSION } from "../../src/shared/client-version";

vi.mock("electron", () => ({ dialog: {} }));

const SERVER = { serverUrl: "http://127.0.0.1:8765", token: "desktop-key" };
const ZIP = new Uint8Array([0x50, 0x4b, 0x03, 0x04, 1, 2, 3]);
type Post = NonNullable<ReportPorts["post"]>;

function logsFolder(): string {
  const dir = mkdtempSync(join(tmpdir(), "atlas-logs-"));
  writeFileSync(join(dir, "desktop.log"), "newest\n");
  writeFileSync(join(dir, "desktop.1.log"), "older\n");
  writeFileSync(join(dir, "desktop.2.log"), "oldest\n");
  writeFileSync(join(dir, "notes.txt"), "not the log\n");
  return dir;
}

function dialogs(answers: Partial<ReportDialogs> = {}) {
  return {
    includeChat: vi.fn<ReportDialogs["includeChat"]>(
      answers.includeChat ?? (async () => "include"),
    ),
    saveTo: vi.fn<ReportDialogs["saveTo"]>(answers.saveTo ?? (async (suggested) => suggested)),
    saved: vi.fn<ReportDialogs["saved"]>(answers.saved ?? (async () => "done")),
    failed: vi.fn<ReportDialogs["failed"]>(answers.failed ?? (async () => undefined)),
  };
}

type Given = Partial<Omit<ReportPorts, "dialogs" | "post">> & {
  dialogs?: ReturnType<typeof dialogs>;
  post?: Mock<Post>;
};

function ports(given: Given = {}) {
  const downloads = mkdtempSync(join(tmpdir(), "atlas-downloads-"));
  const all = {
    dialogs: dialogs(),
    server: SERVER,
    logsDir: logsFolder(),
    chat: "s-acme",
    downloads,
    now: new Date(2026, 11, 3, 9, 30),
    post: vi.fn<Post>(
      async () => new Response(ZIP, { headers: { "Content-Type": "application/zip" } }),
    ),
    showInFolder: vi.fn<ReportPorts["showInFolder"]>(),
    openExternal: vi.fn<ReportPorts["openExternal"]>(),
    ...given,
  };
  return all;
}

const quietly = () => vi.spyOn(console, "info").mockImplementation(() => undefined);

describe("saving a debug report", () => {
  it("asks about the open chat, saves the engine's report where the user chose and says it is public on GitHub", async () => {
    quietly();
    const given = ports();

    const outcome = await saveDebugReport(given);

    const path = join(given.downloads, "atlas-debug-report-2026-12-03.zip");
    expect(outcome).toEqual({ kind: "saved", path, withChat: true, withWords: false });
    expect(given.dialogs.includeChat).toHaveBeenCalledTimes(1);
    expect(given.dialogs.saveTo).toHaveBeenCalledWith(path);
    const [url, init] = given.post.mock.calls[0] ?? [];
    expect(url).toBe("http://127.0.0.1:8765/client/debug-report?session=s-acme");
    expect(init?.method).toBe("POST");
    const headers = new Headers(init?.headers);
    expect(headers.get("Authorization")).toBe("Bearer desktop-key");
    expect(headers.get("X-Atlas-Client-Version")).toBe(DESKTOP_VERSION);
    const body = init?.body;
    if (!(body instanceof Uint8Array)) throw new Error("no bytes sent");
    expect(gunzipSync(body).toString("utf8")).toBe("oldest\nolder\nnewest\n");
    expect(new Uint8Array(readFileSync(path))).toEqual(ZIP);
    const [savedAt, said] = given.dialogs.saved.mock.calls[0] ?? [];
    expect(savedAt).toBe(path);
    expect(said).toContain("what Atlas did in this chat, without its words");
    expect(said).not.toContain("this chat's messages");
    expect(said).toContain(
      "GitHub issues are public, so read it first and remove anything private.",
    );
  });

  it("puts the chat's words in only when the user asks for them too", async () => {
    quietly();
    const given = ports({ dialogs: dialogs({ includeChat: async () => "words" }) });

    const outcome = await saveDebugReport(given);

    expect(outcome).toMatchObject({ kind: "saved", withChat: true });
    expect(given.post.mock.calls[0]?.[0]).toBe(
      "http://127.0.0.1:8765/client/debug-report?session=s-acme&words=1",
    );
    expect(given.dialogs.saved.mock.calls[0]?.[1]).toContain(
      "this chat's messages and what Atlas read for it",
    );
  });

  it("leaves the chat out when the user chooses logs only, and never asks with no chat open", async () => {
    quietly();
    const logsOnly = ports({ dialogs: dialogs({ includeChat: async () => "logs" }) });
    const noChat = ports({ chat: null });

    const outcomes = [await saveDebugReport(logsOnly), await saveDebugReport(noChat)];

    expect(outcomes.map((outcome) => outcome.kind === "saved" && outcome.withChat)).toEqual([
      false,
      false,
    ]);
    expect(noChat.dialogs.includeChat).not.toHaveBeenCalled();
    for (const each of [logsOnly, noChat]) {
      expect(each.post.mock.calls[0]?.[0]).toBe("http://127.0.0.1:8765/client/debug-report");
      expect(each.dialogs.saved.mock.calls[0]?.[1]).not.toContain("this chat");
    }
  });

  it("does nothing more when the user cancels the chat question or the save", async () => {
    const atChat = ports({ dialogs: dialogs({ includeChat: async () => null }) });
    const atSave = ports({ dialogs: dialogs({ saveTo: async () => null }) });

    expect(await saveDebugReport(atChat)).toEqual({ kind: "cancelled" });
    expect(await saveDebugReport(atSave)).toEqual({ kind: "cancelled" });

    expect(atChat.dialogs.saveTo).not.toHaveBeenCalled();
    for (const each of [atChat, atSave]) {
      expect(each.post).not.toHaveBeenCalled();
      expect(each.dialogs.saved).not.toHaveBeenCalled();
      expect(each.dialogs.failed).not.toHaveBeenCalled();
    }
  });

  it("shows the file in its folder or opens a GitHub issue, as the user chooses once it's saved", async () => {
    quietly();
    const show = ports({ dialogs: dialogs({ saved: async () => "show" }) });
    const issue = ports({ dialogs: dialogs({ saved: async () => "issue" }) });

    await saveDebugReport(show);
    await saveDebugReport(issue);

    expect(show.showInFolder).toHaveBeenCalledWith(
      join(show.downloads, "atlas-debug-report-2026-12-03.zip"),
    );
    expect(show.openExternal).not.toHaveBeenCalled();
    expect(issue.openExternal).toHaveBeenCalledWith(ISSUE_URL);
    expect(ISSUE_URL).toBe(
      "https://github.com/esoteria-hq/atlas/issues/new?template=bug_report.yml",
    );
  });

  it("sends an empty log when the desktop has written none yet", async () => {
    quietly();
    const given = ports({ logsDir: mkdtempSync(join(tmpdir(), "atlas-logs-")) });

    await saveDebugReport(given);

    const body = given.post.mock.calls[0]?.[1]?.body;
    expect(body instanceof Uint8Array ? body.byteLength : -1).toBe(0);
  });
});

describe("when there is no report", () => {
  const failing = async (given: Given) => {
    quietly();
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const all = ports(given);
    const outcome = await saveDebugReport(all);
    expect(all.dialogs.saved).not.toHaveBeenCalled();
    return { outcome, said: all.dialogs.failed.mock.calls.map(([said]) => said) };
  };
  const answering = (status: number) => vi.fn<Post>(async () => new Response("", { status }));

  it("says in one sentence why: signed out, out of reach, the chat gone, too big or refused", async () => {
    const cases: [Given, string][] = [
      [{ server: null }, REPORT_SAID.signedOut],
      [
        {
          post: vi.fn<Post>(async () => {
            throw new TypeError("fetch failed");
          }),
        },
        REPORT_SAID.unreachable,
      ],
      [{ post: answering(401) }, REPORT_SAID.signedOut],
      [{ post: answering(404) }, REPORT_SAID.chatGone],
      [{ post: answering(413) }, REPORT_SAID.tooBig],
      [{ post: answering(500) }, REPORT_SAID.refused],
    ];

    for (const [given, expected] of cases) {
      const { outcome, said } = await failing(given);
      expect(outcome).toEqual({ kind: "failed", said: expected });
      expect(said).toEqual([expected]);
    }
  });

  it("says so when the file can't be written where the user chose", async () => {
    const { outcome } = await failing({
      dialogs: dialogs({ saveTo: async () => "/no/such/folder/report.zip" }),
    });

    expect(outcome).toEqual({ kind: "failed", said: REPORT_SAID.notSaved });
  });

  it("asks nothing before saying it while signed out", async () => {
    quietly();
    const given = ports({ server: null });

    await saveDebugReport(given);

    expect(given.dialogs.includeChat).not.toHaveBeenCalled();
    expect(given.dialogs.saveTo).not.toHaveBeenCalled();
  });
});

describe("a verify run's answers", () => {
  it("are read from what the driver sent, anything else refused", () => {
    expect(scriptedAnswers({ chat: "include", saveTo: "/tmp/r.zip", then: "done" })).toEqual({
      chat: "include",
      saveTo: "/tmp/r.zip",
      then: "done",
    });
    expect(scriptedAnswers({ chat: "words" })).toMatchObject({ chat: "words" });
    expect(scriptedAnswers({ chat: "cancel", saveTo: null })).toEqual({
      chat: "cancel",
      saveTo: null,
      then: "done",
    });
    expect(scriptedAnswers({ chat: "yes" })).toBeNull();
    expect(scriptedAnswers({ saveTo: "relative.zip" })).toBeNull();
    expect(scriptedAnswers("include")).toBeNull();
  });

  it("answer each question as given and log what the user would have read", async () => {
    const said = quietly();
    const scripted = scriptedDialogs({ chat: "logs", saveTo: "/tmp/r.zip", then: "issue" });

    expect(await scripted.includeChat()).toBe("logs");
    expect(await scripted.saveTo("/Downloads/x.zip")).toBe("/tmp/r.zip");
    expect(await scripted.saved("/tmp/r.zip", "Saved.")).toBe("issue");
    await scripted.failed(REPORT_SAID.refused);

    const logged = said.mock.calls.map((call) => String(call[0]));
    expect(logged.some((line) => line.includes("Saved."))).toBe(true);
    expect(logged.some((line) => line.includes(REPORT_SAID.refused))).toBe(true);
  });
});
