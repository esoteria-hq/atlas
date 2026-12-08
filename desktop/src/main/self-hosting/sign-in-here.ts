// Sign in on this computer: the way back after a Sign out from this computer's own Atlas, with no
// Terminal. Main runs that Atlas's own `atlas setup`, as the installer did at the first launch,
// which makes a new key, keeps only its hash in the profile and writes client.json. Only for the
// Atlas this computer's installer set up and the app connects to, only while that Atlas refuses
// the app's key, and only when Atlas's own window asks (answer.ts answers no other page): no
// engine route makes a key, so no web page and no other computer can
// (docs/adr/2026-12-07-ending-the-engines-token-closes-the-sockets-it-opened.md).
import { posix, win32 } from "node:path";
import { runsHere, type SignInHere } from "../../shared/self-hosting";
import type { CheckAnswer } from "../../shared/sign-in-verdict";
import type { Connection } from "../connection";

export interface SignInHerePorts {
  readonly platform: NodeJS.Platform;
  /** client.json's Atlas. */
  connection(): Connection | null;
  /** Where the installer keeps Atlas's code and settings (`installDirOf`). */
  installDir(): Promise<string>;
  /** Whether the installer at `installDir` set up the Atlas client.json names (`installedHere`). */
  installedHere(installDir: string): boolean;
  /** Whether the profile still keeps a key's hash (token.sha256): one other computers may use. */
  profileHasKey(): boolean;
  /** What that Atlas says of the app's key now (`checkSignIn`). */
  check(connection: Connection): Promise<CheckAnswer>;
  /** Runs `program` in the user's environment with the profile's ATLAS_HOME; its exit code, null
   * when it couldn't start. */
  run(program: string, args: readonly string[]): Promise<number | null>;
}

/** The `atlas` command the installer made: install.sh's `$code/.venv/bin/atlas`, install.ps1's
 * `.venv\Scripts\atlas.exe`. */
export function atlasCommand(installDir: string, platform: NodeJS.Platform): string {
  return platform === "win32"
    ? win32.join(installDir, "code", ".venv", "Scripts", "atlas.exe")
    : posix.join(installDir, "code", ".venv", "bin", "atlas");
}

export function signInHere(ports: SignInHerePorts) {
  const ownAtlas = async (): Promise<{ connection: Connection; installDir: string } | null> => {
    const connection = ports.connection();
    if (!connection?.selfHosted || !runsHere(ports.platform)) return null;
    const installDir = await ports.installDir();
    return ports.installedHere(installDir) ? { connection, installDir } : null;
  };
  return {
    /** Whether the Atlas the app connects to is the one set up on this computer. */
    offered: async (): Promise<boolean> => (await ownAtlas()) !== null,
    /** A new key from that Atlas, only once it refuses the app's own (401) and the profile keeps
     * no key, as after a Sign out: a key it still has is never replaced, which would sign out
     * every other computer on it (the installer's own rule). Signed in only once it takes the
     * new key. */
    signIn: async (): Promise<SignInHere> => {
      const own = await ownAtlas();
      if (!own) return "failed";
      const answer = await ports.check(own.connection);
      if (answer.verdict === "signed-in") return "signed-in";
      if (answer.verdict === "unreachable") return "unreachable";
      if (!answer.keyRefused || ports.profileHasKey()) return "failed";
      const ended = await ports.run(atlasCommand(own.installDir, ports.platform), [
        "setup",
        "--address",
        own.connection.serverUrl,
      ]);
      if (ended !== 0) return "failed";
      const now = ports.connection();
      return now && (await ports.check(now)).verdict === "signed-in" ? "signed-in" : "failed";
    },
  };
}
