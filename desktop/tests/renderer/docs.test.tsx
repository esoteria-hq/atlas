// A Doc in the side pane: its card opens it as a page, Edit turns it into its Markdown to change,
// and Save keeps the user's edit as its next version; a save made after Atlas changed it is
// refused, the user's words kept in the box.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FOLLOW_MS } from "../../src/renderer/app/files/CanvasFrame";
import type { ArtifactView, DocView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, searchTo } from "./open-main-window";
import { openFromRail } from "./open-session";

const PLAN: DocView = {
  doc_id: "d1",
  title: "Acme account plan",
  version: 1,
  body: "# Acme account plan\n\nRenewal is 14 March.\n",
  by: "atlas",
  updated_at: 1791696600,
};

function engineWithADoc(): FakeEngine {
  const engine = new FakeEngine();
  engine.publishedFiles.set("doc-v1", {
    id: "doc-v1",
    task_id: "task",
    session_id: "chat",
    reply_id: null,
    name: "Acme account plan.doc.md",
    kind: "doc",
    media_type: "text/markdown",
    size: 60,
    digest: "digest",
    created_at: 1791696600,
  });
  engine.docs.set("doc-v1", PLAN);
  return engine;
}

async function openTheDoc(engine: FakeEngine) {
  const opened = await openMainWindow({ engine });
  await searchTo(opened.user, "Activity");
  await opened.user.click(await screen.findByRole("button", { name: /Acme account plan/ }));
  const file = await screen.findByRole("article", { name: "Acme account plan.doc.md" });
  return { ...opened, file };
}

it("opens a Doc as a page, and saves the user's edit as its next version", async () => {
  const engine = engineWithADoc();
  const { user, file } = await openTheDoc(engine);
  expect(within(file).getByText(/^Doc/)).toBeInTheDocument();
  expect(
    await within(file).findByRole("heading", { name: "Acme account plan" }),
  ).toBeInTheDocument();

  await user.click(within(file).getByRole("button", { name: "Edit" }));
  const box = within(file).getByRole("textbox", { name: "Acme account plan" });
  await user.type(box, "Legal review takes three weeks.");
  await user.click(within(file).getByRole("button", { name: "Save" }));

  await waitFor(() =>
    expect(engine.docSaves).toEqual([
      { file_id: "doc-v1", version: 1, body: `${PLAN.body}Legal review takes three weeks.` },
    ]),
  );
  expect(await within(file).findByText(/Legal review takes three weeks\./)).toBeInTheDocument();
  expect(within(file).getByText("You edited it last")).toBeInTheDocument();
});

it("refuses a save made after Atlas changed the Doc, keeping the user's words", async () => {
  const engine = engineWithADoc();
  const { user, file } = await openTheDoc(engine);
  await user.click(await within(file).findByRole("button", { name: "Edit" }));
  engine.docs.set("doc-v1", { ...PLAN, version: 2, body: `${PLAN.body}Atlas's line.\n` });
  const box = within(file).getByRole("textbox", { name: "Acme account plan" });
  await user.type(box, "Mine.");

  await user.click(within(file).getByRole("button", { name: "Save" }));

  expect(await within(file).findByText(/Atlas changed this Doc/)).toBeInTheDocument();
  expect(box).toHaveValue(`${PLAN.body}Mine.`);
  await user.click(within(file).getByRole("button", { name: "Open its newest version" }));
  expect(within(file).getByRole("textbox", { name: "Acme account plan" })).toHaveValue(
    `${PLAN.body}Atlas's line.\n`,
  );
});

afterEach(() => vi.useRealTimers());

it("a Doc that can't be read waits for Try again rather than a timer", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = engineWithADoc();
  engine.handlers["doc.get"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  const { user, file } = await openTheDoc(engine);
  const failed = await within(file).findByRole("alert");
  await waitFor(() => expect(failed).toHaveTextContent("Atlas couldn't read this Doc."));
  const asked = () => engine.calls.filter((method) => method === "doc.get").length;
  const before = asked();

  await act(() => vi.advanceTimersByTimeAsync(FOLLOW_MS * 2 + 100));
  expect(asked()).toBe(before);

  engine.handlers["doc.get"] = (_params, { answer }) => answer({ doc: PLAN });
  await user.click(within(failed).getByRole("button", { name: "Try again" }));
  expect(
    await within(file).findByRole("heading", { name: "Acme account plan" }),
  ).toBeInTheDocument();
});

const PLAN_V2: DocView = {
  ...PLAN,
  version: 2,
  body: "# Acme account plan\n\nRenewal is 21 March.\n\nExpand to 300 seats.\n",
  by: "atlas",
  updated_at: 1791697200,
};

const PLAN_V3: DocView = {
  ...PLAN,
  version: 3,
  body: "# Acme account plan\n\nRenewal is 28 March.\n\nExpand to 500 seats.\n",
  by: "user",
  updated_at: 1791697800,
};

function engineWithDocHistory(versions: DocView[]): FakeEngine {
  const engine = engineWithADoc();
  const newest = versions.at(-1);
  if (newest) {
    engine.docs.set("doc-v1", newest);
    engine.docHistory.set(newest.doc_id, versions);
  }
  return engine;
}

it("switches between saved Doc versions, views unified changes, and restores an older version", async () => {
  const engine = engineWithDocHistory([PLAN, PLAN_V2, PLAN_V3]);
  const { user, file } = await openTheDoc(engine);

  expect(await within(file).findByText(/Renewal is 28 March\./)).toBeInTheDocument();
  expect(within(file).getByRole("button", { name: "Version 3" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );

  await user.click(within(file).getByRole("button", { name: "Changes" }));
  const diff = await within(file).findByLabelText("Version changes");
  expect(within(file).getByText("v2 to v3")).toBeInTheDocument();
  expect(diff).toHaveTextContent("-Renewal is 21 March.");
  expect(diff).toHaveTextContent("+Renewal is 28 March.");

  await user.selectOptions(within(file).getByLabelText("Compare from version"), "1");
  await waitFor(() => expect(within(file).getByText("v1 to v3")).toBeInTheDocument());
  expect(within(file).getByLabelText("Version changes")).toHaveTextContent("-Renewal is 14 March.");

  await user.click(within(file).getByRole("button", { name: "Back to view" }));
  expect(within(file).queryByLabelText("Version changes")).toBeNull();

  await user.click(within(file).getByRole("button", { name: "Version 1" }));
  expect(await within(file).findByText(/Renewal is 14 March\./)).toBeInTheDocument();
  expect(within(file).getByText("Viewing v1 of 3")).toBeInTheDocument();

  await user.click(within(file).getByRole("button", { name: "Restore v1" }));
  await waitFor(() =>
    expect(engine.docSaves).toEqual([{ file_id: "doc-v1", version: 3, body: PLAN.body }]),
  );
  expect(await within(file).findByText("You edited it last")).toBeInTheDocument();
  expect(within(file).getByText(/Renewal is 14 March\./)).toBeInTheDocument();
});

const DOC_IN_ACME: ArtifactView = {
  id: "doc-v1",
  task_id: "task-acme",
  session_id: "acme",
  reply_id: 2,
  name: "Acme account plan.doc.md",
  kind: "doc",
  media_type: "text/markdown",
  size: 120,
  digest: "d-doc",
  created_at: 1791696600,
};

const submitted = (engine: FakeEngine) => engine.paramsSent("prompt.submit");

it("pins multiple click-to-comment notes on a Doc and applies them in one prompt.submit batch", async () => {
  const engine = new FakeEngine();
  engine.publishedFiles.set(DOC_IN_ACME.id, DOC_IN_ACME);
  engine.docs.set("doc-v1", PLAN_V2);
  engine.seed(
    "acme",
    [
      ["rep", "Write the Acme account plan"],
      ["atlas", "Here is the Acme account plan."],
    ],
    "Acme",
  );
  const { user } = await openMainWindow({ engine });
  await openFromRail("Acme");
  await user.click(await screen.findByRole("button", { name: "Open preview" }));
  const pane = await screen.findByRole("complementary", { name: "Preview" });
  expect(await within(pane).findByText("Renewal is 21 March.")).toBeInTheDocument();

  const commentButton = within(pane).getByRole("button", { name: "Comment" });
  await user.click(commentButton);
  expect(commentButton).toHaveAttribute("aria-pressed", "true");
  expect(
    within(pane).getByText("Highlight text or click any paragraph to add a comment"),
  ).toBeInTheDocument();

  await user.click(within(pane).getByText("Renewal is 21 March."));
  await user.type(within(pane).getByLabelText("Comment note"), "Move renewal to 1 April");
  await user.click(within(pane).getByRole("button", { name: "Add comment" }));

  await user.click(within(pane).getByText("Expand to 300 seats."));
  await user.type(within(pane).getByLabelText("Comment note"), "Target 450 seats instead");
  await user.click(within(pane).getByRole("button", { name: "Add comment" }));

  expect(within(pane).getByText("2 pinned comments")).toBeInTheDocument();
  await user.click(within(pane).getByRole("button", { name: "Apply 2 comments" }));

  await waitFor(() => expect(submitted(engine)).toHaveLength(1));
  expect(submitted(engine)[0]).toMatchObject({
    session_id: "acme",
    text: "Apply 2 comments to Acme account plan",
    review_comments: [
      {
        kind: "doc",
        file_id: "doc-v1",
        quote: "Renewal is 21 March.",
        note: "Move renewal to 1 April",
        version: 2,
      },
      {
        kind: "doc",
        file_id: "doc-v1",
        quote: "Expand to 300 seats.",
        note: "Target 450 seats instead",
        version: 2,
      },
    ],
  });
  expect(within(pane).queryByText("2 pinned comments")).toBeNull();
  expect(commentButton).toHaveAttribute("aria-pressed", "false");
});
