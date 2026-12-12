// Native quit events must preserve drafts and never start an installer during OS shutdown.
import { describe, expect, it, vi } from "vitest";
import { SaveNotAnswered } from "../../src/main/drafts";
import { coordinateQuit } from "../../src/main/update-quit";

function setup({
  heldBack = false,
  phase = "ready",
  installable = phase === "ready",
}: {
  heldBack?: boolean;
  phase?: "ready" | "idle" | "waiting";
  installable?: boolean;
} = {}) {
  const install = vi.fn(async () => null as string | null);
  const save = vi.fn(async () => undefined);
  const quit = vi.fn();
  const show = vi.fn();
  const gate = coordinateQuit({
    state: () => ({ phase }),
    installable: () => installable,
    install,
    save,
    quit,
    show,
    busy: () => false,
    heldBack: () => heldBack,
    resetQuitting: () => undefined,
    fail: () => undefined,
  });
  return { gate, install, save, quit, show };
}

describe("Quit Atlas", () => {
  it("installs a ready update without reopening Atlas", async () => {
    const { gate, install } = setup();
    const event = { preventDefault: vi.fn() };
    await gate.beforeQuit(event);
    expect(event.preventDefault).toHaveBeenCalledOnce();
    expect(install).toHaveBeenCalledWith(false);
  });
  it("saves drafts and quits when the update can't go now", async () => {
    const { gate, install, save, quit } = setup({ installable: false });
    await gate.beforeQuit({ preventDefault: () => undefined });
    expect(install).not.toHaveBeenCalled();
    expect(save).toHaveBeenCalledOnce();
    expect(quit).toHaveBeenCalledOnce();
  });
  it("quits without installing a ready update of a version that couldn't start here", async () => {
    const { gate, install, save, quit } = setup({ heldBack: true });
    await gate.beforeQuit({ preventDefault: () => undefined });
    expect(install).not.toHaveBeenCalled();
    expect(save).toHaveBeenCalledOnce();
    expect(quit).toHaveBeenCalledOnce();
  });
  it("lets OS shutdown proceed without handing an update to the installer", async () => {
    const { gate, install, quit } = setup();
    gate.shutdown();
    const event = { preventDefault: vi.fn() };
    await gate.beforeQuit(event);
    expect(event.preventDefault).not.toHaveBeenCalled();
    expect(install).not.toHaveBeenCalled();
    expect(quit).not.toHaveBeenCalled();
  });
  it("keeps the app open when installation preparation fails", async () => {
    const { gate, install, quit, show } = setup();
    install.mockResolvedValue("The signature was refused.");
    await gate.beforeQuit({ preventDefault: () => undefined });
    expect(quit).not.toHaveBeenCalled();
    expect(show).toHaveBeenCalledOnce();
  });
  it("quits when the window doesn't answer the ask to save: a hung page can't save more", async () => {
    const { gate, save, quit, show } = setup({ phase: "idle" });
    save.mockRejectedValue(new SaveNotAnswered("Drafts have not finished saving."));
    await gate.beforeQuit({ preventDefault: () => undefined });
    expect(quit).toHaveBeenCalledOnce();
    expect(show).not.toHaveBeenCalled();
  });
  it("stays open when a working window couldn't save a draft, so nothing it holds is lost", async () => {
    const { gate, save, quit, show } = setup({ phase: "idle" });
    save.mockRejectedValue(new Error("The disk is full."));
    await gate.beforeQuit({ preventDefault: () => undefined });
    expect(quit).not.toHaveBeenCalled();
    expect(show).toHaveBeenCalledOnce();
  });
  it("saves drafts then quits without installing while Compose is active", async () => {
    const events: string[] = [];
    const gate = coordinateQuit({
      state: () => ({ phase: "ready" }),
      installable: () => true,
      busy: () => true,
      heldBack: () => false,
      install: async () => {
        events.push("install");
        return null;
      },
      save: async () => {
        events.push("saved");
      },
      quit: () => {
        events.push("quit");
      },
      show: () => undefined,
      fail: () => undefined,
      resetQuitting: () => undefined,
    });
    await gate.beforeQuit({ preventDefault: () => undefined });
    expect(events).toEqual(["saved", "quit"]);
  });
  it("quits on the next Quit after an update that never restarted", async () => {
    let phase: "ready" | "installing" | "failed" = "ready";
    const quit = vi.fn();
    const save = vi.fn(async () => undefined);
    const gate = coordinateQuit({
      state: () => ({ phase }),
      installable: () => phase === "ready",
      busy: () => false,
      heldBack: () => false,
      install: async () => {
        phase = "installing";
        return null;
      },
      save,
      quit,
      show: () => undefined,
      fail: () => undefined,
      resetQuitting: () => undefined,
    });
    await gate.beforeQuit({ preventDefault: () => undefined });
    expect(quit).not.toHaveBeenCalled();

    phase = "failed";
    const event = { preventDefault: vi.fn() };
    await gate.beforeQuit(event);

    expect(save).toHaveBeenCalledOnce();
    expect(quit).toHaveBeenCalledOnce();
  });
  it("saves drafts and quits without installing while an explicit update is waiting on active work", async () => {
    const { gate, install, save, quit } = setup({ phase: "waiting", installable: false });
    await gate.beforeQuit({ preventDefault: () => undefined });
    expect(install).not.toHaveBeenCalled();
    expect(save).toHaveBeenCalledOnce();
    expect(quit).toHaveBeenCalledOnce();
  });
});
