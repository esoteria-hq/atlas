import { describe, expect, it, vi } from "vitest";
import { carryOutNoticeAct } from "../../src/main/capsule-actions";

vi.mock("electron", () => ({
  app: { isPackaged: false, getAppPath: () => "" },
  shell: { openExternal: vi.fn(async () => undefined) },
}));
vi.mock("../../src/main/windows", () => ({
  showMainPage: vi.fn(),
  showMainWindow: vi.fn(),
}));

describe("capsule notice actions", () => {
  it("routes Allow typing through askGrant('accessibility') so stale TCC entries are cleared before opening System Settings", () => {
    const askAccessibility = vi.fn(async () => "prompt" as const);
    const openExternal = vi.fn(async () => undefined);

    carryOutNoticeAct(
      { label: "Allow typing", does: "typing-settings" },
      { askAccessibility, openExternal },
    );

    expect(askAccessibility).toHaveBeenCalledOnce();
    expect(openExternal).not.toHaveBeenCalled();
  });
});
