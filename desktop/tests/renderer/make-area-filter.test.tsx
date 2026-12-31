// The Library filters what Atlas made by work area when pieces span areas.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { engineWith, open } from "./work-fixtures";

const main = () => screen.getByRole("main");

it("filters the Library's pieces by work area and returns to All areas", async () => {
  const engine = engineWith();
  engine.handlers["artifact.list"] = (_params, { answer }) =>
    answer({
      files: [
        {
          id: "file-fin",
          task_id: "t1",
          session_id: "chat-1",
          root_session_id: "chat-1",
          reply_id: null,
          digest: "sha256-fin",
          name: "q4-runway.pptx",
          kind: "office",
          media_type: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
          size: 14000,
          created_at: 1_791_558_000,
          area: "finance",
        },
        {
          id: "file-mkt",
          task_id: "t2",
          session_id: "chat-2",
          root_session_id: "chat-2",
          reply_id: null,
          digest: "sha256-mkt",
          name: "launch-poster.png",
          kind: "image",
          media_type: "image/png",
          size: 9000,
          created_at: 1_791_558_100,
          area: "marketing",
        },
      ],
      used_bytes: 23000,
      limit_bytes: 1_000_000,
      warning: false,
    });

  const { user } = await open(engine, "Library");
  expect(await within(main()).findByRole("button", { name: /^q4-runway/i })).toBeVisible();
  expect(within(main()).getByRole("button", { name: /^launch-poster/i })).toBeVisible();

  const areaTrigger = within(main()).getByRole("button", { name: "Filter by work area" });
  expect(areaTrigger).toHaveTextContent("All areas");

  await user.click(areaTrigger);
  await user.click(screen.getByRole("menuitemradio", { name: "Finance" }));

  await waitFor(() =>
    expect(within(main()).queryByRole("button", { name: /^launch-poster/i })).toBeNull(),
  );
  expect(within(main()).getByRole("button", { name: /^q4-runway/i })).toBeVisible();
  expect(within(main()).getByRole("button", { name: "Filter by work area" })).toHaveTextContent(
    "Finance",
  );

  await user.click(within(main()).getByRole("button", { name: "Filter by work area" }));
  await user.click(screen.getByRole("menuitemradio", { name: "All areas" }));

  expect(await within(main()).findByRole("button", { name: /^launch-poster/i })).toBeVisible();
  expect(within(main()).getByRole("button", { name: /^q4-runway/i })).toBeVisible();
});

it("hides the area filter when no pieces carry a work area", async () => {
  const engine = engineWith();
  engine.handlers["artifact.list"] = (_params, { answer }) =>
    answer({
      files: [
        {
          id: "file-plain",
          task_id: "t1",
          session_id: "chat-1",
          root_session_id: "chat-1",
          reply_id: null,
          digest: "sha256-plain",
          name: "notes.pdf",
          kind: "pdf",
          media_type: "application/pdf",
          size: 5000,
          created_at: 1_791_558_000,
          area: null,
        },
      ],
      used_bytes: 5000,
      limit_bytes: 1_000_000,
      warning: false,
    });

  await open(engine, "Library");
  expect(await within(main()).findByRole("button", { name: /^notes/i })).toBeVisible();
  expect(within(main()).queryByRole("button", { name: "Filter by work area" })).toBeNull();
});
