// Settings › Safety & spend and the global emergency-stop banner.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

async function openSafety(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Settings");
  await screen.findByRole("heading", { level: 1, name: "Settings" });
  const nav = screen.getByRole("navigation", { name: "Settings" });
  await page.user.click(within(nav).getByRole("button", { name: "Safety & spend" }));
  const section = await screen.findByRole("region", { name: "Safety & spend" });
  return { ...page, engine, section };
}

describe("Settings › Safety & spend", () => {
  it("engages emergency stop with a reason, shows the global banner across pages, and resumes from the banner", async () => {
    const engine = new FakeEngine();
    engine.safety.state = {
      ...engine.safety.state,
      hourly_spent_usd: 0.84,
      hourly_cap_usd: 2,
      daily_spent_usd: 3.4,
      daily_cap_usd: 10,
    };
    const { user, section } = await openSafety(engine);

    expect(within(section).getByText("Running")).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "Emergency stop" })).not.toBeInTheDocument();

    const reasonInput = within(section).getByLabelText("Emergency stop reason");
    await user.type(reasonInput, "Investigating runaway routine");
    await user.click(within(section).getByRole("button", { name: "Emergency stop" }));

    await waitFor(() => expect(within(section).getByText("Stopped")).toBeInTheDocument());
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

  it("saves and clears rolling hourly and daily USD spend caps and validates bad inputs", async () => {
    const engine = new FakeEngine();
    engine.safety.state = {
      ...engine.safety.state,
      hourly_spent_usd: 0.5,
      hourly_cap_usd: 2,
      daily_spent_usd: 4,
      daily_cap_usd: 10,
    };
    const { user, section } = await openSafety(engine);

    expect(within(section).getByText("$0.50 / $2.00")).toBeInTheDocument();
    expect(within(section).getByText("$4.00 / $10.00")).toBeInTheDocument();
    expect(
      within(section).getByText("$1.50 remaining this hour · $6.00 remaining today"),
    ).toBeInTheDocument();

    const hourly = within(section).getByLabelText("Hourly cap USD");
    const daily = within(section).getByLabelText("Daily cap USD");

    await user.clear(hourly);
    await user.type(hourly, "0");
    await user.click(within(section).getByRole("button", { name: "Save caps" }));
    expect(within(section).getByRole("alert")).toHaveTextContent(
      "Hourly cap must be greater than $0",
    );
    expect(engine.requests.some((req) => req.method === "safety.set_spend_caps")).toBe(false);

    await user.clear(hourly);
    await user.type(hourly, "3.50");
    await user.clear(daily);
    await user.click(within(section).getByRole("button", { name: "Save caps" }));

    await waitFor(() => expect(within(section).getByText("$0.50 / $3.50")).toBeInTheDocument());
    expect(within(section).getByText("$4.00 (no cap)")).toBeInTheDocument();
    expect(
      within(section).getByText("$3.00 remaining this hour · No daily limit"),
    ).toBeInTheDocument();
    const call = engine.requests.find((req) => req.method === "safety.set_spend_caps");
    expect(call?.params).toMatchObject({ hourly_cap_usd: 3.5, daily_cap_usd: null });
  });
});
