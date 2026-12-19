// Custom `atlas://` deep links: allowlisted targets, cold-launch queuing, second-instance args,
// and protocol registration guards so dev and verify runs never hijack the OS handler.
import { describe, expect, it, vi } from "vitest";
import type { MainWindowPage } from "../../src/preload/bridge";
import {
  ATLAS_SCHEME,
  createDeepLinkHandler,
  deepLinkFromArgv,
  parseDeepLink,
  registerProtocolClient,
} from "../../src/main/deep-link";

describe("parseDeepLink", () => {
  it("resolves allowlisted atlas:// targets", () => {
    expect(ATLAS_SCHEME).toBe("atlas");
    expect(parseDeepLink("atlas://connectors")).toBe("connectors");
    expect(parseDeepLink("atlas://connectors/")).toBe("connectors");
    expect(parseDeepLink("ATLAS://Connectors/")).toBe("connectors");
    expect(parseDeepLink("atlas://home")).toBe("home");
    expect(parseDeepLink("atlas://home/")).toBe("home");
    expect(parseDeepLink("atlas://")).toBe("home");
    expect(parseDeepLink("atlas:///")).toBe("home");
  });

  it("rejects unknown hosts, extra paths, query or hash injection, credentials, and ports", () => {
    expect(parseDeepLink("atlas://settings")).toBeNull();
    expect(parseDeepLink("atlas://connectors?x=1")).toBeNull();
    expect(parseDeepLink("atlas://connectors?")).toBeNull();
    expect(parseDeepLink("atlas://connectors#section")).toBeNull();
    expect(parseDeepLink("atlas://connectors#")).toBeNull();
    expect(parseDeepLink("atlas://connectors/extra")).toBeNull();
    expect(parseDeepLink("atlas://user@connectors")).toBeNull();
    expect(parseDeepLink("atlas://connectors:8080")).toBeNull();
    expect(parseDeepLink("atlas://toString")).toBeNull();
    expect(parseDeepLink("atlas:connectors")).toBeNull();
  });

  it("rejects non-atlas schemes and malformed inputs", () => {
    expect(parseDeepLink("https://example.com")).toBeNull();
    expect(parseDeepLink("http://connectors")).toBeNull();
    expect(parseDeepLink("javascript:alert(1)")).toBeNull();
    expect(parseDeepLink("file:///etc/passwd")).toBeNull();
    expect(parseDeepLink("")).toBeNull();
    expect(parseDeepLink("not a url")).toBeNull();
  });
});

describe("deepLinkFromArgv", () => {
  it("finds an atlas:// argument in Windows and Linux argv arrays", () => {
    expect(deepLinkFromArgv(["Atlas.exe", "--opened-at-login", "atlas://connectors"])).toBe(
      "atlas://connectors",
    );
    expect(deepLinkFromArgv(["/opt/Atlas/atlas", "ATLAS://home"])).toBe("ATLAS://home");
  });

  it("ignores unrelated flags and arguments", () => {
    expect(
      deepLinkFromArgv([
        "Atlas.exe",
        "--atlas-verify",
        "--url=atlas://connectors",
        "https://x.test",
      ]),
    ).toBeNull();
    expect(deepLinkFromArgv([])).toBeNull();
  });
});

describe("createDeepLinkHandler", () => {
  it("queues a cold-launch URL until ready() and flushes it once", () => {
    const opened: MainWindowPage[] = [];
    const show = vi.fn();
    const handler = createDeepLinkHandler({
      open: (page) => opened.push(page),
      show,
    });

    expect(handler.handleArgv(["Atlas.exe", "atlas://connectors"])).toBe(true);
    expect(opened).toEqual([]);
    expect(show).not.toHaveBeenCalled();

    handler.ready();
    expect(opened).toEqual(["connectors"]);
    expect(show).not.toHaveBeenCalled();

    handler.ready();
    expect(opened).toEqual(["connectors"]);
  });

  it("navigates immediately once ready", () => {
    const opened: MainWindowPage[] = [];
    const show = vi.fn();
    const handler = createDeepLinkHandler({
      open: (page) => opened.push(page),
      show,
    });

    handler.ready();
    expect(handler.handleUrl("atlas://connectors")).toBe(true);
    expect(handler.handleUrl("atlas://home")).toBe(true);
    expect(opened).toEqual(["connectors", "home"]);
    expect(show).not.toHaveBeenCalled();
  });

  it("falls back to show() for unknown atlas:// URLs before and after ready", () => {
    const opened: MainWindowPage[] = [];
    const show = vi.fn();
    const handler = createDeepLinkHandler({
      open: (page) => opened.push(page),
      show,
    });

    expect(handler.handleUrl("atlas://settings")).toBe(true);
    expect(show).not.toHaveBeenCalled();

    handler.ready();
    expect(show).toHaveBeenCalledTimes(1);
    expect(opened).toEqual([]);

    expect(handler.handleUrl("atlas://connectors?x=1")).toBe(true);
    expect(show).toHaveBeenCalledTimes(2);
    expect(opened).toEqual([]);
  });

  it("returns false for non-atlas URLs and argv so second-instance falls back to showing the window", () => {
    const opened: MainWindowPage[] = [];
    const show = vi.fn();
    const handler = createDeepLinkHandler({
      open: (page) => opened.push(page),
      show,
    });
    handler.ready();

    expect(handler.handleUrl("https://example.com")).toBe(false);
    expect(handler.handleArgv(["Atlas.exe", "--flag"])).toBe(false);
    expect(opened).toEqual([]);
    expect(show).not.toHaveBeenCalled();
  });
});

describe("registerProtocolClient", () => {
  it("registers the atlas protocol only for packaged non-verify runs without custom ATLAS_HOME", () => {
    const setAsDefaultProtocolClient = vi.fn(() => true);
    const registered = registerProtocolClient(
      { isPackaged: true, setAsDefaultProtocolClient },
      { verifyRun: false, customHome: false },
    );

    expect(registered).toBe(true);
    expect(setAsDefaultProtocolClient).toHaveBeenCalledTimes(1);
    expect(setAsDefaultProtocolClient).toHaveBeenCalledWith("atlas");
  });

  it("skips registration for unpackaged, verify, and custom ATLAS_HOME runs", () => {
    const cases = [
      { isPackaged: false, verifyRun: false, customHome: false },
      { isPackaged: true, verifyRun: true, customHome: false },
      { isPackaged: true, verifyRun: false, customHome: true },
      { isPackaged: false, verifyRun: true, customHome: true },
    ];

    for (const { isPackaged, verifyRun, customHome } of cases) {
      const setAsDefaultProtocolClient = vi.fn(() => true);
      expect(
        registerProtocolClient(
          { isPackaged, setAsDefaultProtocolClient },
          { verifyRun, customHome },
        ),
      ).toBe(false);
      expect(setAsDefaultProtocolClient).not.toHaveBeenCalled();
    }
  });
});
