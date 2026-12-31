// Settings › Rules' Stop everything with its global banner, and Settings › Spending's two limits.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, settingsTo } from "./open-main-window";

const SPENT = { hourly_spent_usd: 0.5, hourly_cap_usd: 2, daily_spent_usd: 4, daily_cap_usd: 10 };

async function openPart(part: string, spent: Partial<typeof SPENT> = {}) {
  const engine = new FakeEngine();
  engine.safety.state = { ...engine.safety.state, ...SPENT, ...spent };
  const page = await openMainWindow({ engine });
  const section = await settingsTo(page.user, part);
  const saved = () =>
    engine.requests
      .filter((request) => request.method === "safety.set_spend_caps")
      .map((request) => request.params);
  return { ...page, engine, section, saved };
}

describe("Settings › Rules › Stop everything", () => {
  it("engages emergency stop with a reason, shows the global banner across pages, and resumes from the banner", async () => {
    const { user, engine, section } = await openPart("Stop everything");

    expect(await within(section).findByText("Stop everything")).toBeInTheDocument();
    expect(within(section).queryByText("Everything is stopped")).toBeNull();
    expect(screen.queryByRole("status", { name: "Emergency stop" })).not.toBeInTheDocument();

    await user.click(within(section).getByRole("button", { name: "Add a reason" }));
    await user.type(
      within(section).getByLabelText("Why you're stopping"),
      "Investigating runaway routine",
    );
    await user.click(within(section).getByRole("button", { name: "Stop everything" }));

    expect(await within(section).findByText("Everything is stopped")).toBeInTheDocument();
    expect(
      engine.requests.some(
        (req) =>
          req.method === "safety.emergency_stop" &&
          (req.params as { reason?: string }).reason === "Investigating runaway routine",
      ),
    ).toBe(true);

    await railTo(user, "Home");
    const banner = await screen.findByRole("status", { name: "Emergency stop" });
    expect(banner).toHaveTextContent("Emergency stop is on.");
    expect(banner).toHaveTextContent("Investigating runaway routine");

    await user.click(within(banner).getByRole("button", { name: "Resume Atlas" }));
    await waitFor(() =>
      expect(screen.queryByRole("status", { name: "Emergency stop" })).not.toBeInTheDocument(),
    );
    expect(engine.requests.some((req) => req.method === "safety.emergency_resume")).toBe(true);
  });
});

describe("Settings › Spending", () => {
  it("says what is spent beside each limit, and names no limit once a line", async () => {
    const { section } = await openPart("Spending limit", { daily_cap_usd: null as never });

    expect(await within(section).findByText("$0.50 spent")).toBeInTheDocument();
    expect(within(section).getByText("$4.00 spent")).toBeInTheDocument();
    expect(within(section).getByRole("slider", { name: "Hourly limit" })).toHaveAttribute(
      "aria-valuetext",
      "$2.00",
    );
    expect(within(section).getByLabelText("Hourly limit in dollars")).toHaveValue("$2.00");
    expect(within(section).getByRole("slider", { name: "Daily limit" })).toHaveAttribute(
      "aria-valuetext",
      "No limit",
    );
    expect(within(section).getByLabelText("Daily limit in dollars")).toHaveValue("");
    expect(section).not.toHaveTextContent(/no limit/i);
  });

  it("keeps a typed limit on Enter, clears one left empty, and refuses a bad amount", async () => {
    const { user, section, saved } = await openPart("Spending limit");
    const hourly = await within(section).findByLabelText("Hourly limit in dollars");
    const daily = within(section).getByLabelText("Daily limit in dollars");

    await user.clear(hourly);
    await user.type(hourly, "0{Enter}");
    expect(within(section).getByRole("alert")).toHaveTextContent(
      "The hourly limit must be greater than $0",
    );
    await user.clear(hourly);
    await user.type(hourly, "10001{Enter}");
    expect(within(section).getByRole("alert")).toHaveTextContent("cannot exceed $10,000.");
    expect(saved()).toEqual([]);

    await user.clear(hourly);
    await user.type(hourly, "3.50{Enter}");
    await waitFor(() =>
      expect(saved()).toEqual(
        [{ hourly_cap_usd: 3.5, daily_cap_usd: 10 }].map(expect.objectContaining),
      ),
    );
    await waitFor(() => expect(hourly).toHaveValue("$3.50"));

    await user.clear(daily);
    await user.tab();
    await waitFor(() => expect(saved()).toHaveLength(2));
    expect(saved()[1]).toMatchObject({ hourly_cap_usd: 3.5, daily_cap_usd: null });
    expect(within(section).queryByRole("alert")).toBeNull();
  });

  it("pulls a bar to a limit, sent once as the hand lets go, and to the end for none", async () => {
    const { section, saved } = await openPart("Spending limit");
    const bar = await within(section).findByRole("slider", { name: "Hourly limit" });

    fireEvent.change(bar, { target: { value: "4" } });
    fireEvent.change(bar, { target: { value: "6" } });
    expect(within(section).getByLabelText("Hourly limit in dollars")).toHaveValue("$10.00");
    expect(saved()).toEqual([]);
    fireEvent.pointerUp(bar);
    await waitFor(() => expect(saved()).toHaveLength(1));
    expect(saved()[0]).toMatchObject({ hourly_cap_usd: 10, daily_cap_usd: 10 });

    fireEvent.change(bar, { target: { value: bar.getAttribute("max") } });
    fireEvent.pointerUp(bar);
    await waitFor(() => expect(saved()).toHaveLength(2));
    expect(saved()[1]).toMatchObject({ hourly_cap_usd: null, daily_cap_usd: 10 });
  });

  it("sends a limit set while another is on its way, after it and with both", async () => {
    const { engine, section, saved } = await openPart("Spending limit");
    const save = engine.handlers["safety.set_spend_caps"];
    const land: (() => void)[] = [];
    engine.handlers["safety.set_spend_caps"] = (params, exchange) => {
      land.push(() => save(params, exchange));
    };
    const hourly = await within(section).findByRole("slider", { name: "Hourly limit" });
    const daily = within(section).getByRole("slider", { name: "Daily limit" });

    fireEvent.change(hourly, { target: { value: "5" } });
    fireEvent.pointerUp(hourly);
    fireEvent.change(daily, { target: { value: "5" } });
    fireEvent.pointerUp(daily);
    await waitFor(() => expect(land).toHaveLength(1));
    expect(saved()).toHaveLength(1);

    land[0]?.();
    await waitFor(() => expect(saved()).toHaveLength(2));
    expect(saved()[1]).toMatchObject({ hourly_cap_usd: 8, daily_cap_usd: 30 });
    land[1]?.();
    await waitFor(() =>
      expect(within(section).getByLabelText("Daily limit in dollars")).toHaveValue("$30.00"),
    );
  });
});
