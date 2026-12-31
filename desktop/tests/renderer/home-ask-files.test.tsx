// Files on Home's ask box.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { noExtras } from "./fake-chat-extras";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, reachAtlas, reachBox } from "./open-main-window";
import { engineDoes, messageBox, openFromRail, sessionLog } from "./open-session";

const file = (name: string, kb = 12, type = "application/pdf") =>
  new File(["x".repeat(kb * 1024)], name, { type });
/** Home's box, reached for: it is put away until then. */
const askBox = messageBox;
const railButton = (name: string) =>
  within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", { name });

describe("files on Home's ask box", () => {
  it("go on the box by +, paste or a drop, and Start carries them into the new chat first", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    reachAtlas();
    const attach = await screen.findByRole("button", { name: "Attach a file" });
    expect(attach).toHaveAccessibleDescription(
      "Attach a file. Any file. Up to 20 a message, 25 MB a picture, 200 MB audio, 500 MB video, 250 MB anything else.",
    );
    await user.upload(await screen.findByLabelText("Files to attach"), file("report.pdf"));
    expect(screen.getByText("report.pdf")).toBeInTheDocument();
    expect(screen.getByText("12 KB")).toBeInTheDocument();
    fireEvent.paste(askBox(), {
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

    await user.type(askBox(), "Summarise these");
    await user.click(screen.getByRole("button", { name: "Start" }));

    const run = await engine.nextRun();
    expect(run.prompt).toBe("Summarise these");
    const submitted = engine.requests.find((request) => request.method === "prompt.submit");
    expect(submitted?.params).toMatchObject({
      session_id: run.sessionId,
      file_ids: ["mf-1", "mf-2"],
    });
    expect(
      [...engine.messageFiles.sent.values()].map((f) => [f.name, f.session_id, f.kept]),
    ).toEqual([
      ["report.pdf", run.sessionId, true],
      ["notes.csv", run.sessionId, true],
    ]);
    const sent = within(sessionLog()).getByRole("list", { name: "Files you sent" });
    expect(
      within(sent)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["report.pdf12 KB", "notes.csv2 KB"]);

    await user.click(railButton("Home"));
    expect(await reachBox("Ask Atlas")).toHaveValue("");
    expect(screen.queryByText("report.pdf")).toBeNull();
  });

  it("dropped with the box put away, open it with the file and the cursor in it", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    expect(screen.queryByRole("textbox", { name: "Ask Atlas" })).toBeNull();
    const took = !fireEvent.drop(document.body, {
      dataTransfer: { files: [file("notes.csv", 2, "text/csv")], types: ["Files"] },
    });
    // Not taken, the window would go to the file instead.
    expect(took).toBe(true);
    expect(await screen.findByText("notes.csv")).toBeVisible();
    expect(askBox()).toHaveFocus();
  });

  it("stay on the box while the user is elsewhere, as its words do", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    const { user } = await openMainWindow({ engine });
    reachAtlas();
    await user.upload(await screen.findByLabelText("Files to attach"), file("report.pdf"));
    await user.type(askBox(), "Read this");

    await openFromRail("Acme");
    await user.click(railButton("Home"));
    await reachBox("Ask Atlas");

    expect(await screen.findByText("report.pdf")).toBeInTheDocument();
    expect(askBox()).toHaveValue("Read this");
  });

  it("that Atlas couldn't take stay on the box with the words, saying why", async () => {
    const engine = new FakeEngine();
    engine.messageFiles.refusal = "Atlas is out of room for files.";
    const { user } = await openMainWindow({ engine });
    reachAtlas();
    await user.upload(await screen.findByLabelText("Files to attach"), file("report.pdf"));
    await user.type(askBox(), "Read this");
    await user.click(screen.getByRole("button", { name: "Start" }));

    expect(
      await screen.findByText("Atlas couldn't take those files: Atlas is out of room for files."),
    ).toBeInTheDocument();
    expect(screen.getByText("report.pdf")).toBeInTheDocument();
    expect(askBox()).toHaveValue("Read this");
    expect(engine.calls).not.toContain("prompt.submit");
  });

  it("never send their words into a chat opened while they upload, and leave the box once gone", async () => {
    const engine = new FakeEngine();
    engine.seed("globex", [["atlas", "Globex is quiet."]], "Globex");
    const { user } = await openMainWindow({ engine });
    let release: () => void = () => undefined;
    const finish = engine.handlers["message_file.finish"];
    engine.handlers["message_file.finish"] = (params, exchange) => {
      release = () => finish(params, exchange);
    };
    reachAtlas();
    await user.upload(await screen.findByLabelText("Files to attach"), file("Big deck.pdf"));
    await user.type(askBox(), "Summarise it");
    await user.click(screen.getByRole("button", { name: "Start" }));
    await waitFor(() =>
      expect(engine.requests.some((r) => r.method === "message_file.finish")).toBe(true),
    );

    await openFromRail("Globex");
    await within(sessionLog()).findByText("Globex is quiet.");
    await engineDoes(release);

    expect(engine.requests.filter((r) => r.method === "prompt.submit")).toEqual([]);
    await user.click(railButton("Home"));
    expect(await reachBox("Ask Atlas")).toHaveValue("Summarise it");
    expect(screen.queryByText("Big deck.pdf")).toBeNull();
  });

  it("show no + key where this Atlas takes no files", async () => {
    await openMainWindow({ sources: noExtras().sources });
    reachAtlas();
    expect(askBox()).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Attach a file" })).toBeNull();
  });
});
