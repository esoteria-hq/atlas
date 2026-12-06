// The files on an email or Slack card: each a chip that opens beside the chat (a HEIC or TIFF as
// the picture the engine draws of it), with ✕ while the card waits that takes it off this send. Send then sends the positions of the files still shown
// as the card's edit (none when the rep took none off), a spoken yes waits for a press meanwhile,
// and a decided card shows the files it went with and no ✕.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ApprovalCard, EmailDraft, SlackMessage } from "../../src/contract/generated";
import { hear, UNDO_MS, undoHeard } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import type { FakeRun } from "./fake-run";
import { openMainWindow } from "./open-main-window";
import { engineDoes, messageBox, openSettled } from "./open-session";

const EMAIL: EmailDraft = {
  to: ["sam@acme.com"],
  cc: [],
  bcc: [],
  subject: "Price list",
  body: "Here it is, Sam.",
  thread_id: null,
  attached: [
    { name: "prices.csv", size: 2048, source: "message_file" },
    { name: "Contract.pdf", size: 248 * 1024, source: "file" },
  ],
};

const SLACK: SlackMessage = {
  workspace: "Esoteria",
  workspace_address: "esoteria.slack.com",
  destination: {
    channel_id: "C0DEALS",
    label: "#deals",
    kind: "channel",
    shared: false,
    members: 4,
  },
  thread: null,
  text: "The numbers.",
  markup: "The numbers.",
  warnings: [],
  attached: EMAIL.attached,
};

const CARD: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "Email to sam@acme.com: Price list",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: EMAIL,
  calendar: null,
  request: null,
  slack: null,
  crm: null,
  note: null,
  text_message: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  browser: null,
  finance: null,
  purchase: null,
  proposed_at: 1_791_558_000,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};

const POST: ApprovalCard = {
  ...CARD,
  kind: "slack.send",
  summary: "Slack message to #deals in Esoteria",
  email: null,
  slack: SLACK,
};

const card = (proposing: ApprovalCard) => screen.getByRole("region", { name: proposing.summary });
const pane = () => screen.getByRole("complementary", { name: "Preview" });

async function proposed(engine: FakeEngine, proposing: ApprovalCard = CARD) {
  const opened = await openMainWindow({ engine });
  await opened.user.type(messageBox(), "Send Sam the prices{Enter}");
  const run: FakeRun = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "DraftExternalMessage", {});
    run.toolComplete(
      "call-1",
      "DraftExternalMessage",
      true,
      "Proposed: waiting for the rep's approval.",
    );
    run.proposeCard("call-1", { ...proposing, id: "card-1", session_id: run.sessionId });
    run.complete("It's waiting for your Send.");
  });
  return opened;
}

const names = (list: HTMLElement) =>
  within(list)
    .getAllByRole("listitem")
    .map((item) => within(item).getByTitle(/./).getAttribute("title"));

describe("an email card's files", () => {
  it("✕ takes one off, and Send sends the positions of those still shown", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    const attached = within(card(CARD)).getByRole("list", { name: "Attached" });

    await user.click(
      within(attached).getByRole("button", { name: "Take prices.csv off this send" }),
    );

    expect(names(attached)).toEqual(["Contract.pdf"]);
    await user.click(within(card(CARD)).getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: "card-1", decision: "approve", by: "pressed", edits: { files: [1] } },
      ]),
    );
    await waitFor(() =>
      expect(within(card(CARD)).queryByRole("button", { name: /off this send$/ })).toBeNull(),
    );
  });

  it("an untouched card sends no edit of its files", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card(CARD)).getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: "card-1", decision: "approve", by: "pressed" },
      ]),
    );
  });

  it("the files taken off stay off as its words are edited, and Send sends them with the words", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(
      within(card(CARD)).getByRole("button", { name: "Take Contract.pdf off this send" }),
    );

    expect(names(within(card(CARD)).getByRole("list", { name: "Attached" }))).toEqual([
      "prices.csv",
    ]);
    await user.click(within(card(CARD)).getByRole("textbox", { name: "Body" }));
    await user.type(within(card(CARD)).getByRole("textbox", { name: "Body" }), " Thanks.");
    await user.click(within(card(CARD)).getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        {
          approval_id: "card-1",
          decision: "approve",
          by: "pressed",
          edits: { body: "Here it is, Sam. Thanks.", files: [0] },
        },
      ]),
    );
  });

  it("a spoken yes after a file is taken off waits for a press", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(
      within(card(CARD)).getByRole("button", { name: "Take prices.csv off this send" }),
    );

    act(() =>
      hear({ target: "card-1", verb: "approve", words: "send it", at: Date.now() - UNDO_MS }),
    );

    expect(within(card(CARD)).getByRole("status")).toHaveTextContent("Finish your edits first");
    expect(engine.decisions).toHaveLength(0);
    act(() => undoHeard("card-1"));
  });

  it("a TIFF opens large as the picture the engine draws, and Download saves the file itself", async () => {
    const URLs = { create: vi.fn<(blob: Blob) => string>(() => "blob:scan"), revoke: vi.fn() };
    class PreviewURL extends URL {
      static createObjectURL = URLs.create;
      static revokeObjectURL = URLs.revoke;
    }
    vi.stubGlobal("URL", PreviewURL);
    try {
      const engine = new FakeEngine();
      engine.cardFiles.set("card-1:0", "the scan's own bytes");
      engine.cardPictures.set("card-1:0", {
        media_type: "image/jpeg",
        data: btoa("the scan as a JPEG"),
      });
      const scanned: ApprovalCard = {
        ...CARD,
        email: {
          ...EMAIL,
          attached: [{ name: "scan.tif", size: 2048, source: "message_file" }],
        },
      };
      const { user, computer } = await proposed(engine, scanned);

      const attached = within(card(scanned)).getByRole("list", { name: "Attached" });
      await user.click(within(attached).getByRole("button", { name: "Open scan.tif" }));
      // Large in the middle of the window, never beside the chat.
      const viewer = await screen.findByRole("dialog", { name: "scan.tif" });
      const scan = await within(viewer).findByRole("img", { name: "scan.tif" });
      expect(screen.queryByRole("complementary", { name: "Preview" })).toBeNull();

      await waitFor(() => expect(scan).toHaveAttribute("src", "blob:scan"));
      expect(URLs.create.mock.calls.at(-1)?.[0].type).toBe("image/jpeg");
      expect(engine.calls).toContain("approval.card_file_picture");
      await user.click(within(viewer).getByRole("button", { name: "Download" }));
      await waitFor(() =>
        expect(computer.downloads).toEqual([
          { name: "scan.tif", bytes: [...new TextEncoder().encode("the scan's own bytes")] },
        ]),
      );
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("a BMP opens large as its own picture, which the app draws", async () => {
    const URLs = { create: vi.fn<(blob: Blob) => string>(() => "blob:logo"), revoke: vi.fn() };
    class PreviewURL extends URL {
      static createObjectURL = URLs.create;
      static revokeObjectURL = URLs.revoke;
    }
    vi.stubGlobal("URL", PreviewURL);
    try {
      const engine = new FakeEngine();
      engine.cardFiles.set("card-1:0", "the logo's own bytes");
      const logo: ApprovalCard = {
        ...CARD,
        email: {
          ...EMAIL,
          attached: [{ name: "logo.bmp", size: 2048, source: "message_file" }],
        },
      };
      const { user } = await proposed(engine, logo);

      const attached = within(card(logo)).getByRole("list", { name: "Attached" });
      await user.click(within(attached).getByRole("button", { name: "Open logo.bmp" }));
      const viewer = await screen.findByRole("dialog", { name: "logo.bmp" });
      const shown = await within(viewer).findByRole("img", { name: "logo.bmp" });

      await waitFor(() => expect(shown).toHaveAttribute("src", "blob:logo"));
      expect(URLs.create.mock.calls.at(-1)?.[0].type).toBe("image/bmp");
      expect(engine.calls).not.toContain("approval.card_file_picture");
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("a decided card shows the files it went with and no ✕", async () => {
    await proposed(new FakeEngine(), { ...CARD, status: "sent" });
    await openSettled(card(CARD));

    const attached = within(card(CARD)).getByRole("list", { name: "Attached" });
    expect(names(attached)).toEqual(["prices.csv", "Contract.pdf"]);
    expect(within(attached).queryByRole("button", { name: /off this send$/ })).toBeNull();
  });

  it("a Drive file Atlas couldn't read says it goes as the version Atlas made", async () => {
    const attached: EmailDraft["attached"] = [
      { name: "Q4 pipeline.xlsx", size: 2048, source: "published", drive_state: "stale" },
      { name: "Acme pitch.pptx", size: 4096, source: "published", drive_state: "removed" },
      { name: "Acme proposal.docx", size: 4096, source: "published", drive_state: "current" },
    ];
    await proposed(new FakeEngine(), { ...CARD, email: { ...EMAIL, attached } });

    const shown = within(card(CARD));
    expect(
      shown.getByText(
        "Q4 pipeline.xlsx goes as the version Atlas made: your drive couldn't be read just now.",
      ),
    ).toBeVisible();
    expect(
      shown.getByText(
        "Acme pitch.pptx goes as the version Atlas made: it was removed from your drive.",
      ),
    ).toBeVisible();
    expect(shown.queryByText(/Acme proposal\.docx goes as/)).toBeNull();
  });
});

describe("a Slack card's files", () => {
  it("open in the side pane beside the chat", async () => {
    const engine = new FakeEngine();
    engine.cardFiles.set("card-1:1", "%PDF-1.7 the signed contract");
    const { user } = await proposed(engine, POST);

    const files = within(card(POST)).getByRole("list", { name: "Files" });
    expect(files).toHaveTextContent("Contract.pdf248 KB");
    await user.click(within(files).getByRole("button", { name: "Open Contract.pdf" }));

    expect(await within(pane()).findByText("Contract.pdf")).toBeInTheDocument();
    expect(within(files).getByRole("button", { name: "Hide Contract.pdf" })).toBeVisible();
  });

  it("with every one taken off, the card shows none and Send sends the words alone", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, POST);
    const files = within(card(POST)).getByRole("list", { name: "Files" });

    await user.click(within(files).getByRole("button", { name: "Take prices.csv off this send" }));
    await user.click(
      within(files).getByRole("button", { name: "Take Contract.pdf off this send" }),
    );

    expect(within(card(POST)).queryByRole("list", { name: "Files" })).toBeNull();
    expect(card(POST)).not.toHaveTextContent("Files");
    await user.click(within(card(POST)).getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: "card-1", decision: "approve", by: "pressed", edits: { files: [] } },
      ]),
    );
  });
});
