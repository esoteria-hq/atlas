// The chat pieces the engine backs one by one: files on a message, a session's marks, the task's
// progress.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FakeChatExtras } from "./fake-chat-extras";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { engineDoes, openFromRail, sessionLog } from "./open-session";

async function openAcme(
  fake = new FakeChatExtras(),
  more: Parameters<typeof openMainWindow>[0] = {},
) {
  const engine = more.engine ?? new FakeEngine();
  engine.seed(
    "acme",
    [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ],
    "Acme",
  );
  const page = await openMainWindow({
    ...more,
    engine,
    sources: { ...fake.sources, ...more.sources },
  });
  await openFromRail("Acme");
  await within(sessionLog()).findByText("Acme renews in March.");
  return { ...page, engine, fake };
}

const file = (name: string, kb = 12, type = "application/pdf") =>
  new File(["x".repeat(kb * 1024)], name, { type });
const rail = () => screen.getByRole("navigation", { name: "Atlas" });

describe("chat pieces that wait for the engine", () => {
  it("a session with no task shows no task panel, and its menu renames or deletes", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "How is Acme doing?"],
        ["atlas", "Acme renews in March."],
      ],
      "Acme",
    );
    const { user } = await openMainWindow({ engine });
    await openFromRail("Acme");
    await within(sessionLog()).findByText("Acme renews in March.");
    expect(within(rail()).getByRole("button", { name: "Acme" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Attach a file" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Task progress" })).toBeNull();
    await user.dblClick(within(rail()).getByRole("button", { name: "Acme" }));
    expect(screen.getAllByRole("menuitem").map((item) => item.textContent)).toEqual([
      "Pin",
      "Rename",
      "Delete",
    ]);
  });

  it.each([
    [1, 4],
    [4, 1],
    [1, 1],
  ])("describes repeated chat filenames at %i KB and %i KB", async (first, second) => {
    const { user } = await openAcme();
    const picker = screen.getByLabelText("Files to attach");
    await user.upload(picker, file("proof.txt", first, "text/plain"));
    await user.upload(picker, file("proof.txt", second, "text/plain"));
    await user.upload(picker, file("notes.txt", 2, "text/plain"));

    const remove = screen.getAllByRole("button", { name: "Take proof.txt off the message" });
    expect(remove).toHaveLength(2);
    expect(remove[0]).toHaveAccessibleDescription(`${first} KB`);
    expect(remove[1]).toHaveAccessibleDescription(`${second} KB`);
    expect(
      screen.getByRole("button", { name: "Take notes.txt off the message" }),
    ).not.toHaveAccessibleDescription();
  });

  it("files go on a message by +, paste or a drop, each with a way off, and go with it", async () => {
    const { user, engine } = await openAcme();
    await user.upload(screen.getByLabelText("Files to attach"), file("report.pdf"));
    expect(screen.getByText("report.pdf")).toBeInTheDocument();
    expect(screen.getByText("12 KB")).toBeInTheDocument();

    fireEvent.paste(screen.getByRole("textbox", { name: "Message Atlas" }), {
      clipboardData: {
        items: [{ kind: "file", getAsFile: () => file("shot.png", 40, "image/png") }],
      },
    });
    expect(await screen.findByText("shot.png")).toBeInTheDocument();
    fireEvent.drop(document.body, {
      dataTransfer: { files: [file("notes.csv", 2, "text/csv")], types: ["Files"] },
    });
    expect(await screen.findByText("notes.csv")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Take shot.png off the message" }));
    expect(screen.queryByText("shot.png")).toBeNull();

    await user.type(
      screen.getByRole("textbox", { name: "Message Atlas" }),
      "Summarise these{Enter}",
    );
    const run = await engine.nextRun();
    expect(run.prompt).toBe("Summarise these");
    const submitted = engine.requests.find((request) => request.method === "prompt.submit");
    expect(submitted?.params).toMatchObject({ session_id: "acme", file_ids: ["mf-1", "mf-2"] });
    expect(
      [...engine.messageFiles.sent.values()].map((f) => [f.name, f.session_id, f.kept]),
    ).toEqual([
      ["report.pdf", "acme", true],
      ["notes.csv", "acme", true],
    ]);
    const sent = within(sessionLog()).getByRole("list", { name: "Files you sent" });
    expect(
      within(sent)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["report.pdf12 KB", "notes.csv2 KB"]);
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Take report.pdf off the message" })).toBeNull(),
    );
  });

  it("a new chat's first message with files never goes into a chat opened while they upload", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "globex",
      [
        ["rep", "Anything from Globex?"],
        ["atlas", "Globex is quiet."],
      ],
      "Globex",
    );
    const { user } = await openAcme(undefined, { engine });
    await user.click(screen.getByRole("button", { name: "Start a new chat" }));
    let release: () => void = () => undefined;
    const finish = engine.handlers["message_file.finish"];
    engine.handlers["message_file.finish"] = (params, exchange) => {
      release = () => finish(params, exchange);
    };

    await user.upload(screen.getByLabelText("Files to attach"), file("Big deck.pdf"));
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Summarise it{Enter}");
    await waitFor(() =>
      expect(engine.requests.some((r) => r.method === "message_file.finish")).toBe(true),
    );
    await openFromRail("Globex");
    await within(sessionLog()).findByText("Globex is quiet.");
    await engineDoes(release);

    expect(engine.requests.filter((r) => r.method === "prompt.submit")).toEqual([]);
  });

  it("files whose words stayed behind when the user switched chats leave the box, and never touch the other chat's", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "globex",
      [
        ["rep", "Anything from Globex?"],
        ["atlas", "Globex is quiet."],
      ],
      "Globex",
    );
    const { user } = await openAcme(undefined, { engine });
    const release = engine.messageFiles.holdFinish();
    await user.upload(screen.getByLabelText("Files to attach"), file("Big deck.pdf"));
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Summarise it{Enter}");
    await waitFor(() =>
      expect(engine.requests.some((r) => r.method === "message_file.finish")).toBe(true),
    );
    await openFromRail("Globex");
    await within(sessionLog()).findByText("Globex is quiet.");
    await user.upload(screen.getByLabelText("Files to attach"), file("Globex terms.pdf"));

    await engineDoes(release);

    await openFromRail("Acme");
    await within(sessionLog()).findByText("Acme renews in March.");
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveValue("Summarise it");
    expect(screen.queryByText("Big deck.pdf")).toBeNull();
    await openFromRail("Globex");
    await within(sessionLog()).findByText("Globex is quiet.");
    expect(screen.getByText("Globex terms.pdf")).toBeInTheDocument();
    expect(engine.requests.filter((r) => r.method === "prompt.submit")).toEqual([]);
  });

  it("a new chat's first message with files goes with them into the chat opened for them", async () => {
    const { user, engine } = await openAcme();
    await user.click(screen.getByRole("button", { name: "Start a new chat" }));

    await user.upload(screen.getByLabelText("Files to attach"), file("Big deck.pdf"));
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Summarise it{Enter}");

    const run = await engine.nextRun();
    expect(run.prompt).toBe("Summarise it");
    const submitted = engine.requests.find((r) => r.method === "prompt.submit");
    expect(submitted?.params).toMatchObject({
      session_id: engine.messageFiles.sent.get("mf-1")?.session_id,
      file_ids: ["mf-1"],
    });
  });

  it("a picture shows as itself on the box and in the chat, and opens large", async () => {
    const URLs = { create: vi.fn(() => "blob:picture"), revoke: vi.fn() };
    class PreviewURL extends URL {
      static override createObjectURL = URLs.create;
      static override revokeObjectURL = URLs.revoke;
    }
    vi.stubGlobal("URL", PreviewURL);
    try {
      const { user, engine } = await openAcme();
      await user.upload(screen.getByLabelText("Files to attach"), file("deck.png", 3, "image/png"));
      await user.click(await screen.findByRole("button", { name: "Open deck.png" }));
      expect(await screen.findByRole("dialog", { name: "deck.png" })).toBeInTheDocument();
      await user.keyboard("{Escape}");

      await user.type(
        screen.getByRole("textbox", { name: "Message Atlas" }),
        "What's this?{Enter}",
      );
      await engine.nextRun();
      const sent = await within(sessionLog()).findByRole("list", { name: "Pictures you sent" });
      expect(within(sessionLog()).queryByRole("list", { name: "Files you sent" })).toBeNull();
      await user.click(within(sent).getByRole("button", { name: "Open deck.png" }));
      const viewer = await screen.findByRole("dialog", { name: "deck.png" });
      expect(await within(viewer).findByRole("img", { name: "deck.png" })).toHaveAttribute(
        "src",
        "blob:picture",
      );
      expect(engine.requests.some((request) => request.method === "message_file.read")).toBe(true);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("a file the rep sent sits above their words, and a document opens beside the chat", async () => {
    const { user, engine } = await openAcme();
    await user.upload(
      screen.getByLabelText("Files to attach"),
      new File(["Acme renews in March."], "brief.txt", { type: "text/plain" }),
    );
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Read this{Enter}");
    await engine.nextRun();

    const sent = await within(sessionLog()).findByRole("list", { name: "Files you sent" });
    const words = within(sessionLog()).getByText("Read this");
    expect(sent.compareDocumentPosition(words) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await user.click(within(sent).getByRole("button", { name: "Open brief.txt" }));
    const pane = await screen.findByRole("complementary", { name: "Preview" });
    expect(await within(pane).findByText("Acme renews in March.")).toBeInTheDocument();
    expect(within(pane).getByRole("button", { name: "Download" })).toBeInTheDocument();
    expect(within(pane).queryByRole("button", { name: "Save to Drive" })).toBeNull();
  });

  it("a file too large, or one too many, is refused before anything goes", async () => {
    const { user } = await openAcme();
    const big = file("deck.pdf", 1);
    Object.defineProperty(big, "size", { value: 251 * 1024 * 1024 });
    await user.upload(screen.getByLabelText("Files to attach"), big);
    expect(
      screen.getByText('"deck.pdf" is 251.0 MB. The per-file limit is 250.0 MB'),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Take deck.pdf off the message" })).toBeNull();
    const photo = file("photo.png", 1, "image/png");
    Object.defineProperty(photo, "size", { value: 26 * 1024 * 1024 });
    await user.upload(screen.getByLabelText("Files to attach"), photo);
    expect(
      screen.getByText('"photo.png" is 26.0 MB. The per-file limit is 25.0 MB'),
    ).toBeInTheDocument();

    await user.upload(
      screen.getByLabelText("Files to attach"),
      Array.from({ length: 21 }, (_, i) => file(`page-${i}.pdf`, 1)),
    );
    expect(screen.getByText("too many files. Up to 20 per message")).toBeInTheDocument();
  });

  it("a recording goes on a message up to 200 MB, and a video up to 500 MB", async () => {
    const { user, engine } = await openAcme();
    const call = file("Acme call.mp3", 1, "audio/mpeg");
    Object.defineProperty(call, "size", { value: 150 * 1024 * 1024 });
    await user.upload(screen.getByLabelText("Files to attach"), call);
    expect(screen.getByText("Acme call.mp3")).toBeInTheDocument();
    expect(screen.getByText("150.0 MB")).toBeInTheDocument();

    const long = file("all-hands.wav", 1, "audio/wav");
    Object.defineProperty(long, "size", { value: 201 * 1024 * 1024 });
    await user.upload(screen.getByLabelText("Files to attach"), long);
    expect(
      screen.getByText('"all-hands.wav" is 201.0 MB. The per-file limit is 200.0 MB'),
    ).toBeInTheDocument();
    const film = file("all-hands.mp4", 1, "video/mp4");
    Object.defineProperty(film, "size", { value: 501 * 1024 * 1024 });
    await user.upload(screen.getByLabelText("Files to attach"), film);
    expect(
      screen.getByText('"all-hands.mp4" is 501.0 MB. The per-file limit is 500.0 MB'),
    ).toBeInTheDocument();

    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Objections?{Enter}");
    await engine.nextRun();
    expect([...engine.messageFiles.sent.values()].map((f) => [f.name, f.media_type])).toEqual([
      ["Acme call.mp3", "audio/mpeg"],
    ]);
  });

  it("a file goes in chunks of 1 MiB, the most the engine takes at once", async () => {
    const { user, engine } = await openAcme();
    await user.upload(screen.getByLabelText("Files to attach"), file("call.m4a", 1536, ""));
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Read this{Enter}");
    await engine.nextRun();

    const [sent] = [...engine.messageFiles.sent.values()];
    expect(sent?.data.map((chunk) => atob(chunk).length)).toEqual([1024 * 1024, 512 * 1024]);
  });

  it("a send the network cuts off carries on from what arrived once Atlas is back", async () => {
    const { user, engine } = await openAcme();
    await user.upload(screen.getByLabelText("Files to attach"), file("call.m4a", 3072, ""));
    engine.messageFiles.losing = { write: 2, then: () => engine.drop() };
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Read this{Enter}");
    await engine.nextRun();

    const [sent] = [...engine.messageFiles.sent.values()];
    expect(sent?.kept).toBe(true);
    expect(sent?.data.map((chunk) => atob(chunk).length)).toEqual([
      1024 * 1024,
      1024 * 1024,
      1024 * 1024,
    ]);
  });

  it("a recording the rep sent plays beside the chat, from its own bytes", async () => {
    const create = vi.fn<(blob: Blob) => string>(() => "blob:call");
    class PreviewURL extends URL {
      static override createObjectURL = create;
      static override revokeObjectURL = vi.fn();
    }
    vi.stubGlobal("URL", PreviewURL);
    try {
      const { user, engine } = await openAcme();
      await user.upload(
        screen.getByLabelText("Files to attach"),
        new File(["audio bytes"], "Acme call.m4a", { type: "audio/x-m4a" }),
      );
      await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Objections?{Enter}");
      await engine.nextRun();

      const sent = await within(sessionLog()).findByRole("list", { name: "Files you sent" });
      await user.click(within(sent).getByRole("button", { name: "Open Acme call.m4a" }));
      const pane = await screen.findByRole("complementary", { name: "Preview" });
      const player = await within(pane).findByLabelText("Play Acme call.m4a");
      expect(player.tagName).toBe("AUDIO");
      expect(player).toHaveAttribute("controls");
      await waitFor(() => expect(player).toHaveAttribute("src", "blob:call"));
      expect(create.mock.calls[0]?.[0].type).toBe("audio/mp4");
      expect(engine.calls).toContain("message_file.read");
      expect(within(pane).getByRole("button", { name: "Download" })).toBeInTheDocument();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("data, code, notebooks and email files go on a message, known by their ending", async () => {
    const { user, engine } = await openAcme();
    await user.upload(screen.getByLabelText("Files to attach"), [
      file("deploy.yaml", 1, ""),
      // A computer's guess names TypeScript an MPEG transport stream.
      file("pricing.ts", 1, "video/mp2t"),
      file("pipeline.ipynb", 1, ""),
      file("renewal.eml", 1, "message/rfc822"),
      file("reply.msg", 1, "application/vnd.ms-outlook"),
      file("pricing.html", 1, "text/html"),
    ]);
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Read these{Enter}");
    await engine.nextRun();
    expect([...engine.messageFiles.sent.values()].map((f) => f.name)).toEqual([
      "deploy.yaml",
      "pricing.ts",
      "pipeline.ipynb",
      "renewal.eml",
      "reply.msg",
      "pricing.html",
    ]);
  });

  it("an iPhone photo, a scan and a BMP go on a message; the BMP shows as itself, the rest open as the engine draws them", async () => {
    const URLs = { create: vi.fn<(blob: Blob) => string>(() => "blob:picture"), revoke: vi.fn() };
    class PreviewURL extends URL {
      static override createObjectURL = URLs.create;
      static override revokeObjectURL = URLs.revoke;
    }
    vi.stubGlobal("URL", PreviewURL);
    try {
      const { user, engine, computer } = await openAcme();
      engine.messageFiles.pictures.set("IMG_0042.HEIC", {
        media_type: "image/jpeg",
        data: btoa("the photo as a JPEG"),
      });
      engine.messageFiles.pictures.set("scan.tif", {
        media_type: "image/jpeg",
        data: btoa("the scan as a JPEG"),
      });
      await user.upload(screen.getByLabelText("Files to attach"), [
        new File(["the photo's own bytes"], "IMG_0042.HEIC", { type: "image/heic" }),
        // No type at all, as a computer may give a HEIF.
        file("IMG_0043.heif", 1, ""),
        file("scan.tif", 1, "image/tiff"),
        file("logo.bmp", 1, "image/bmp"),
      ]);
      expect(screen.getByRole("button", { name: "Open logo.bmp" })).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Open IMG_0042.HEIC" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Open scan.tif" })).toBeNull();

      await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Read these{Enter}");
      await engine.nextRun();
      expect([...engine.messageFiles.sent.values()].map((f) => f.name)).toEqual([
        "IMG_0042.HEIC",
        "IMG_0043.heif",
        "scan.tif",
        "logo.bmp",
      ]);
      const pictures = await within(sessionLog()).findByRole("list", {
        name: "Pictures you sent",
      });
      expect(
        within(pictures)
          .getAllByRole("button")
          .map((b) => b.ariaLabel),
      ).toEqual(["Open logo.bmp"]);
      const files = within(sessionLog()).getByRole("list", { name: "Files you sent" });
      for (const name of ["IMG_0042.HEIC", "IMG_0043.heif", "scan.tif"])
        expect(within(files).getByRole("button", { name: `Open ${name}` })).toBeInTheDocument();

      await user.click(within(files).getByRole("button", { name: "Open IMG_0042.HEIC" }));
      const viewer = await screen.findByRole("dialog", { name: "IMG_0042.HEIC" });
      const photo = await within(viewer).findByRole("img", { name: "IMG_0042.HEIC" });
      await waitFor(() => expect(photo).toHaveAttribute("src", "blob:picture"));
      const drawn = URLs.create.mock.calls.at(-1)?.[0];
      expect(drawn?.type).toBe("image/jpeg");
      expect(await drawn?.text()).toBe("the photo as a JPEG");
      await user.click(within(viewer).getByRole("button", { name: "Download" }));
      await waitFor(() =>
        expect(computer.downloads).toEqual([
          { name: "IMG_0042.HEIC", bytes: [...new TextEncoder().encode("the photo's own bytes")] },
        ]),
      );
      expect(screen.queryByRole("complementary", { name: "Preview" })).toBeNull();
      await user.click(within(viewer).getByRole("button", { name: "Close picture" }));

      await user.click(within(files).getByRole("button", { name: "Open scan.tif" }));
      const scan = await screen.findByRole("dialog", { name: "scan.tif" });
      expect(await within(scan).findByRole("img", { name: "scan.tif" })).toBeInTheDocument();
      expect(engine.calls.filter((call) => call === "message_file.picture")).toHaveLength(2);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("a sent data, code, notebook or email file opens beside the chat with its words", async () => {
    const { user, engine } = await openAcme();
    engine.messageFiles.words.set(
      "pipeline.ipynb",
      "# Q3 pipeline\n\n```python\nimport pandas\n```",
    );
    engine.messageFiles.words.set(
      "renewal.eml",
      "From: Priya Shah <priya@northwind.io>\nSubject: Northwind renewal\n\nHi Maya,",
    );
    engine.messageFiles.words.set("reply.msg", "From: Arne Möhle\nSubject: Re: Northwind");
    await user.upload(screen.getByLabelText("Files to attach"), [
      new File(["name: northwind-trial\nseats: 25\n"], "deploy.yaml", { type: "" }),
      new File(["export const SEAT_PRICE = 40;\n"], "pricing.ts", { type: "video/mp2t" }),
      new File(['{"cells": [], "nbformat": 4}'], "pipeline.ipynb", { type: "" }),
      new File(["Subject: Northwind renewal\n\nHi Maya,\n"], "renewal.eml", {
        type: "message/rfc822",
      }),
      new File(["\xd0\xcf\x11\xe0 an Outlook file"], "reply.msg", {
        type: "application/vnd.ms-outlook",
      }),
    ]);
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Read these{Enter}");
    await engine.nextRun();

    const sent = await within(sessionLog()).findByRole("list", { name: "Files you sent" });
    const pane = () => screen.getByRole("complementary", { name: "Preview" });
    for (const [name, words] of [
      ["deploy.yaml", "name: northwind-trial"],
      ["pricing.ts", "export const SEAT_PRICE = 40;"],
      ["renewal.eml", "From: Priya Shah <priya@northwind.io>Subject: Northwind renewal"],
      ["reply.msg", "From: Arne MöhleSubject: Re: Northwind"],
    ] as const) {
      await user.click(within(sent).getByRole("button", { name: `Open ${name}` }));
      expect(
        await within(pane()).findByRole("list", { name: `${name}, line by line` }),
      ).toHaveTextContent(words);
    }
    await user.click(within(sent).getByRole("button", { name: "Open pipeline.ipynb" }));
    expect(await within(pane()).findByRole("heading", { name: "Q3 pipeline" })).toBeInTheDocument();
    expect(within(pane()).getByText("import pandas")).toBeInTheDocument();
    expect(within(pane()).queryByText(/nbformat/)).toBeNull();
  });

  it("a sent Word file opens with its words and a workbook with its sheet grid", async () => {
    const { user, engine, computer } = await openAcme();
    engine.messageFiles.words.set("order.docx", "# Order form\n\nSigned by Priya.");
    engine.messageFiles.sheets.set("pipeline.xlsx", [
      {
        name: "Pipeline",
        rows: [
          ["Deal", "Amount"],
          ["Acme", "18240"],
        ],
        truncated: false,
      },
    ]);
    await user.upload(screen.getByLabelText("Files to attach"), [
      new File(["the order's bytes"], "order.docx", {
        type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      }),
      new File(["the workbook's bytes"], "pipeline.xlsx", {
        type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      }),
    ]);
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Read these{Enter}");
    await engine.nextRun();

    const sent = await within(sessionLog()).findByRole("list", { name: "Files you sent" });
    const pane = () => screen.getByRole("complementary", { name: "Preview" });
    await user.click(within(sent).getByRole("button", { name: "Open order.docx" }));
    expect(await within(pane()).findByRole("heading", { name: "Order form" })).toBeInTheDocument();
    expect(within(pane()).getByText("Signed by Priya.")).toBeInTheDocument();
    await user.click(within(pane()).getByRole("button", { name: "Download" }));
    await waitFor(() =>
      expect(computer.downloads).toEqual([
        { name: "order.docx", bytes: [...new TextEncoder().encode("the order's bytes")] },
      ]),
    );

    await user.click(within(sent).getByRole("button", { name: "Open pipeline.xlsx" }));
    const grid = await within(pane()).findByRole("table", { name: "Pipeline" });
    expect(
      within(grid)
        .getAllByRole("row")
        .map((row) => Array.from(row.children, (cell) => cell.textContent)),
    ).toEqual([
      ["", "A", "B"],
      ["1", "Deal", "Amount"],
      ["2", "Acme", "18240"],
    ]);
    expect(within(pane()).getByRole("button", { name: "Download" })).toBeInTheDocument();
  });

  it("a sent workbook whose sheets the engine can't read shows its words instead", async () => {
    const { user, engine } = await openAcme();
    engine.messageFiles.words.set("renewals.xls", "Sheet: Renewals\nAcme,2026-03-01");
    await user.upload(
      screen.getByLabelText("Files to attach"),
      new File(["an old workbook"], "renewals.xls", { type: "application/vnd.ms-excel" }),
    );
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Read this{Enter}");
    await engine.nextRun();

    const sent = await within(sessionLog()).findByRole("list", { name: "Files you sent" });
    await user.click(within(sent).getByRole("button", { name: "Open renewals.xls" }));
    const pane = await screen.findByRole("complementary", { name: "Preview" });
    expect(
      await within(pane).findByRole("list", { name: "renewals.xls, line by line" }),
    ).toHaveTextContent("Sheet: RenewalsAcme,2026-03-01");
    expect(engine.calls).toContain("message_file.sheets");
  });

  it("any file goes on a message, even one Atlas opens only on its cloud computer", async () => {
    const { user, engine } = await openAcme();
    fireEvent.drop(document.body, {
      dataTransfer: { files: [file("deck.zip", 2, "application/zip")], types: ["Files"] },
    });
    expect(await screen.findByText("deck.zip")).toBeInTheDocument();
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Open this{Enter}");
    await engine.nextRun();
    expect([...engine.messageFiles.sent.values()].map((f) => f.name)).toEqual(["deck.zip"]);
  });

  it("files dragged over the window are told what Atlas reads", async () => {
    await openAcme();
    fireEvent.dragEnter(document.body, { dataTransfer: { types: ["Files"] } });
    expect(await screen.findByText("Drop to attach to your message")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Any file. Up to 20 a message, 25 MB a picture, 200 MB audio, 500 MB video, 250 MB anything else.",
      ),
    ).toBeInTheDocument();
  });

  it("the + key's hint says what Atlas takes and how big, as the drop area does", async () => {
    await openAcme();
    const attach = screen.getByRole("button", { name: "Attach a file" });
    expect(attach).toHaveAccessibleDescription(
      "Attach a file. Any file. Up to 20 a message, 25 MB a picture, 200 MB audio, 500 MB video, 250 MB anything else.",
    );
  });

  it("files Atlas couldn't take stay on the box, with the words", async () => {
    const engine = new FakeEngine();
    engine.messageFiles.refusal = "Atlas is out of room for files.";
    const { user } = await openAcme(new FakeChatExtras(), { engine });
    await user.upload(screen.getByLabelText("Files to attach"), file("report.pdf"));
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Read this{Enter}");
    expect(
      await screen.findByText("Atlas couldn't take those files: Atlas is out of room for files."),
    ).toBeInTheDocument();
    expect(screen.getByText("report.pdf")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveValue("Read this");
    expect(engine.calls).not.toContain("prompt.submit");
  });

  it("an edit keeps the message's files", async () => {
    const { user, engine } = await openAcme();
    await user.upload(screen.getByLabelText("Files to attach"), file("plan.pdf"));
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Read it{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.complete());
    const asked = within(sessionLog())
      .getAllByRole("article")
      .filter((article) => article.dataset.role === "rep")
      .at(-1);
    if (!asked) throw new Error("The rep's message isn't shown");
    await user.click(within(asked).getByRole("button", { name: "Edit message" }));
    const editor = within(sessionLog()).getByRole("textbox");
    await user.clear(editor);
    await user.type(editor, "Read it closely{Enter}");
    await engine.nextRun();
    const submits = engine.requests.filter((request) => request.method === "prompt.submit");
    expect(submits.map((request) => request.params)).toMatchObject([
      { text: "Read it", file_ids: ["mf-1"] },
      { text: "Read it closely", file_ids: ["mf-1"] },
    ]);
  });

  it("a long job shows progress without costs or keys of its own, even in developer mode", async () => {
    const engine = new FakeEngine();
    engine.tasks.set("task-acme", {
      id: "task-acme",
      session_id: "acme",
      instruction: "Research Acme",
      parent_id: null,
      status: "running",
      wait_reason: null,
      result: "",
      stop_requested: false,
      iterations: 2,
      spent_usd: 0.5,
      reserved_usd: 0.1,
      created_at: 1,
      updated_at: 2,
      checkpoint: "Read 12 emails. Next: the filings.",
      steps: [],
    });
    await openAcme(new FakeChatExtras(), { engine, bridge: { developer: true } });
    const progress = await screen.findByRole("region", { name: "Task progress" });
    expect(within(progress).getByText("Working")).toBeInTheDocument();
    expect(within(progress).getByText("Read 12 emails. Next: the filings.")).toBeInTheDocument();
    expect(within(progress).queryByRole("button", { name: "Stop" })).toBeNull();
    expect(await screen.findByRole("button", { name: "Stop" })).toBeInTheDocument();
    expect(within(progress).queryByText(/Usage and estimates/)).toBeNull();
    expect(within(progress).queryByText("Spending details")).toBeNull();
    expect(engine.calls).not.toContain("cost.read");
  });

  it("a message with files sent while Atlas works joins the turn at once, files and all", async () => {
    const { user, engine } = await openAcme();
    const box = screen.getByRole("textbox", { name: "Message Atlas" });
    await user.type(box, "Draft the renewal{Enter}");
    const run = await engine.nextRun();

    expect(screen.getByRole("button", { name: "Attach a file" })).toBeEnabled();
    await user.upload(screen.getByLabelText("Files to attach"), file("pricing.pdf"));
    await user.type(box, "Use this pricing{Enter}");

    await waitFor(() => expect(run.corrections).toEqual(["Use this pricing"]));
    const submits = engine.requests.filter((request) => request.method === "prompt.submit");
    expect(submits.at(-1)?.params).toMatchObject({
      session_id: "acme",
      text: "Use this pricing",
      file_ids: ["mf-1"],
    });
    const sent = within(sessionLog()).getByRole("list", { name: "Files you sent" });
    expect(within(sent).getByText("pricing.pdf")).toBeInTheDocument();
    expect(within(sessionLog()).getByText("Use this pricing")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Take pricing.pdf off the message" })).toBeNull();
    expect(engine.calls).not.toContain("session.interrupt");
  });

  it("several quick messages while Atlas works all reach the turn, in the order sent", async () => {
    const { user, engine } = await openAcme();
    const box = screen.getByRole("textbox", { name: "Message Atlas" });
    await user.type(box, "Draft the renewal{Enter}");
    const run = await engine.nextRun();

    await user.upload(screen.getByLabelText("Files to attach"), file("pricing.pdf"));
    await user.type(box, "Use this pricing{Enter}");
    await waitFor(() => expect(run.corrections).toEqual(["Use this pricing"]));
    await user.type(box, "Cc Sasha{Enter}");
    await user.type(box, "Keep it short{Enter}");

    await waitFor(() =>
      expect(run.corrections).toEqual(["Use this pricing", "Cc Sasha", "Keep it short"]),
    );
    for (const words of run.corrections)
      expect(within(sessionLog()).getByText(words)).toBeInTheDocument();
  });

  it("words typed while a message's files upload are the next message, without the sent words", async () => {
    const { user, engine } = await openAcme();
    const box = screen.getByRole("textbox", { name: "Message Atlas" });
    await user.type(box, "Draft the renewal{Enter}");
    const run = await engine.nextRun();
    await user.upload(screen.getByLabelText("Files to attach"), file("pricing.pdf"));
    const upload = engine.messageFiles.holdFinish();

    await user.type(box, "Use this pricing{Enter}");
    await user.type(box, "Cc Sasha");
    upload();

    await waitFor(() => expect(run.corrections).toEqual(["Use this pricing"]));
    expect(box).toHaveValue("Cc Sasha");
    await user.type(box, "{Enter}");
    await waitFor(() => expect(run.corrections).toEqual(["Use this pricing", "Cc Sasha"]));
  });

  it("Escape with files on the box doesn't stop Atlas", async () => {
    const { user, engine } = await openAcme();
    await user.type(
      screen.getByRole("textbox", { name: "Message Atlas" }),
      "Draft the renewal{Enter}",
    );
    await engine.nextRun();
    await user.upload(screen.getByLabelText("Files to attach"), file("pricing.pdf"));

    await user.keyboard("{Escape}");

    expect(engine.calls).not.toContain("session.interrupt");
    expect(screen.getByText("pricing.pdf")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send" })).toHaveAttribute("data-variant", "primary");
    expect(screen.getByRole("button", { name: "Stop" })).toHaveAttribute("data-variant", "quiet");
  });

  it("files wait with their own session", async () => {
    const fake = new FakeChatExtras();
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "How is Acme doing?"],
        ["atlas", "Acme renews in March."],
      ],
      "Acme",
    );
    engine.seed(
      "globex",
      [
        ["rep", "And Globex?"],
        ["atlas", "Globex is quiet."],
      ],
      "Globex",
    );
    const { user } = await openMainWindow({ engine, sources: fake.sources });
    await openFromRail("Acme");
    await within(sessionLog()).findByText("Acme renews in March.");
    await user.upload(screen.getByLabelText("Files to attach"), file("report.pdf"));
    expect(screen.getByText("report.pdf")).toBeInTheDocument();
    await openFromRail("Globex");
    await within(sessionLog()).findByText("Globex is quiet.");
    expect(screen.queryByText("report.pdf")).toBeNull();
    await openFromRail("Acme");
    expect(await screen.findByText("report.pdf")).toBeInTheDocument();
  });
});
