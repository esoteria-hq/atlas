import { describe, expect, it } from "vitest";
import { composeBlocked } from "../../src/main/compose/never-look";
import { HelperClient } from "../../src/main/helper/client";
import { Helper } from "../../src/main/helper/commands";
import { FakeHelperChild } from "./fake-helper";

function running() {
  const child = new FakeHelperChild();
  const client = new HelperClient({ spawn: () => child, onKeyEvent: () => undefined });
  client.start();
  return { helper: new Helper(client), child };
}

const field = {
  ok: true,
  app: "Notes",
  bundle_id: "com.apple.Notes",
  has_selection: true,
  target: "field",
};

describe("writing in another app", () => {
  it("keeps only destination and selection presence, and uses single-purpose commands", async () => {
    const { helper, child } = running();
    const seen = helper.captureWriting();
    child.reply({ ...field, title: "Example", url: "https://example.test", selection: "private" });
    await expect(seen).resolves.toEqual({
      app: field.app,
      bundle: field.bundle_id,
      selection: true,
      target: "field",
    });
    const text = "Merci 👋🏾\nשלום";
    const result = helper.writeText("field", text);
    child.reply({ ok: true, receipt: "edit" });
    await expect(result).resolves.toEqual({ kind: "written", receipt: "edit" });
    const undo = helper.undoWriting("edit");
    child.reply({ ok: true, restored: true });
    await expect(undo).resolves.toBe("restored");
    const blocked = composeBlocked();
    expect(child.requests).toEqual([
      { cmd: "capture-writing", blocked },
      { cmd: "write-text", target: "field", text, blocked },
      { cmd: "undo-writing", receipt: "edit", blocked },
    ]);
  });

  it("refuses incomplete, private and blocked destinations", async () => {
    const { helper, child } = running();
    for (const reply of [
      { ok: false, error: "unknown_command" },
      { ...field, bundle_id: "" },
      { ...field, target: "" },
      { ...field, has_selection: "no" },
      { ...field, no_image: "private_window" },
      { ...field, app: "1Password 8" },
      { ...field, bundle_id: "app.zen-browser.zen" },
    ]) {
      const seen = helper.captureWriting();
      child.reply(reply);
      await expect(seen).resolves.toBeNull();
    }
  });

  it("distinguishes refusals from missing proof, with no retries or clipboard fallback", async () => {
    const { helper, child } = running();
    const cases = [
      [{ ok: false, error: "target_changed" }, "changed"],
      [{ ok: false, error: "not_insertable" }, "unavailable"],
      [{ ok: false, error: "accessibility_denied" }, "unavailable"],
      [{ ok: false, error: "unknown_command" }, "unavailable"],
      [{ ok: false, error: "not_confirmed" }, "uncertain"],
      [{ ok: false, error: "helper_timeout" }, "uncertain"],
      [{ ok: false, error: "helper_exited" }, "uncertain"],
      [{ ok: true }, "uncertain"],
      [{ ok: true, receipt: "" }, "uncertain"],
    ] as const;
    for (const [reply, kind] of cases) {
      const write = helper.writeText("field", "Example");
      child.reply(reply);
      await expect(write).resolves.toEqual({ kind });
      const undo = helper.undoWriting("edit");
      child.reply(reply);
      await expect(undo).resolves.toBe(kind === "changed" ? "changed" : "uncertain");
    }
    expect(child.requests.map((r) => r.cmd)).toEqual(
      cases.flatMap(() => ["write-text", "undo-writing"]),
    );
  });
});
