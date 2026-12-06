// The morning brief's switch and time on Routines: on the Morning brief's own row under Atlas's
// own, saved as the brief's settings, else a small group at the top; the row says when the brief
// can't run, when its settings couldn't be read (with Try again) and when changing it waits.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeRoutines } from "./fake-routines";
import { statuses } from "./open-main-window";
import { goOffline, MARKET, NOW, openRoutines, routine } from "./routines-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

/** The Morning brief's row under Atlas's own. */
async function briefRow(): Promise<HTMLElement> {
  const own = await screen.findByRole("region", { name: "Atlas's own" });
  const row = within(own).getByRole("button", { name: "Morning brief" }).closest("li");
  if (!row) throw new Error("the Morning brief has no row");
  return row;
}

/** What the row shows, not its line for a screen reader, which repeats it hidden. */
const SHOWN = { ignore: "[hidden], script, style" };

const BRIEF = routine({ id: "brief:morning", name: "Morning brief", builtIn: true });

describe("the morning brief on Routines", () => {
  it("its switch and time sit on its own row under Atlas's own, and save", async () => {
    const engine = new FakeEngine();
    const brief = routine({ id: "brief:morning", name: "Morning brief", builtIn: true });
    const { user } = await openRoutines(new FakeRoutines([MARKET, brief]), {}, engine);
    const own = await screen.findByRole("region", { name: "Atlas's own" });
    const row = within(own).getByRole("button", { name: "Morning brief" }).closest("li");
    if (!row) throw new Error("the Morning brief has no row");
    const on = await within(row).findByRole("switch", { name: "Morning brief" });
    expect(on).toBeChecked();
    const time = within(row).getByLabelText("Morning brief time");
    expect(time).toHaveValue("06:00");
    expect(time).toHaveDisplayValue("6 am");
    expect(time).toHaveAttribute("title", "Kolkata time");

    await user.click(on);
    await waitFor(() =>
      expect(statuses()).toContain("The morning brief is off. Atlas waits until you open it."),
    );
    expect(engine.morningBrief).toBe(false);
    expect(within(row).getByRole("switch", { name: "Morning brief" })).not.toBeChecked();

    fireEvent.change(time, { target: { value: "07:30" } });
    await user.click(within(row).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(statuses()).toContain("Morning brief time saved."));
    expect(engine.morningTime).toBe("07:30");
  });

  it("a saved time between quarter hours stays a choice after another is picked", async () => {
    const engine = new FakeEngine();
    engine.morningTime = "06:10";
    const { user } = await openRoutines(new FakeRoutines([MARKET, BRIEF]), {}, engine);
    const row = await briefRow();
    const time = await within(row).findByLabelText("Morning brief time");
    expect(time).toHaveDisplayValue("6:10 am");

    await user.selectOptions(time, "7 am");
    expect(time).toHaveValue("07:00");
    expect(within(row).getByRole("button", { name: "Save" })).toBeVisible();

    await user.selectOptions(time, "6:10 am");
    expect(time).toHaveValue("06:10");
    expect(within(row).queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
  });

  it("with no Morning brief row to stand beside, its switch is a small group at the top", async () => {
    const engine = new FakeEngine();
    const { user } = await openRoutines(new FakeRoutines([MARKET]), {}, engine);
    const group = await screen.findByRole("region", { name: "Morning brief" });
    expect(
      group.compareDocumentPosition(screen.getByRole("region", { name: "Your routines" })) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    await user.click(within(group).getByRole("switch", { name: "Morning brief" }));
    await waitFor(() => expect(engine.morningBrief).toBe(false));
  });

  it("says on its row that it needs the user's time zone before it can run", async () => {
    const engine = new FakeEngine();
    engine.handlers["brief.settings"] = (_, { answer }) =>
      answer({
        morning: true,
        pre: true,
        post: true,
        morning_time: "06:00",
        timezone: null,
        pre_lead: "day_before",
        pre_meetings: "all",
        post_meetings: "all",
      });
    await openRoutines(new FakeRoutines([MARKET, BRIEF]), {}, engine);
    const row = await briefRow();
    expect(
      await within(row).findByText(
        "Atlas needs your time zone before the morning brief can run.",
        SHOWN,
      ),
    ).toBeVisible();
  });

  it("a settings read that failed says so on its row, and Try again reads them again", async () => {
    const engine = new FakeEngine();
    const read = engine.handlers["brief.settings"];
    engine.handlers["brief.settings"] = (_, { refuse }) =>
      refuse({ code: -32603, message: "broken" });
    const { user } = await openRoutines(new FakeRoutines([MARKET, BRIEF]), {}, engine);
    const row = await briefRow();
    expect(
      await within(row).findByText("Atlas couldn't read the morning brief's settings.", SHOWN),
    ).toBeVisible();
    expect(within(row).queryByRole("switch", { name: "Morning brief" })).toBeNull();

    engine.handlers["brief.settings"] = read;
    await user.click(within(row).getByRole("button", { name: "Try again" }));
    expect(await within(row).findByRole("switch", { name: "Morning brief" })).toBeChecked();
    expect(
      within(row).queryByText("Atlas couldn't read the morning brief's settings.", SHOWN),
    ).toBeNull();
  });

  it("while Atlas hasn't answered, its row says changing it waits", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(NOW);
    const engine = new FakeEngine();
    await openRoutines(new FakeRoutines([MARKET, BRIEF]), {}, engine);
    const row = await briefRow();
    await within(row).findByRole("switch", { name: "Morning brief" });
    await goOffline(engine);
    expect(
      await within(row).findByText(
        "Atlas hasn't answered yet. Changing the morning brief waits until it's back.",
        SHOWN,
      ),
    ).toBeVisible();
    expect(within(row).getByRole("switch", { name: "Morning brief" })).toBeDisabled();
  });
});
