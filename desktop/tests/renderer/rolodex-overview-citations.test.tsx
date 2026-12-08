import { render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { AtGlance } from "../../src/renderer/app/person/PageGlance";

it("shows source labels as prose in At a glance without making them links", () => {
  render(
    <AtGlance
      overview={{
        who: "Sales contact at Bulkco, as your CRM export lists them ([note](../raw/2026/12/import.md)).",
        standing: [
          {
            move: "them",
            text: "Waiting on [the **sales** team](<../raw/2026/12/sales.md>), see [their reply](raw/2026/12/reply.md).",
          },
        ],
        next: "Check [the follow-up](../raw/2026/12/reply.md#follow-up) on Friday.",
        written: "2026-12-08",
      }}
    />,
  );

  const glance = within(screen.getByRole("region", { name: "At a glance" }));
  expect(
    glance.getByText("Sales contact at Bulkco, as your CRM export lists them (note)."),
  ).toBeVisible();
  expect(glance.getByText("Waiting on the sales team, see their reply.")).toBeVisible();
  expect(glance.getByText("Check the follow-up on Friday.")).toBeVisible();
  expect(glance.queryByRole("link")).toBeNull();
});

it("keeps ordinary punctuation and unsupported source formats as written", () => {
  const who = "Ask R&D [West] (again); quote a_b and 2 * 3.";
  const standing = String.raw`Keep \[escaped](../raw/2026/12/note.md), [external](https://example.com), and [unknown](../raw/other.txt).`;
  const next = "Keep `[code](../raw/2026/12/note.md)` and [unfinished](../raw/2026/12/note.md";
  render(
    <AtGlance
      overview={{
        who,
        standing: [{ move: "none", text: standing }],
        next,
        written: "2026-12-08",
      }}
    />,
  );

  const glance = within(screen.getByRole("region", { name: "At a glance" }));
  expect(glance.getByText(who)).toBeVisible();
  expect(glance.getByText(standing)).toBeVisible();
  expect(glance.getByText(next)).toBeVisible();
});
