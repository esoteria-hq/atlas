// A Doc in the side pane (.scratch/live-pages/issues/04): its card opens it as a page, Edit turns
// it into its Markdown to change, and Save keeps the user's edit as its next version; a save made
// after Atlas changed it is refused, the user's words kept in the box.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { DocView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, searchTo } from "./open-main-window";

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
  await searchTo(opened.user, "What Atlas did");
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
