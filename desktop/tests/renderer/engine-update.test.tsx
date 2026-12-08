// Updating the Self-hosted Atlas after the Mac app updated
// (docs/adr/2026-12-01-an-updated-mac-app-updates-the-self-hosted-atlas-it-runs-on.md).
import { act, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ServerConnection } from "../../src/preload/bridge";
import type { EngineUpdate } from "../../src/shared/self-hosting";
import { eventually } from "./eventually";
import { FakeSelfHosting } from "./fake-self-hosting";
import { openMainWindow } from "./open-main-window";

const SELF_HOSTED: ServerConnection = {
  serverUrl: "http://127.0.0.1:8700",
  token: "engine-token",
  selfHosted: true,
};

async function openOnThisMac(fake = new FakeSelfHosting()) {
  const page = await openMainWindow({
    server: SELF_HOSTED,
    platform: "darwin",
    bridge: { selfHosting: fake.bridge },
  });
  await screen.findByRole("navigation", { name: "Atlas" });
  return { ...page, fake };
}

const tell = (fake: FakeSelfHosting, state: EngineUpdate) =>
  act(async () => {
    fake.updates(state);
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

const updating = () => screen.queryByRole("alertdialog", { name: "Updating Atlas on this Mac" });
const held = () => screen.getByRole("alertdialog", { name: "Updating Atlas on this Mac" });
const checklist = () =>
  within(screen.getByRole("list", { name: "Updating" }))
    .getAllByRole("listitem")
    .map(
      (item) => `${item.getAttribute("aria-current") === "step" ? "> " : ""}${item.textContent}`,
    );

describe("updating Atlas on this Mac after the app updated", () => {
  it("nothing to update, or waiting for work on this Mac to end: the window shows as it is", async () => {
    const { fake } = await openOnThisMac();
    expect(updating()).toBeNull();
    await tell(fake, { phase: "waiting", to: "0.1.10" });
    expect(updating()).toBeNull();
    expect(screen.getByRole("navigation", { name: "Atlas" })).toBeVisible();
  });

  it("holds the window under the checklist as the installer goes, then lets it go on", async () => {
    const { fake } = await openOnThisMac();
    await tell(fake, { phase: "running", to: "0.1.10", step: null });

    const box = updating();
    expect(box).not.toBeNull();
    expect(box).toHaveTextContent("Atlas updated to 0.1.10, so Atlas on this Mac is updating too.");
    expect(box).toHaveTextContent("Your chats, data and keys stay as they are.");
    expect(checklist()[0]).toBe("> Getting what Atlas runs on");

    await tell(fake, { phase: "running", to: "0.1.10", step: "code" });
    expect(checklist()).toEqual([
      "Getting what Atlas runs on, done",
      "> Getting Atlas",
      "Starting Atlas",
      "Keeping it running when your Mac starts",
    ]);
    await tell(fake, { phase: "running", to: "0.1.10", step: "service" });
    expect(checklist()[3]).toBe("> Keeping it running when your Mac starts");

    await tell(fake, { phase: "none" });
    await eventually(() => expect(updating()).toBeNull());
    expect(screen.getByRole("navigation", { name: "Atlas" })).toBeVisible();
  });

  it("a failure says, in plain words, that Atlas stays on the version from before, with Try again", async () => {
    const { fake, user } = await openOnThisMac();
    await tell(fake, { phase: "failed", to: "0.1.10", code: 6 });

    const box = held();
    expect(within(box).getByRole("alert")).toHaveTextContent(
      "Atlas on this Mac couldn't download its update, so it stays on the version from before. Check you're online, then Try again.",
    );
    await user.click(within(box).getByRole("button", { name: "Try again" }));
    expect(fake.updatesAgain).toBe(1);
  });

  it("an engine that didn't start again says so: there is no version from before to stay on", async () => {
    const { fake } = await openOnThisMac();
    await tell(fake, { phase: "failed", to: "0.1.10", code: 8 });
    expect(within(held()).getByRole("alert")).toHaveTextContent(
      "Atlas on this Mac didn't start again during its update, so it isn't running. Try again.",
    );
  });

  it("an app that doesn't say its build says the update can't run and how to get one that can", async () => {
    const { fake } = await openOnThisMac();
    await tell(fake, { phase: "failed", to: "0.1.10", code: null, unstamped: true });
    expect(within(held()).getByRole("alert")).toHaveTextContent(
      "This copy of the Atlas app doesn't say which version of Atlas it was built with, so Atlas on this Mac stays on the version from before. Download the Atlas app again to update it.",
    );
  });

  it("Not now goes on with the Atlas from before", async () => {
    const { fake, user } = await openOnThisMac();
    await tell(fake, { phase: "failed", to: "0.1.10", code: null });
    expect(within(held()).getByRole("alert")).toHaveTextContent(
      "Atlas on this Mac couldn't update, so it stays on the version from before. Try again.",
    );
    await user.click(within(held()).getByRole("button", { name: "Not now" }));
    expect(fake.updatesPutOff).toBe(1);
    await eventually(() => expect(updating()).toBeNull());
  });

  it("opened while an update runs, the window shows it at once", async () => {
    const fake = new FakeSelfHosting();
    fake.updates({ phase: "running", to: "0.1.10", step: "packages" });
    await openOnThisMac(fake);
    await eventually(() => expect(checklist()[1]).toBe("> Getting Atlas"));
  });
});

describe("updating Atlas on Linux", () => {
  it("says this computer: the hold, its checklist and a failure", async () => {
    const fake = new FakeSelfHosting();
    await openMainWindow({
      server: SELF_HOSTED,
      platform: "linux",
      bridge: { selfHosting: fake.bridge },
    });
    await screen.findByRole("navigation", { name: "Atlas" });
    await tell(fake, { phase: "running", to: "0.1.10", step: "service" });

    const box = screen.getByRole("alertdialog", { name: "Updating Atlas on this computer" });
    expect(box).toHaveTextContent(
      "Atlas updated to 0.1.10, so Atlas on this computer is updating too.",
    );
    expect(checklist()[3]).toBe("> Keeping it running when your computer starts");
    await tell(fake, { phase: "failed", to: "0.1.10", code: 6 });
    expect(within(box).getByRole("alert")).toHaveTextContent(
      "Atlas on this computer couldn't download its update, so it stays on the version from before. Check you're online, then Try again.",
    );
    expect(box.textContent).not.toMatch(/Mac/);
  });
});
