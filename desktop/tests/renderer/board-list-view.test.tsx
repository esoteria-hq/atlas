// The list view (FIX-SPEC-AREAS 6, A-R13, A-R14) over the engine's reads (`prospect_list.list`'s
// list, `prospect_list.rows`): its head and waiting card, how full each column Atlas fills is, the
// column being filled, each row's signal and its age, no key that buys, sends or writes to a CRM,
// and its rows while they are read and when their read fails.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { ProspectListView } from "../../src/contract/generated";
import { ListOpened } from "../../src/renderer/app/work/board";
import { agoOf } from "../../src/renderer/lib/time";
import { draw, fakeEngineReads, must, NOW, REVOPS, REVOPS_ROWS } from "./board-fixtures";

const answering = () =>
  fakeEngineReads({ "prospect_list.rows": () => ({ rows: REVOPS_ROWS, total: 3 }) });

function drawView({
  list = REVOPS,
  engine = answering().engine,
  onWaiting = () => {},
  onClose = () => {},
}: {
  list?: ProspectListView;
  engine?: ReturnType<typeof fakeEngineReads>["engine"];
  onWaiting?: (id: string) => void;
  onClose?: () => void;
} = {}) {
  return draw(<ListOpened list={list} now={NOW} onClose={onClose} onWaiting={onWaiting} />, {
    engine,
  });
}

const sheet = () => screen.findByRole("table", { name: "RevOps heads" });

describe("the list view", () => {
  it("says its name, its rows and that a card waits, whose words open it", async () => {
    const user = userEvent.setup();
    const opened: string[] = [];
    drawView({ onWaiting: (id) => opened.push(id) });
    expect(screen.getByRole("heading", { name: "RevOps heads" })).toBeVisible();
    expect(screen.getByText("3 rows")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Waiting on your yes" }));
    expect(opened).toEqual(["card-research"]);
  });

  it("closes with its ×", async () => {
    const user = userEvent.setup();
    let closed = 0;
    drawView({ onClose: () => closed++ });
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(closed).toBe(1);
  });

  it("draws each row as the engine reads it, numbered 1 to N past a row the list dropped", async () => {
    const reads = answering();
    drawView({ engine: reads.engine });
    const rows = within(await sheet())
      .getAllByRole("row")
      .slice(1);
    // The engine's rows are 1, 2 and 4: its third was dropped, and the sheet skips no number.
    expect(rows.map((row) => within(row).getByRole("rowheader").textContent)).toEqual([
      "1",
      "2",
      "3",
    ]);
    expect(rows[1]).toHaveTextContent("Tom OkaforGlobextom@globex.example");
    expect(reads.asked).toEqual(["prospect_list.rows"]);
  });

  it("says how full each column Atlas fills is, and nothing of a column it doesn't", async () => {
    const { container } = drawView();
    await sheet();
    expect(must(container.querySelector("[data-column=signal]"))).toHaveTextContent(
      "Signal1 of 3 filled",
    );
    expect(must(container.querySelector("[data-column=company]"))).toHaveTextContent(/^Company$/);
  });

  it("marks the one column being filled `Filling in` with a plum line, never a light", async () => {
    const { container } = drawView();
    await sheet();
    const email = must(container.querySelector("[data-column=email]"));
    expect(email).toHaveTextContent("Work emailFilling in");
    expect(email).toHaveAttribute("data-working");
    expect(email).toHaveClass("shadow-[inset_0_-2px_0_var(--color-work)]");
    expect(container.querySelectorAll("[data-working]")).toHaveLength(1);
    expect(container.querySelectorAll(".dotlight")).toHaveLength(0);
  });

  it("shows each row's signal with its age, and an answer with no time without one", async () => {
    const reads = fakeEngineReads({
      "prospect_list.rows": () => ({
        rows: [
          REVOPS_ROWS[0],
          { ...REVOPS_ROWS[1], signal: { question: "Q", answer: "No", why: "", at: null } },
        ],
        total: 2,
      }),
    });
    const { container } = drawView({ engine: reads.engine });
    await sheet();
    const signals = [...container.querySelectorAll("[data-signal]")].map((s) => s.textContent);
    expect(signals).toEqual([`Yes, two SDR roles ${agoOf(NOW - 3_600_000, new Date(NOW))}`, "No"]);
    expect(container.querySelector("[data-signal]")).toHaveAttribute(
      "title",
      "Is the company hiring for sales?",
    );
  });

  it("has no key that buys, sends or writes to a CRM", async () => {
    drawView();
    await sheet();
    const keys = screen
      .getAllByRole("button")
      .map((b) => b.getAttribute("aria-label") ?? b.textContent);
    expect(keys).toEqual(["Waiting on your yes", "Close"]);
    for (const word of [/buy/i, /send/i, /crm/i, /enrich/i, /clay/i, /apollo/i])
      expect(document.body.textContent).not.toMatch(word);
  });

  it("draws no sheet until its rows are read", () => {
    const held = fakeEngineReads({ "prospect_list.rows": () => new Promise(() => {}) });
    drawView({ engine: held.engine });
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByRole("heading", { name: "RevOps heads" })).toBeVisible();
  });

  it("says it couldn't read the rows, and Try again reads them again", async () => {
    const user = userEvent.setup();
    let fail = true;
    const reads = fakeEngineReads({
      "prospect_list.rows": () => {
        if (fail) throw new Error("Atlas is busy");
        return { rows: REVOPS_ROWS, total: 3 };
      },
    });
    drawView({ engine: reads.engine });
    expect(
      await screen.findByText("Atlas couldn't read this list's rows. Nothing was changed."),
    ).toBeVisible();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.getByRole("table")).toBeVisible());
    expect(reads.asked).toEqual(["prospect_list.rows", "prospect_list.rows"]);
  });
});
