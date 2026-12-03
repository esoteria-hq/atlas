// Share on a file: private until the user shares it, with named people or a link that ends;
// every share listed with who or which link, when it ends, and Revoke
// (.scratch/files-and-documents/issues/20).
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, searchTo } from "./open-main-window";
import { openFromRail } from "./open-session";

const NOTES: ArtifactView = {
  id: "notes",
  task_id: "task-acme",
  session_id: "acme",
  reply_id: 2,
  name: "Acme notes.docx",
  kind: "office",
  media_type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  size: 12_000,
  digest: "d-notes",
  created_at: 1791696600,
};

const sharing = () => screen.findByRole("region", { name: "Sharing Acme notes.docx" });

async function openNotes(engine = new FakeEngine()) {
  engine.publishedFiles.set(NOTES.id, NOTES);
  const page = await openMainWindow({ engine });
  await searchTo(page.user, "What Atlas did");
  await page.user.click(await screen.findByRole("button", { name: /Acme notes.docx/ }));
  const file = await screen.findByRole("article", { name: "Acme notes.docx" });
  await page.user.click(within(file).getByRole("button", { name: "Share" }));
  return { ...page, engine };
}

it("is private until shared, then lists the people it's shared with until revoked", async () => {
  const { user, engine } = await openNotes();
  const panel = await sharing();
  expect(await within(panel).findByText("Only you can open it.")).toBeInTheDocument();

  await user.type(
    within(panel).getByRole("textbox", { name: "Share with people" }),
    "dana@acme.com",
  );
  await user.click(within(panel).getByRole("button", { name: "Share" }));

  const listed = await within(panel).findByRole("list", { name: "Shared with" });
  expect(within(listed).getByText("dana@acme.com")).toBeInTheDocument();
  expect(within(listed).getByText("Until you revoke it")).toBeInTheDocument();
  expect(engine.requests.find((r) => r.method === "share.create")?.params).toEqual({
    file_id: "notes",
    people: ["dana@acme.com"],
  });

  await user.click(within(listed).getByRole("button", { name: "Revoke" }));
  expect(await within(panel).findByText("Only you can open it.")).toBeInTheDocument();
  expect(engine.shares).toEqual([]);
});

it("makes a link that ends in the days the user picks", async () => {
  const { user, engine } = await openNotes();
  const panel = await sharing();

  await user.selectOptions(within(panel).getByRole("combobox"), "30");
  await user.click(within(panel).getByRole("button", { name: "Make link" }));

  const listed = await within(panel).findByRole("list", { name: "Shared with" });
  expect(within(listed).getByText("Anyone with the link")).toBeInTheDocument();
  expect(within(listed).getByText(/^Ends /)).toBeInTheDocument();
  expect(engine.requests.find((r) => r.method === "share.create")?.params).toEqual({
    file_id: "notes",
    expires_in_days: 30,
  });
});

// A self-hosted Atlas's app reaches its engine at its own computer's address, so a link would open
// for nobody else: Share offers the file itself instead.
it("offers Download and no link on an Atlas nobody else can reach", async () => {
  const engine = new FakeEngine();
  engine.handlers["share.list"] = (_params, { answer }) => answer({ shares: [], reachable: false });
  engine.publishedBytes.set(NOTES.id, new TextEncoder().encode("bytes of the notes"));
  const { user, computer } = await openNotes(engine);
  const panel = await sharing();

  expect(
    await within(panel).findByText("Links need Atlas to be reachable from the internet."),
  ).toBeInTheDocument();
  expect(within(panel).queryByRole("button", { name: "Make link" })).not.toBeInTheDocument();
  expect(
    within(panel).queryByRole("textbox", { name: "Share with people" }),
  ).not.toBeInTheDocument();
  expect(within(panel).queryByText("Only you can open it.")).not.toBeInTheDocument();

  await user.click(within(panel).getByRole("button", { name: "Download" }));

  await waitFor(() =>
    expect(computer.downloads).toEqual([
      { name: "Acme notes.docx", bytes: [...new TextEncoder().encode("bytes of the notes")] },
    ]),
  );
  expect(engine.requests.some((r) => r.method === "share.create")).toBe(false);
});

// 2026-11-04: the developer took Share off a chat's file card and its preview; a file is shared
// from its own page (What Atlas did, Documents).
it("offers no Share on a chat's file card or its preview", async () => {
  const engine = new FakeEngine();
  engine.publishedFiles.set(NOTES.id, NOTES);
  engine.seed(
    "acme",
    [
      ["rep", "Write up the Acme notes"],
      ["atlas", "Here they are."],
    ],
    "Acme",
  );
  const { user } = await openMainWindow({ engine });
  await openFromRail("Acme");

  await user.click(await screen.findByRole("button", { name: "Open preview" }));
  const pane = await screen.findByRole("complementary", { name: "Preview" });
  expect(screen.queryByRole("button", { name: /^Share/ })).not.toBeInTheDocument();
  expect(within(pane).getByRole("button", { name: "Download" })).toBeInTheDocument();
});

it("says it can't read who it's shared with, rather than that only the user can open it", async () => {
  const engine = new FakeEngine();
  engine.publishedFiles.set(NOTES.id, NOTES);
  engine.handlers["share.list"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "The store is busy" });
  const { user } = await openMainWindow({ engine });
  await searchTo(user, "What Atlas did");
  await user.click(await screen.findByRole("button", { name: /Acme notes.docx/ }));
  const file = await screen.findByRole("article", { name: "Acme notes.docx" });
  await user.click(within(file).getByRole("button", { name: "Share" }));

  const panel = await sharing();
  expect(
    await within(panel).findByText("Atlas can't read who it's shared with right now."),
  ).toBeInTheDocument();
  expect(within(panel).queryByText("Only you can open it.")).not.toBeInTheDocument();
  expect(within(panel).queryByRole("button", { name: "Make link" })).not.toBeInTheDocument();
});

// Until the engine says whether anyone else can reach Atlas, the panel offers no link: a
// self-hosted Atlas would otherwise flash a Make link it refuses.
it("offers no way to share while it reads whether anyone else can reach Atlas", async () => {
  const engine = new FakeEngine();
  engine.handlers["share.list"] = () => undefined;
  await openNotes(engine);
  const panel = await sharing();

  expect(await within(panel).findByText("Reading who it's shared with")).toBeInTheDocument();
  expect(within(panel).queryByRole("button", { name: "Make link" })).not.toBeInTheDocument();
  expect(
    within(panel).queryByRole("textbox", { name: "Share with people" }),
  ).not.toBeInTheDocument();
});
