// Windows' Hidden attribute for a vault ask.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const powershell = vi.hoisted(() => ({
  prints: "",
  calls: [] as { file: string; args: string[]; options: Record<string, unknown> }[],
}));

vi.mock("node:child_process", () => ({
  execFile: (
    file: string,
    args: string[],
    options: Record<string, unknown>,
    done: (error: Error | null, result: { stdout: string }) => void,
  ) => {
    powershell.calls.push({ file, args, options });
    done(null, { stdout: powershell.prints });
  },
}));

const { hiddenAttributes } = await import("../../src/main/obsidian/hidden");
const { DeviceRefused } = await import("../../src/main/device/asks");

const platform = process.platform;
beforeEach(() => Object.defineProperty(process, "platform", { value: "win32" }));
afterEach(() => Object.defineProperty(process, "platform", { value: platform }));

const VAULT = "C:\\Users\\priya\\Vault";

describe("a vault ask's Hidden check on Windows", () => {
  it("finds a note PowerShell names among its folder's hidden children", async () => {
    powershell.prints = JSON.stringify({ hidden: false, children: ["Secret.md"] });

    expect(await hiddenAttributes([VAULT, `${VAULT}/secret.md`])).toBe(true);
    expect(await hiddenAttributes([VAULT, `${VAULT}/plan.md`])).toBe(false);
  });

  it.each([
    ["not JSON", "Access is denied."],
    ["null", "null"],
    ["hidden that isn't true or false", JSON.stringify({ hidden: "False", children: [] })],
    ["children that aren't a list", JSON.stringify({ hidden: false, children: "Secret.md" })],
    ["a child that isn't a name", JSON.stringify({ hidden: false, children: [5] })],
  ])("an answer in another shape refuses the ask: %s", async (_, printed) => {
    powershell.prints = printed;

    await expect(hiddenAttributes([VAULT, `${VAULT}/plan.md`])).rejects.toBeInstanceOf(
      DeviceRefused,
    );
  });

  it("gives cold PowerShell at least 45 s and avoids utility cmdlets that trigger module autoloading", async () => {
    powershell.prints = JSON.stringify({ hidden: false, children: [] });
    powershell.calls.length = 0;

    await hiddenAttributes([VAULT, `${VAULT}/plan.md`]);

    const call = powershell.calls.at(-1);
    if (!call) throw new Error("expected PowerShell to be invoked");
    const { args, options } = call;
    expect(options.windowsHide).toBe(true);
    expect(Number(options.timeout)).toBeGreaterThanOrEqual(45_000);

    const encodedAt = args.indexOf("-EncodedCommand");
    expect(encodedAt).toBeGreaterThanOrEqual(0);
    const script = Buffer.from(args[encodedAt + 1] ?? "", "base64").toString("utf16le");
    expect(script).toContain("[Console]::OutputEncoding = [Text.UTF8Encoding]::new()");
    expect(script).toContain("[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String(");
    expect(script).not.toContain("ConvertTo-Json");
    expect(script).not.toContain("Where-Object");
    expect(script).not.toContain("ForEach-Object");
    expect(script).not.toContain("Write-Output");
    expect(script).toContain(String.raw`$sb.Append('\\')`);
    expect(script).toContain(String.raw`$sb.Append('\"')`);
    expect(script).toContain(String.raw`$sb.Append('\u' + $code.ToString('x4'))`);
  });
});
