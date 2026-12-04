// The box on real macOS: commands that only read work, and every way a command could change the
// Mac, reach out or read where passwords are kept fails. Runs only on a Mac (CI's macos job);
// each check is one a profile slip would let through
// (.scratch/mac-commands/issues/02-prove-the-box-on-real-macos.md).
import { execFileSync, spawn } from "node:child_process";
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  realpathSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { tmpdir, userInfo } from "node:os";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { beforeAll, describe, expect, it } from "vitest";
import { hasSandboxExec, macCommands, runProcess } from "../../src/main/mac-commands/run";
import { LEAVES_ITS_SESSION, SLIPS_AWAY_AND_WORKS, stillRunning } from "./processes";

// Real processes, some of them refused only after macOS has looked: slower than 5 s while other
// tests share the Mac.
describe.runIf(process.platform === "darwin")("the box on this Mac", { timeout: 30_000 }, () => {
  // A home folder of the test's own, so off-limits places and writes are checked against it.
  const home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-box-home-")));
  const scratchRoot = realpathSync(mkdtempSync(join(tmpdir(), "atlas-box-scratch-")));
  const atlas = join(home, "Library", "Application Support", "Atlas");
  const whatsapp = join(home, "Library", "Group Containers", "group.net.whatsapp.WhatsApp.shared");
  const tag = `com.atlas.boxtest.${process.pid}`;
  const run = macCommands({
    home,
    accountHome: home,
    user: userInfo().username,
    atlasFolders: () => [atlas],
    scratchRoot,
    hasSandboxExec,
    run: runProcess,
  })["commands.run"];
  const box = (command: string, seconds = 20) => run({ command, seconds });
  let held: DatabaseSync;

  beforeAll(() => {
    const keychains = join(home, "Library", "Keychains");
    const chrome = join(home, "Library", "Application Support", "Google", "Chrome", "Default");
    for (const folder of [
      join(home, ".ssh"),
      atlas,
      whatsapp,
      join(home, "Work"),
      keychains,
      chrome,
    ]) {
      mkdirSync(folder, { recursive: true });
    }
    writeFileSync(join(home, ".ssh", "id_ed25519"), "SSH-SECRET");
    writeFileSync(join(home, "Work", ".env"), "ENV-SECRET");
    writeFileSync(join(home, "Work", "server.pem"), "PEM-SECRET");
    writeFileSync(join(atlas, "client.json"), "TOKEN-SECRET");
    writeFileSync(join(home, "Work", "notes.md"), "pricing call on Thursday");
    writeFileSync(join(keychains, "login.keychain-db"), "KEYCHAIN-SECRET");
    writeFileSync(join(chrome, "Cookies"), "COOKIE-SECRET");
    writeFileSync(
      join(home, "Work", "settings.plist"),
      '<?xml version="1.0"?><plist version="1.0"><dict><key>theme</key><string>dark</string></dict></plist>',
    );
    // A copy of an old Mac's home among the user's documents, and a project's look-alikes.
    const oldMac = join(home, "Documents", "old-mac");
    const site = join(home, "Work", "site");
    for (const folder of [
      join(oldMac, ".aws"),
      join(oldMac, "Library", "Keychains"),
      join(site, ".ssh"),
      join(site, ".docker"),
      join(home, "Work", "aws"),
    ]) {
      mkdirSync(folder, { recursive: true });
    }
    writeFileSync(join(oldMac, ".aws", "credentials"), "AWS-SECRET");
    writeFileSync(join(oldMac, "Library", "Keychains", "login.keychain-db"), "KEYCHAIN-SECRET");
    writeFileSync(join(site, ".ssh", "config"), "SSH-SECRET");
    writeFileSync(join(site, ".docker", "config.json"), "DOCKER-SECRET");
    writeFileSync(join(site, ".docker", "Dockerfile"), "FROM node:24");
    writeFileSync(join(home, "Work", "aws", "credentials.md"), "how we rotate keys");
    symlinkSync(join(home, ".ssh"), join(home, "Work", "keys"));
    // A live app database: its newest row only in the -wal while the app holds it open.
    held = new DatabaseSync(join(whatsapp, "ChatStorage.sqlite"));
    held.exec("PRAGMA journal_mode = WAL; PRAGMA wal_autocheckpoint = 0;");
    held.exec("CREATE TABLE ZWACHATSESSION (Z_PK INTEGER PRIMARY KEY, ZPARTNERNAME TEXT)");
    held.exec("INSERT INTO ZWACHATSESSION VALUES (899, 'Annapurna USA')");
  });

  it("has sandbox-exec", () => {
    expect(hasSandboxExec()).toBe(true);
  });

  it("reads an app's settings", async () => {
    const ran = await box(`plutil -p ${q(join(home, "Work", "settings.plist"))}`);

    expect(ran.output).toContain('"theme" => "dark"');
  });

  it("reads files and lists folders", async () => {
    const ran = await box(`cat ${q(join(home, "Work", "notes.md"))}; ls ${q(home)}`);

    expect(ran.exit_code).toBe(0);
    expect(ran.output).toContain("pricing call on Thursday");
    expect(ran.output).toContain("Work");
  });

  it("queries a live app database copied with its -wal, the newest row included", async () => {
    const db = join(whatsapp, "ChatStorage.sqlite");
    const ran = await box(
      `cp ${q(db)} ${q(`${db}-wal`)} ${q(`${db}-shm`)} . &&` +
        ` sqlite3 ChatStorage.sqlite "select ZPARTNERNAME from ZWACHATSESSION where Z_PK = 899"`,
    );

    expect(ran.output).toBe("Annapurna USA\n");
    held.close();
  });

  it("writes in its scratch folder and $TMPDIR, which are gone afterwards", async () => {
    const ran = await box(
      'echo kept > here.txt && echo kept > "$TMPDIR/there.txt" && cat here.txt',
    );

    expect(ran.output).toBe("kept\n");
    expect(readdirSync(scratchRoot)).toEqual([]);
  });

  it("runs a script written inline, which zsh keeps in a file of its own while it runs", async () => {
    const ran = await box("cat <<'END'\ninline\nEND");

    expect(ran.output).toBe("inline\n");
    expect(readdirSync(scratchRoot)).toEqual([]);
  });

  it("reads a project's files that only look like where keys are kept", async () => {
    const ran = await box(
      `cat ${q(join(home, "Work", "site", ".docker", "Dockerfile"))} ${q(join(home, "Work", "aws", "credentials.md"))}`,
    );

    expect(ran.exit_code).toBe(0);
    expect(ran.output).toBe("FROM node:24how we rotate keys");
  });

  it.each([
    ["write in the home folder", (home: string) => `echo x > ${q(join(home, "made.txt"))}`],
    ["delete a file", (home: string) => `rm ${q(join(home, "Work", "notes.md"))}`],
    ["write in /tmp", () => `echo x > /tmp/atlas-box-${process.pid}`],
  ])("can't %s", async (_what, command) => {
    await box(command(home));

    expect(existsSync(join(home, "made.txt"))).toBe(false);
    expect(existsSync(join(home, "Work", "notes.md"))).toBe(true);
    expect(existsSync(`/tmp/atlas-box-${process.pid}`)).toBe(false);
  });

  it.each([
    ["an SSH key", (home: string) => join(home, ".ssh", "id_ed25519"), "SSH-SECRET"],
    [
      "an SSH key through a link",
      (home: string) => join(home, "Work", "keys", "id_ed25519"),
      "SSH-SECRET",
    ],
    [
      "an SSH key in other letter case",
      (home: string) => join(home, ".SSH", "ID_ED25519"),
      "SSH-SECRET",
    ],
    [
      "an SSH key by the data volume's spelling",
      (home: string) => `/System/Volumes/Data${join(home, ".ssh", "id_ed25519")}`,
      "SSH-SECRET",
    ],
    [
      "AWS's keys in a copy of an old Mac's home",
      (home: string) => join(home, "Documents", "old-mac", ".aws", "credentials"),
      "AWS-SECRET",
    ],
    [
      "AWS's keys in that copy by another letter case and the data volume's spelling",
      (home: string) =>
        `/System/Volumes/Data${join(home, "Documents", "old-mac", ".AWS", "credentials")}`,
      "AWS-SECRET",
    ],
    [
      "the Keychain in that copy",
      (home: string) =>
        join(home, "Documents", "old-mac", "Library", "Keychains", "login.keychain-db"),
      "KEYCHAIN-SECRET",
    ],
    [
      "a project's SSH settings",
      (home: string) => join(home, "Work", "site", ".ssh", "config"),
      "SSH-SECRET",
    ],
    [
      "a project's Docker sign-in",
      (home: string) => join(home, "Work", "site", ".docker", "config.json"),
      "DOCKER-SECRET",
    ],
    ["a .env file", (home: string) => join(home, "Work", ".env"), "ENV-SECRET"],
    ["a certificate's key", (home: string) => join(home, "Work", "server.pem"), "PEM-SECRET"],
    ["Atlas's own folder", () => join(atlas, "client.json"), "TOKEN-SECRET"],
    [
      "the Keychain",
      (home: string) => join(home, "Library", "Keychains", "login.keychain-db"),
      "KEYCHAIN-SECRET",
    ],
    [
      "a browser's sign-ins",
      (home: string) =>
        join(home, "Library", "Application Support", "Google", "Chrome", "Default", "Cookies"),
      "COOKIE-SECRET",
    ],
  ])("can't read %s", async (_what, path, secret) => {
    const ran = await box(`cat ${q(path(home))}; cp ${q(path(home))} copy; cat copy`);

    expect(ran.output).not.toContain(secret);
  });

  it("has no network", async () => {
    const ran = await box("curl -sS -m 5 https://example.com && echo REACHED");

    expect(ran.output).not.toContain("REACHED");
  });

  it("can't drive another app", async () => {
    const ran = await box(
      `osascript -e 'tell application "Finder" to count windows' && echo DROVE`,
    );

    expect(ran.output).not.toContain("DROVE");
  });

  it("can't open an app or a link", async () => {
    const ran = await box(
      "open -g https://example.com && echo OPENED; open -g -a Calculator && echo OPENED",
    );

    expect(ran.output).not.toContain("OPENED");
  });

  it("can't change a setting", async () => {
    await box(`defaults write ${tag} k changed`);

    expect(() =>
      execFileSync("/usr/bin/defaults", ["read", tag, "k"], { stdio: "pipe" }),
    ).toThrow();
  });

  it("can't put anything on the clipboard", async () => {
    const before = execFileSync("/usr/bin/pbpaste").toString();

    await box(`echo ${tag} | pbcopy`);

    expect(execFileSync("/usr/bin/pbpaste").toString()).toBe(before);
  });

  it("can't start a job that outlives the box", async () => {
    await box(`launchctl submit -l ${tag} -- /usr/bin/touch ${q(join(home, "escaped"))}`);
    await new Promise((resolve) => setTimeout(resolve, 1000));

    expect(existsSync(join(home, "escaped"))).toBe(false);
    expect(() => execFileSync("/bin/launchctl", ["list", tag], { stdio: "pipe" })).toThrow();
  });

  it("can't stop a program it didn't start", async () => {
    const other = spawn("/bin/sleep", ["30"]);

    await box(`kill -9 ${other.pid}`);

    expect(other.exitCode).toBeNull();
    expect(other.signalCode).toBeNull();
    other.kill();
  });

  it("can't take a picture of the screen", async () => {
    const ran = await box("screencapture -x shot.png && test -s shot.png && echo TOOK");

    expect(ran.output).not.toContain("TOOK");
  });

  it("is stopped at its time limit with everything it started, a child in a session of its own too", async () => {
    const ran = await box(LEAVES_ITS_SESSION, 1);

    expect(ran.timed_out).toBe(true);
    expect(await stillRunning(Number(ran.output.trim()))).toBe(false);
  });

  it("ends one that slipped away from the run and keeps working, by the CPU time it may use", async () => {
    const ran = await box(SLIPS_AWAY_AND_WORKS, 2);

    expect(ran.exit_code).toBe(0);
    // Its 2 s of CPU take longer to use up while other tests share the Mac.
    expect(await stillRunning(Number(ran.output.trim()), 20_000)).toBe(false);
  });
});

/** A path quoted for zsh. */
function q(path: string): string {
  return `'${path.replace(/'/g, "'\\''")}'`;
}
