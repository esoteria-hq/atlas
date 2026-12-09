// The Work overview page includes a Make studio section below Areas explaining what Make creates
// across all areas and linking into Make.
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { engineWith, open } from "./work-fixtures";

const main = () => screen.getByRole("main");

it("shows the Make studio card on Work with its description, quick starts, and Open Make action", async () => {
  const engine = engineWith();
  const { user } = await open(engine, "Work");

  const studio = await within(main()).findByRole("region", { name: "Studio" });
  expect(
    within(studio).getByText("Decks, documents, sheets, pictures, and tools across all areas."),
  ).toBeVisible();
  expect(within(studio).getByRole("button", { name: "Make a 6-slide deck" })).toBeVisible();

  await user.click(within(studio).getByRole("button", { name: "Open Make" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Make" })).toBeVisible();
});

it("counts published pieces across Work on the Make studio card", async () => {
  const engine = engineWith();
  engine.handlers["artifact.list"] = (_params, { answer }) =>
    answer({
      files: [
        {
          id: "file-1",
          task_id: "t1",
          session_id: "chat-1",
          root_session_id: "chat-1",
          reply_id: null,
          digest: "sha256-deck",
          name: "board-deck.pptx",
          kind: "office",
          media_type: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
          size: 12000,
          created_at: 1_791_558_000,
          area: "finance",
        },
        {
          id: "file-2",
          task_id: "t2",
          session_id: "chat-2",
          root_session_id: "chat-2",
          reply_id: null,
          digest: "sha256-banner",
          name: "launch-banner.png",
          kind: "image",
          media_type: "image/png",
          size: 8400,
          created_at: 1_791_558_100,
          area: "marketing",
        },
      ],
      used_bytes: 20400,
      limit_bytes: 1_000_000,
      warning: false,
    });

  await open(engine, "Work");
  const studio = await within(main()).findByRole("region", { name: "Studio" });
  expect(await within(studio).findByText("2 pieces made across Work")).toBeVisible();
});
