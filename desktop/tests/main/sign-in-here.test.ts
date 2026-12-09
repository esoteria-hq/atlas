// Signing this computer back in to its own Atlas from the window, after a Sign out
// (main/self-hosting/sign-in-here.ts).
import { describe, expect, it, vi } from "vitest";
import type { Connection } from "../../src/main/connection";
import {
  type SignInHerePorts,
  atlasCommand,
  signInHere,
} from "../../src/main/self-hosting/sign-in-here";
import type { CheckAnswer } from "../../src/shared/sign-in-verdict";

const OWN: Connection = { serverUrl: "http://127.0.0.1:8700", token: "", selfHosted: true };
const REFUSED: CheckAnswer = { verdict: "signed-out", keyRefused: true };

const SIGNED_IN: CheckAnswer = { verdict: "signed-in", keyRefused: false };

function ports(changes: Partial<SignInHerePorts> = {}) {
  let made = false;
  const run = vi.fn<SignInHerePorts["run"]>(async () => {
    made = true;
    return 0;
  });
  return {
    run,
    ports: {
      platform: "darwin",
      connection: () => OWN,
      installDir: async () => "/Users/dana/.local/share/atlas",
      installedHere: () => true,
      profileHasKey: () => false,
      check: async () => (made ? SIGNED_IN : REFUSED),
      run,
      ...changes,
    } satisfies SignInHerePorts,
  };
}

describe("signing in on this computer", () => {
  it("runs the installed Atlas's own setup at the address the app connects to", async () => {
    const { ports: given, run } = ports();

    expect(await signInHere(given).offered()).toBe(true);
    expect(await signInHere(given).signIn()).toBe("signed-in");

    expect(run).toHaveBeenCalledWith("/Users/dana/.local/share/atlas/code/.venv/bin/atlas", [
      "setup",
      "--address",
      "http://127.0.0.1:8700",
    ]);
  });

  it("is offered only for an Atlas this computer's installer set up", async () => {
    for (const changes of [
      { installedHere: () => false },
      { connection: () => ({ serverUrl: OWN.serverUrl, token: OWN.token }) },
      { connection: () => null },
      { platform: "freebsd" as const },
    ]) {
      const { ports: given, run } = ports(changes);
      expect(await signInHere(given).offered()).toBe(false);
      expect(await signInHere(given).signIn()).toBe("failed");
      expect(run).not.toHaveBeenCalled();
    }
  });

  it("makes no new key while that Atlas still takes the app's, or doesn't answer", async () => {
    const taken = ports({ check: async () => ({ verdict: "signed-in", keyRefused: false }) });
    expect(await signInHere(taken.ports).signIn()).toBe("signed-in");
    expect(taken.run).not.toHaveBeenCalled();

    const silent = ports({ check: async () => ({ verdict: "unreachable", keyRefused: false }) });
    expect(await signInHere(silent.ports).signIn()).toBe("unreachable");
    expect(silent.run).not.toHaveBeenCalled();

    const turnedAway = ports({ check: async () => ({ verdict: "signed-out", keyRefused: false }) });
    expect(await signInHere(turnedAway.ports).signIn()).toBe("failed");
    expect(turnedAway.run).not.toHaveBeenCalled();
  });

  it("never replaces a key the profile still has, which other computers may use", async () => {
    const { ports: given, run } = ports({ profileHasKey: () => true });
    expect(await signInHere(given).signIn()).toBe("failed");
    expect(run).not.toHaveBeenCalled();
  });

  it("fails when that Atlas still refuses the app after setup", async () => {
    const { ports: given } = ports({ check: async () => REFUSED });
    expect(await signInHere(given).signIn()).toBe("failed");
  });

  it("fails when setup does", async () => {
    const { ports: given } = ports({ run: async () => 1 });
    expect(await signInHere(given).signIn()).toBe("failed");
  });

  it("finds Windows' atlas.exe where install.ps1 puts it", () => {
    expect(atlasCommand("C:\\Users\\dana\\AppData\\Local\\atlas", "win32")).toBe(
      "C:\\Users\\dana\\AppData\\Local\\atlas\\code\\.venv\\Scripts\\atlas.exe",
    );
  });
});
