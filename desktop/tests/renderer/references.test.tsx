// Durable user-managed references under What Atlas knows.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, searchTo } from "./open-main-window";

async function openMemory(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine });
  await searchTo(page.user, "What Atlas knows");
  await screen.findByRole("heading", { level: 1, name: "What Atlas knows" });
  return page;
}

describe("References under What Atlas knows", () => {
  it("renders saved references, filters by pill and search, previews text, and removes", async () => {
    const engine = new FakeEngine();
    engine.whatAtlasKnows.overview = {
      points: [
        {
          id: "about:1",
          text: "Works in Helsinki.",
          shown: "Works in Helsinki.",
          group: "you",
          kind: "about",
          source: null,
          at: null,
          raw: null,
        },
      ],
      unavailable: [],
    };
    engine.references.seed({
      id: "ref_link",
      kind: "link",
      title: "Enterprise Pricing Page",
      url: "https://example.com/pricing",
      note: "Check before quoting annual deals.",
      topics: ["pricing", "enterprise"],
      file_name: null,
      bytes: 0,
      created_at: 1_791_000_000,
      updated_at: 1_791_000_000,
      preview: "https://example.com/pricing",
    });
    engine.references.seed(
      {
        id: "ref_text",
        kind: "text",
        title: "Security Answers",
        url: null,
        note: "Standard vendor responses.",
        topics: ["security"],
        file_name: null,
        bytes: 31,
        created_at: 1_791_000_100,
        updated_at: 1_791_000_100,
        preview: "SOC 2 Type II renewed annually.",
      },
      "SOC 2 Type II renewed annually.",
    );

    const { user } = await openMemory(engine);
    const section = await screen.findByRole("region", { name: "References" });
    expect(within(section).getByText("Enterprise Pricing Page")).toBeInTheDocument();
    expect(within(section).getByText("Check before quoting annual deals.")).toBeInTheDocument();
    expect(within(section).getByText("pricing")).toBeInTheDocument();
    expect(
      within(section).getByRole("link", { name: "https://example.com/pricing" }),
    ).toBeVisible();
    expect(document.querySelectorAll("main .btn-primary")).toHaveLength(0);
    expect(document.querySelectorAll("main select")).toHaveLength(0);

    await user.click(screen.getByRole("tab", { name: /^References/ }));
    expect(screen.queryByRole("region", { name: "You and how you work" })).toBeNull();
    expect(within(section).getByText("Security Answers")).toBeInTheDocument();

    const search = screen.getByRole("textbox", { name: "Find a memory" });
    await user.type(search, "security");
    expect(within(section).queryByText("Enterprise Pricing Page")).toBeNull();
    expect(within(section).getByText("Security Answers")).toBeInTheDocument();

    await user.click(
      within(section).getByRole("button", { name: "Preview reference: Security Answers" }),
    );
    expect(await within(section).findByText("SOC 2 Type II renewed annually.")).toBeInTheDocument();

    await user.click(
      within(section).getByRole("button", { name: "Remove reference: Security Answers" }),
    );
    await waitFor(() => expect(within(section).queryByText("Security Answers")).toBeNull());
    expect(engine.references.items.map((item) => item.id)).toEqual(["ref_link"]);
  });

  it("adds a link and a pasted text reference from the inline form", async () => {
    const engine = new FakeEngine();
    const { user } = await openMemory(engine);
    const section = await screen.findByRole("region", { name: "References" });

    await user.click(within(section).getByRole("button", { name: "Add reference" }));
    expect(document.querySelectorAll("main select")).toHaveLength(0);

    await user.type(screen.getByRole("textbox", { name: "Reference title" }), "Brand Guide");
    await user.type(
      screen.getByRole("textbox", { name: "Reference URL" }),
      "https://example.com/brand",
    );
    await user.type(
      screen.getByRole("textbox", { name: "Reference note" }),
      "Use for deck colors.",
    );
    await user.type(screen.getByRole("textbox", { name: "Reference topics" }), "brand, design");
    await user.click(screen.getByRole("button", { name: "Save reference" }));

    expect(await within(section).findByText("Brand Guide")).toBeInTheDocument();
    expect(within(section).getByText("brand")).toBeInTheDocument();
    expect(within(section).getByText("design")).toBeInTheDocument();

    await user.click(within(section).getByRole("button", { name: "Add reference" }));
    await user.click(
      within(screen.getByRole("radiogroup", { name: "Reference kind" })).getByRole("radio", {
        name: "Text",
      }),
    );
    await user.type(screen.getByRole("textbox", { name: "Reference title" }), "Escalation Tree");
    await user.type(
      screen.getByRole("textbox", { name: "Reference text" }),
      "Call primary pager first.",
    );
    await user.click(screen.getByRole("button", { name: "Save reference" }));

    expect(await within(section).findByText("Escalation Tree")).toBeInTheDocument();
    expect(engine.references.items).toHaveLength(2);
    expect(engine.references.items.map((item) => item.kind)).toEqual(["text", "link"]);
  });

  it("closes the preview box instead of staying stuck on Loading when reading fails", async () => {
    const engine = new FakeEngine();
    engine.references.seed(
      {
        id: "ref_text",
        kind: "text",
        title: "Security Answers",
        url: null,
        note: "Standard vendor responses.",
        topics: ["security"],
        file_name: null,
        bytes: 31,
        created_at: 1_791_000_100,
        updated_at: 1_791_000_100,
        preview: "SOC 2 Type II renewed annually.",
      },
      "SOC 2 Type II renewed annually.",
    );
    const baseRead = engine.handlers["references.read"];
    let shouldFail = true;
    engine.handlers["references.read"] = (params, exchange) => {
      if (shouldFail) {
        exchange.refuse({ code: -32603, message: "Reference store unavailable." });
        return;
      }
      baseRead(params, exchange);
    };

    const { user } = await openMemory(engine);
    const section = await screen.findByRole("region", { name: "References" });
    await user.click(
      within(section).getByRole("button", { name: "Preview reference: Security Answers" }),
    );

    expect(await within(section).findByRole("alert")).toHaveTextContent(
      "Reference store unavailable.",
    );
    expect(within(section).queryByText("Loading…")).toBeNull();
    const previewButton = within(section).getByRole("button", {
      name: "Preview reference: Security Answers",
    });
    expect(previewButton).toHaveAttribute("aria-expanded", "false");

    shouldFail = false;
    await user.click(previewButton);
    expect(await within(section).findByText("SOC 2 Type II renewed annually.")).toBeInTheDocument();
  });

  it("clears a previously chosen file when the user later picks an empty or oversized file", async () => {
    const engine = new FakeEngine();
    const { user } = await openMemory(engine);
    const section = await screen.findByRole("region", { name: "References" });

    await user.click(within(section).getByRole("button", { name: "Add reference" }));
    await user.click(
      within(screen.getByRole("radiogroup", { name: "Reference kind" })).getByRole("radio", {
        name: "File",
      }),
    );

    const fileInput = screen.getByLabelText("Reference file") as HTMLInputElement;
    const validFile = new File(["valid notes"], "notes.txt", { type: "text/plain" });
    await user.upload(fileInput, validFile);
    expect(await screen.findByText("Selected: notes.txt")).toBeInTheDocument();

    const emptyFile = new File([], "empty.txt", { type: "text/plain" });
    await user.upload(fileInput, emptyFile);
    expect(await screen.findByRole("alert")).toHaveTextContent("That file is empty.");
    expect(screen.queryByText("Selected: notes.txt")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Save reference" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose a file to upload.");
    expect(engine.references.items).toHaveLength(0);

    await user.upload(fileInput, validFile);
    expect(await screen.findByText("Selected: notes.txt")).toBeInTheDocument();

    const oversizedFile = new File([new Uint8Array(5 * 1024 * 1024 + 1)], "huge.bin", {
      type: "application/octet-stream",
    });
    await user.upload(fileInput, oversizedFile);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "File exceeds the 5 MB reference limit.",
    );
    expect(screen.queryByText("Selected: notes.txt")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Save reference" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose a file to upload.");
    expect(engine.references.items).toHaveLength(0);
  });
});
