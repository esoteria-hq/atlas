// Launch-3: self-hosted Atlas hides cloud-computer-only connectors, internal unavailable research
// tiles, and Vault cloud secrets.
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeComputer } from "./fake-grants";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

it("hides Browsing through this Mac, unavailable RSS feeds, internal research tiles, and cloud Secrets on self-hosted", async () => {
  const engine = new FakeEngine();
  engine.handlers["research.sources"] = (_params, { answer }) =>
    answer({
      sources: [
        {
          id: "hacker_news",
          name: "Hacker News",
          enabled: false,
          available: true,
          description: "Public stories.",
          problem: null,
        },
        {
          id: "reddit",
          name: "Reddit",
          enabled: false,
          available: false,
          description: "Needs approval.",
          problem: "Written commercial approval is pending.",
        },
        {
          id: "grok",
          name: "Grok research",
          enabled: false,
          available: false,
          description: "Unavailable.",
          problem: "No provider-enforced bound.",
        },
      ],
    });
  const computer = new FakeComputer();
  computer.macRoute = false;

  const { user } = await openMainWindow({
    engine,
    computer,
    server: { serverUrl: "http://127.0.0.1:8700", token: "tok", selfHosted: true },
  });

  await railTo(user, /^Connectors/);
  await screen.findByRole("heading", { level: 1, name: "Plugins" });
  expect(await screen.findByText("Hacker News")).toBeInTheDocument();
  expect(screen.queryByText("Browsing through this Mac")).toBeNull();
  expect(screen.queryByText("RSS and Atom feeds")).toBeNull();
  expect(screen.queryByText("Reddit")).toBeNull();
  expect(screen.queryByText("Grok research")).toBeNull();

  await railTo(user, "Settings");
  const nav = await screen.findByRole("navigation", { name: "Settings" });
  await user.click(within(nav).getByRole("button", { name: "Privacy and vault" }));
  await screen.findByRole("heading", { level: 3, name: "Vault" });
  expect(screen.queryByText(/cloud computer's scripts/i)).toBeNull();
});
