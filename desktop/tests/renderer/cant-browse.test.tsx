// ESO-751: a Self-hosted Atlas whose own Chrome can't start says so on the top bar's line on every
// page, Settings and Home among them, with why, what fixes it and the command to copy; the line
// goes by itself once the engine names its Chrome working again.
import { act, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, settingsTo } from "./open-main-window";

const COMMAND = "sudo apt install -y ./google-chrome-stable_current_amd64.deb";
const LINE = "Atlas can't browse here: AppArmor blocks its Chrome.";
const FIX =
  "This computer's security settings (AppArmor) stop the Chrome Atlas downloads from using its" +
  " sandbox, and Atlas never browses without one. Install Google Chrome with the command Copy" +
  " command copies, then run Atlas's" +
  " install command again.";

function cantBrowse(): FakeEngine {
  const engine = new FakeEngine();
  engine.pages.follows = ["connections", "model", "browser"];
  engine.browserProblem = {
    why: "AppArmor blocks its Chrome",
    fix: FIX,
    command: COMMAND,
  };
  return engine;
}

async function opened(engine: FakeEngine) {
  const copied: string[] = [];
  const page = await openMainWindow({
    engine,
    bridge: {
      clipboard: {
        readText: async () => copied.at(-1) ?? "",
        writeText: async (text) => {
          copied.push(text);
          return true;
        },
      },
    },
  });
  return { ...page, copied };
}

describe("Atlas's Chrome can't start", () => {
  it("Home's top line says Atlas can't browse here and why, with what fixes it", async () => {
    await opened(cantBrowse());

    const line = await screen.findByRole("status", { name: "Atlas's health" });
    expect(line).toHaveTextContent(LINE);
    expect(line).toHaveAttribute("title", `${LINE} ${FIX}`);
  });

  it("Settings shows the same line, and Copy command copies the command to run", async () => {
    const { user, copied } = await opened(cantBrowse());
    await settingsTo(user, "Model");

    const line = await screen.findByRole("status", { name: "Atlas's health" });
    expect(line).toHaveTextContent(LINE);
    await user.click(screen.getByRole("button", { name: "Copy command" }));
    expect(copied).toEqual([COMMAND]);
    expect(
      await screen.findByText("Command copied. Run it in a terminal on this computer."),
    ).toBeInTheDocument();
  });

  it("goes by itself once the engine says its Chrome works again", async () => {
    const engine = cantBrowse();
    const { user } = await opened(engine);
    await railTo(user, "Home");
    await screen.findByText(LINE);

    engine.browserProblem = { why: null, fix: null, command: null };
    act(() => engine.pages.changed(["browser"]));

    await waitFor(() => expect(screen.queryByText(LINE)).toBeNull());
  });

  it("where Atlas's Chrome works, nothing is said of it", async () => {
    const engine = new FakeEngine();
    await openMainWindow({ engine });
    await screen.findByRole("navigation", { name: "Atlas" });

    expect(screen.queryByText(/can't browse/)).toBeNull();
  });
});
