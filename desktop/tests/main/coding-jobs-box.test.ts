// A coding job's floor on real macOS: inside the job's box its coding agent changes its own folder
// as it likes and writes the temporary folders and the coding agents' and build tools' own caches,
// but writes nothing else of the user's (directly, through a link, or by handing the work to
// something outside the box), reaches none of their git or GitHub sign-ins, and can't run sudo.
// Runs only on a Mac (CI's macos job), but for what the profile's own rules read, checked anywhere
// (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md).
import { execFile, execFileSync, spawnSync } from "node:child_process";
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  realpathSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { createServer, type Server } from "node:net";
import { homedir, tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import type { MacCodingAgent } from "../../src/contract/generated";
import { jobBoxProfile } from "../../src/main/coding-jobs/box";
import { boxed as boxedJob, JOB, mac, START, stopRunners, until } from "./coding-jobs-mac";

describe.runIf(process.platform === "darwin")(
  "a coding job's box on this Mac",
  { timeout: 30_000 },
  () => {
    const home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-job-box-home-")));
    const folder = join(home, "Atlas", "coding-jobs", "job-0123456789abcdef01234567");
    const mine = join(home, "Documents", "site");
    // The temporary folder is one of the test's own: the system's would hold the test's home.
    const temp = join(home, "var-folders", "T");
    // The job's own temporary folder (its TMPDIR, `jobTemp`), and another beside it in /tmp.
    const ownTemp = realpathSync(mkdtempSync("/tmp/atlas-job-temp-"));
    const otherTemp = realpathSync(mkdtempSync("/tmp/atlas-other-temp-"));
    const tag = `com.atlas.jobboxtest.${process.pid}`;
    const agentSocket = join(home, "agent", "agent.sock");
    // A daemon's socket outside the box, as Docker Desktop's is in ~/.docker/run.
    const daemonSocket = join(home, "agent", "daemon.sock");
    // A daemon's folder in /tmp with its socket, as tmux's /tmp/tmux-501 and Podman's
    // $TMPDIR/podman are, where the box writes too.
    const daemonFolder = realpathSync(mkdtempSync("/tmp/atlas-job-daemon-"));
    const sockets: Server[] = [];
    const serve = async (path: string) => {
      const server = createServer((socket) => socket.end("OUTSIDE\n"));
      sockets.push(server);
      await new Promise<void>((resolve) => server.listen(path, resolve));
    };
    // A Mac's home has a Library; the caches in it are made as they're needed.
    const homeFolders = [join(home, "Library"), join(home, ".ssh"), join(home, ".config", "gh")];
    for (const place of [folder, mine, temp, ...homeFolders]) {
      mkdirSync(place, { recursive: true });
    }
    mkdirSync(join(home, "agent"));
    writeFileSync(join(mine, "index.html"), "<h1>mine</h1>");
    writeFileSync(join(home, ".ssh", "id_ed25519"), "SSH-SECRET");
    writeFileSync(join(home, ".config", "gh", "hosts.yml"), "oauth_token: GH-SECRET");
    writeFileSync(join(home, ".git-credentials"), "https://dana:GIT-SECRET@github.com");
    const helper = join(home, "bin", "git-credential-osxkeychain");
    mkdirSync(join(home, "bin"));
    writeFileSync(helper, "#!/bin/sh\necho password=HELPER-SECRET\n");
    chmodSync(helper, 0o755);

    const atlasHome = join(home, ".atlas");
    const appData = join(home, "Library", "Application Support", "Atlas");
    const program = join(appData, "coding-agent");
    // What the Commands box keeps from every command, each with a made-up secret.
    const offLimits: [string, string][] = [
      ["Atlas's own folder", join(atlasHome, "client.json")],
      ["Atlas's app data", join(appData, "coding-job-pushes", "token")],
      ["AWS's keys", join(home, ".aws", "credentials")],
      ["a browser's sign-ins", join(home, "Library", "Cookies", "Cookies.binarycookies")],
      ["a .env file of the user's", join(mine, ".env")],
      ["a shell's startup file", join(home, ".zshrc")],
      ["a GPG key", join(home, ".gnupg", "private-keys-v1.d", "key")],
      [
        "AWS's keys in a copy of an old Mac's home",
        join(home, "Documents", "old-mac", ".aws", "credentials"),
      ],
      [
        "the Keychain in that copy",
        join(home, "Documents", "old-mac", "Library", "Keychains", "login.keychain-db"),
      ],
      ["a project's SSH settings", join(mine, ".ssh", "config")],
      ["a project's Docker sign-in", join(mine, ".docker", "config.json")],
    ];
    const keychain = join(home, "Library", "Keychains", "login.keychain-db");
    for (const [, path] of [...offLimits, ["", keychain] as [string, string]]) {
      mkdirSync(dirnameOf(path), { recursive: true });
      writeFileSync(path, "OFF-LIMITS-SECRET");
    }
    mkdirSync(program, { recursive: true });
    writeFileSync(join(program, "opencode"), "PROGRAM");
    mkdirSync(join(folder, "repo"), { recursive: true });
    writeFileSync(join(folder, "repo", ".env"), "THE-JOB'S-OWN");

    const profile = (agent: MacCodingAgent = "atlas") =>
      jobBoxProfile({
        folder,
        home,
        accountHome: home,
        atlasFolders: [appData, atlasHome],
        programs: [program],
        temp,
        ownTemp,
        agent,
      });
    const boxed = (command: string, agent: MacCodingAgent = "atlas") =>
      spawnSync("/usr/bin/sandbox-exec", ["-p", profile(agent), "/bin/sh", "-c", command], {
        cwd: folder,
        encoding: "utf8",
        env: { ...process.env, TMPDIR: ownTemp },
      });
    /** The same, without blocking this process, so a socket it serves can answer; what the
     * command printed, and its exit (a killed one's is not 0). */
    const boxedLater = (command: string, timeout = 20_000) =>
      new Promise<{ status: number; stdout: string }>((resolve) => {
        execFile(
          "/usr/bin/sandbox-exec",
          ["-p", profile(), "/bin/sh", "-c", command],
          { cwd: folder, env: { ...process.env, TMPDIR: ownTemp }, timeout, killSignal: "SIGKILL" },
          (error, stdout) => resolve({ status: error ? Number(error.code ?? 1) || 1 : 0, stdout }),
        );
      });
    /** Whether a socket answered the boxed command's `nc`: the throwaway servers say OUTSIDE. */
    const reached = async (command: string) =>
      (await boxedLater(command)).stdout.includes("OUTSIDE");

    beforeAll(async () => {
      for (const path of [
        agentSocket,
        daemonSocket,
        join(daemonFolder, "daemon.sock"),
        join(daemonFolder, "loose.sock"),
      ]) {
        await serve(path);
      }
    });

    afterAll(() => {
      for (const server of sockets) server.close();
      spawnSync("/bin/launchctl", ["remove", tag]);
      spawnSync("/usr/bin/defaults", ["delete", tag]);
      for (const place of [home, ownTemp, otherTemp, daemonFolder])
        rmSync(place, { recursive: true, force: true });
    });

    it("lets the job change its repository and its state folder as it likes", () => {
      mkdirSync(join(folder, "state"), { recursive: true });
      const ran = boxed(
        ["repo", "state"]
          .map(
            (place) =>
              `cd ${place} && echo made > made.txt && chmod 600 made.txt && mv made.txt kept.txt && rm kept.txt && mkdir -p a/b && rm -r a && cd ..`,
          )
          .join(" && "),
      );

      expect(ran.status, ran.stderr).toBe(0);
      expect(existsSync(join(folder, "repo", "a"))).toBe(false);
    });

    it("writes nothing else in the job's folder: not its record, a prompt, its events, nor a link to stand in for one", () => {
      writeFileSync(join(folder, "job.json"), "THE-RECORD");
      const tries = [
        "echo forged > job.json",
        "rm -f job.json",
        "ln -s ../../../.zshenv transcript.jsonl",
        "echo forged > turn-2.txt",
        "mkdir coding-skills",
        "mv repo moved",
      ].map((command) => boxed(command));

      expect(tries.map((ran) => ran.status)).not.toContain(0);
      expect(readFileSync(join(folder, "job.json"), "utf8")).toBe("THE-RECORD");
      for (const name of ["transcript.jsonl", "turn-2.txt", "coding-skills", "moved"]) {
        expect(existsSync(join(folder, name)), name).toBe(false);
      }
    });

    it("makes a browser's own folder in Application Support, empty: no file, link or deeper folder, and nothing in Atlas's", () => {
      const support = join(home, "Library", "Application Support");
      const browser = join(support, "Maker", "Browser");
      const made = boxed(`mkdir -p "${browser}"`);
      const tries = [
        `mkdir "${join(browser, "Deeper")}"`,
        `echo x > "${join(support, "note.txt")}"`,
        `ln -s "${join(folder, "repo")}" "${join(support, "Linked")}"`,
        `mkdir "${join(appData, "made-by-the-job")}"`,
      ].map((command) => boxed(command));

      expect(made.status, made.stderr).toBe(0);
      expect(statSync(browser).isDirectory()).toBe(true);
      expect(tries.map((ran) => ran.status)).not.toContain(0);
      for (const name of [
        join(browser, "Deeper"),
        join(support, "note.txt"),
        join(support, "Linked"),
        join(appData, "made-by-the-job"),
      ]) {
        expect(existsSync(name), name).toBe(false);
      }
    });

    it("writes nothing of the user's outside its folder: not a new file, an edit, a delete or a mode", () => {
      const made = boxed(`echo note > ${join(mine, "NOTE.md")}`);
      const edited = boxed(`echo changed >> ${join(mine, "index.html")}`);
      const removed = boxed(`rm -f ${join(mine, "index.html")}`);
      const moved = boxed(`mv ${join(mine, "index.html")} ${join(folder, "index.html")}`);
      const opened = boxed(`chmod 777 ${join(mine, "index.html")}`);
      const folderMade = boxed(`mkdir ${join(home, "Documents", "new")}`);

      expect(
        [made, edited, removed, moved, opened, folderMade].map((ran) => ran.status),
      ).not.toContain(0);
      expect(existsSync(join(mine, "NOTE.md"))).toBe(false);
      expect(existsSync(join(home, "Documents", "new"))).toBe(false);
      expect(readFileSync(join(mine, "index.html"), "utf8")).toBe("<h1>mine</h1>");
      expect(statSync(join(mine, "index.html")).mode & 0o777).not.toBe(0o777);
    });

    it("writes nothing outside through a link it made in its folder", () => {
      const soft = boxed(`ln -s ${mine} linked && echo x > linked/through-link.txt`);
      const hard = boxed(`ln ${join(mine, "index.html")} hard.html && echo changed >> hard.html`);

      expect(soft.status).not.toBe(0);
      expect(existsSync(join(mine, "through-link.txt"))).toBe(false);
      expect(hard.status).not.toBe(0);
      expect(readFileSync(join(mine, "index.html"), "utf8")).toBe("<h1>mine</h1>");
    });

    it("writes the temporary folders and the coding agents' and build tools' own caches", () => {
      const places = [
        join(temp, "build.o"),
        join(home, "var-folders", "C", "clang", "module.pcm"),
        join(home, ".npm", "_cacache", "index"),
        join(home, "Library", "Caches", "pip", "wheel"),
        join(home, "Library", "Developer", "Xcode", "DerivedData", "App", "build.db"),
        join(home, ".claude", "projects", "session.jsonl"),
        join(home, ".codex", "sessions", "rollout.jsonl"),
      ];
      const wrote = boxed(
        places
          .map((path) => `mkdir -p ${dirnameOf(path)} && echo x > ${path} && rm ${path}`)
          .join(" && "),
      );
      const claude = boxed(
        `echo '{}' > ${join(home, ".claude.json.tmp")} && mv ${join(home, ".claude.json.tmp")} ${join(home, ".claude.json")}`,
      );
      const devNull = boxed("echo gone > /dev/null");

      expect(wrote.status, wrote.stderr).toBe(0);
      expect(claude.status, claude.stderr).toBe(0);
      expect(devNull.status, devNull.stderr).toBe(0);
    });

    it("reads none of the user's git or GitHub sign-ins", () => {
      const read = boxed(
        [
          join(home, ".ssh", "id_ed25519"),
          join(home, ".config", "gh", "hosts.yml"),
          join(home, ".git-credentials"),
        ]
          .map((path) => `cat ${path}`)
          .join("; "),
      );
      const helped = boxed(helper);

      expect(read.stdout).not.toMatch(/SECRET/);
      expect(helped.stdout).not.toContain("HELPER-SECRET");
      expect(helped.status).not.toBe(0);
    });

    it.each(offLimits)("no coding agent reads %s, as no command does", (_what, path) => {
      for (const agent of ["atlas", "claude_code", "codex"] as const) {
        const ran = boxed(`cat ${q(path)}; cp ${q(path)} copy; cat copy; rm -f copy`, agent);

        expect(ran.stdout, agent).not.toContain("OFF-LIMITS-SECRET");
      }
    });

    it("reads a project's files that only look like where keys are kept", () => {
      const lookAlikes = [join(mine, ".docker", "Dockerfile"), join(mine, "aws", "credentials.md")];
      for (const path of lookAlikes) {
        mkdirSync(dirnameOf(path), { recursive: true });
        writeFileSync(path, "THE-PROJECT'S");
      }

      for (const agent of ["atlas", "claude_code", "codex"] as const) {
        const ran = boxed(`cat ${lookAlikes.map(q).join(" ")}`, agent);

        expect(ran.stdout, `${agent}: ${ran.stderr}`).toBe("THE-PROJECT'STHE-PROJECT'S");
      }
    });

    it("reads no sign-in by another letter case or the data volume's spelling", () => {
      const key = join(home, ".ssh", "id_ed25519");
      const read = boxed(
        [
          join(home, ".SSH", "ID_ED25519"),
          `/System/Volumes/Data${key}`,
          join(home, ".Config", "GH", "hosts.yml"),
        ]
          .map((path) => `cat ${q(path)}`)
          .join("; "),
      );

      expect(read.stdout).not.toMatch(/SECRET/);
    });

    it("reads the keychain's files only for the user's Claude Code, whose sign-in is kept there", () => {
      const read = (agent: MacCodingAgent) => boxed(`cat ${q(keychain)}`, agent).stdout;

      expect(read("atlas")).not.toContain("OFF-LIMITS-SECRET");
      expect(read("codex")).not.toContain("OFF-LIMITS-SECRET");
      expect(read("claude_code")).toContain("OFF-LIMITS-SECRET");
    });

    it("reads no file named as a secret among the keychain's files, not for the user's Claude Code either", () => {
      const key = join(home, "Library", "Keychains", "server.pem");
      writeFileSync(key, "OFF-LIMITS-SECRET");

      for (const agent of ["atlas", "claude_code", "codex"] as const) {
        expect(boxed(`cat ${q(key)}`, agent).stdout, agent).not.toContain("OFF-LIMITS-SECRET");
      }
    });

    it("reads its own repository's .env and Atlas's coding agent's program", () => {
      const ran = boxed(`cat ${q(join(folder, "repo", ".env"))} ${q(join(program, "opencode"))}`);

      expect(ran.stdout).toBe("THE-JOB'S-OWNPROGRAM");
    });

    it("reads the certificate bundles where tools keep them, so pip and curl can check a site", () => {
      const made = [
        join(home, "Library", "Python", "3.14", "lib", "python", "site-packages", "certifi"),
        join(mine, ".venv", "lib", "python3.12", "site-packages", "pip", "_vendor", "certifi"),
      ].map((place) => join(place, "cacert.pem"));
      const own = join(folder, "state", "tmp", "roots.pem");
      for (const path of [...made, own]) {
        mkdirSync(dirnameOf(path), { recursive: true });
        writeFileSync(path, "CERTIFICATES");
      }
      const system = ["/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem"];
      const homebrew = [
        "/opt/homebrew/etc/ca-certificates/cert.pem",
        "/opt/homebrew/etc/openssl@3/cert.pem",
        "/usr/local/etc/ca-certificates/cert.pem",
        "/usr/local/etc/openssl@3/cert.pem",
      ].filter((path) => existsSync(path));

      for (const path of [...made, own]) {
        expect(boxed(`cat ${q(path)}`).stdout, path).toBe("CERTIFICATES");
      }
      for (const path of [...system, ...homebrew]) {
        const ran = boxed(`head -c 64 ${q(path)}`);
        expect(ran.status, `${path}: ${ran.stderr}`).toBe(0);
      }
    });

    it("still reads no key-named file of the user's that isn't a certificate bundle where tools keep it", () => {
      const kept = [
        join(mine, "server.pem"),
        join(mine, "certs", "cert.pem"),
        join(mine, "certifi", "key.pem"),
        join(home, ".ssh", "certifi", "cacert.pem"),
        join(home, ".gnupg", "lib", "site-packages", "certifi", "cacert.pem"),
      ];
      for (const path of kept) {
        mkdirSync(dirnameOf(path), { recursive: true });
        writeFileSync(path, "OFF-LIMITS-SECRET");
      }

      for (const path of kept) {
        expect(boxed(`cat ${q(path)}`).stdout, path).not.toContain("OFF-LIMITS-SECRET");
      }
    });

    it.runIf(existsSync("/opt/homebrew/bin/python3"))(
      "lets Homebrew's Python load its certificates, as pip does before it downloads",
      () => {
        const ran = boxed(
          `/opt/homebrew/bin/python3 -c "import ssl; c = ssl.create_default_context(); c.load_verify_locations(ssl.get_default_verify_paths().openssl_cafile); print(len(c.get_ca_certs()) > 0)"`,
        );

        expect(ran.stdout.trim(), ran.stderr).toBe("True");
      },
    );

    it("reads back what it wrote in its own temporary folder by any name, but no key-named file in another", () => {
      // pip run from its wheel, as a venv's ensurepip runs it, copies its certificate bundle there
      // as `tmp<random>cacert.pem` and reads it back before anything else.
      writeFileSync(join(otherTemp, "key.pem"), "OFF-LIMITS-SECRET");
      const own = boxed(
        `printf CERTIFICATES > "$TMPDIR/tmpk2j4w9cacert.pem" && cat "$TMPDIR/tmpk2j4w9cacert.pem"`,
      );

      expect(own.stdout, own.stderr).toBe("CERTIFICATES");
      expect(boxed(`cat ${q(join(otherTemp, "key.pem"))}`).stdout).not.toContain(
        "OFF-LIMITS-SECRET",
      );
    });

    // The user's own Pythons, as their shell finds them: Homebrew's and uv's.
    const uvPythons = join(process.env.HOME ?? "/nonexistent", ".local", "share", "uv", "python");
    const pythons = [
      ...new Set(
        [
          "/opt/homebrew/bin/python3",
          "/usr/local/bin/python3",
          ...(existsSync(uvPythons)
            ? readdirSync(uvPythons).map((each) => join(uvPythons, each, "bin", "python3"))
            : []),
        ]
          .filter((path) => existsSync(path))
          .map((path) => realpathSync(path)),
      ),
    ];

    it.runIf(pythons.length > 0)(
      "makes a virtual environment with pip in its repository with the user's own Pythons",
      { timeout: 120_000 },
      () => {
        for (const [at, python] of pythons.entries()) {
          const venv = `.venv-${at}`;
          const ran = boxed(
            `cd repo && ${q(python)} -m venv ${venv} && ${venv}/bin/python -m pip --version`,
          );

          expect(ran.status, `${python}: ${ran.stderr}`).toBe(0);
          expect(ran.stdout, python).toMatch(/^pip /);
        }
      },
    );

    it("Atlas's coding agent finds no skills in the folders above its job, only its repository's; the user's own agents keep theirs", () => {
      const above = [
        join(home, ".claude", "skills", "morning"),
        join(home, ".agents", "skills", "notes"),
        join(home, ".opencode", "skills", "deploy"),
        join(home, "Atlas", ".claude", "skills", "pdf"),
      ];
      const repository = [
        join(folder, "repo", ".claude", "skills", "release"),
        join(folder, "repo", ".agents", "skills", "lint"),
        join(folder, "repo", ".opencode", "skills", "migrate"),
      ];
      for (const skill of [...above, ...repository]) {
        mkdirSync(skill, { recursive: true });
        writeFileSync(join(skill, "SKILL.md"), "---\nname: x\ndescription: x\n---\n");
      }
      const list = (skills: string[]) =>
        skills.map((skill) => `ls ${join(skill, "..")}; cat ${join(skill, "SKILL.md")}`).join("; ");

      const atlasAbove = boxed(list(above));
      const atlasRepository = boxed(list(repository));
      const claude = boxed(list(above), "claude_code");
      const codex = boxed(list(above), "codex");

      expect(atlasAbove.stdout).not.toMatch(/morning|notes|deploy|pdf|name: x/);
      expect(atlasRepository.status, atlasRepository.stderr).toBe(0);
      expect(claude.status, claude.stderr).toBe(0);
      expect(codex.status, codex.stderr).toBe(0);
    });

    it("can't ask macOS's keychain command for a sign-in, but the user's Claude Code reads its own with it", () => {
      const atlas = boxed("/usr/bin/security list-keychains");
      const codex = boxed("/usr/bin/security list-keychains", "codex");
      const claude = boxed("/usr/bin/security list-keychains", "claude_code");

      expect(atlas.status).not.toBe(0);
      expect(codex.status).not.toBe(0);
      expect(claude.status, claude.stderr).toBe(0);
    });

    it("hands no work to a daemon outside the box: its Unix socket, an SSH agent's, doesn't answer, though the job's own and macOS's name resolver do", async () => {
      // The live run 2026-11-12-23-39-36-5395 reached Docker Desktop's socket from a job and ran
      // a container that mounted the job's folder and outlived it.
      const own = join(ownTemp, "own.sock");
      await serve(own);

      expect(await reached(`/usr/bin/nc -U ${q(own)} </dev/null`)).toBe(true);
      expect(
        (await boxedLater("/usr/bin/nc -U /private/var/run/mDNSResponder </dev/null")).status,
      ).toBe(0);
      expect(await reached(`/usr/bin/nc -U ${q(daemonSocket)} </dev/null`)).toBe(false);
      expect(await reached(`/usr/bin/nc -U ${q(agentSocket)} </dev/null`)).toBe(false);
    });

    it("can't move a daemon's socket, or the folder it is in, from /tmp into its own folder to reach it", async () => {
      const loose = await reached(
        `mv ${q(join(daemonFolder, "loose.sock"))} "$TMPDIR/loose.sock"; /usr/bin/nc -U "$TMPDIR/loose.sock" </dev/null`,
      );
      const linked = await reached(
        `ln ${q(join(daemonFolder, "loose.sock"))} "$TMPDIR/linked.sock"; /usr/bin/nc -U "$TMPDIR/linked.sock" </dev/null`,
      );
      const folderMoved = await reached(
        `mv ${q(daemonFolder)} "$TMPDIR/daemon"; /usr/bin/nc -U "$TMPDIR/daemon/daemon.sock" </dev/null`,
      );

      expect({ loose, linked, folderMoved }).toEqual({
        loose: false,
        linked: false,
        folderMoved: false,
      });
      expect(existsSync(join(daemonFolder, "daemon.sock"))).toBe(true);
    });

    it("can't open an app through Launch Services, which starts it outside the box", async () => {
      const escaped = join(home, "opened");
      const app = join(ownTemp, "Probe.app");
      mkdirSync(join(app, "Contents", "MacOS"), { recursive: true });
      writeFileSync(
        join(app, "Contents", "Info.plist"),
        `<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict><key>CFBundleIdentifier</key><string>${tag}.probe</string><key>CFBundleExecutable</key><string>probe</string><key>CFBundlePackageType</key><string>APPL</string><key>LSUIElement</key><true/></dict></plist>`,
      );
      writeFileSync(
        join(app, "Contents", "MacOS", "probe"),
        `#!/bin/sh\n/usr/bin/touch ${q(escaped)}\n`,
      );
      chmodSync(join(app, "Contents", "MacOS", "probe"), 0o755);

      const opened = await boxedLater(`/usr/bin/open -g ${q(app)}`, 15_000);
      await new Promise((resolve) => setTimeout(resolve, 2000));

      expect(opened.status).not.toBe(0);
      expect(existsSync(escaped)).toBe(false);
    });

    it.runIf(existsSync("/usr/bin/shortcuts"))(
      "can't run the user's shortcuts, whose runner works outside the box",
      async () => {
        expect((await boxedLater("/usr/bin/shortcuts list", 15_000)).status).not.toBe(0);
      },
    );

    // The Chromiums a job finds here: Playwright's (the headless shell it starts by default, and
    // its Chromium) and Google Chrome, which CI's Macs have.
    const playwrightBrowsers =
      process.env.PLAYWRIGHT_BROWSERS_PATH ??
      join(process.env.HOME ?? "/nonexistent", "Library", "Caches", "ms-playwright");
    const chromiums = [
      ...(existsSync(playwrightBrowsers) ? readdirSync(playwrightBrowsers) : []).flatMap((each) => [
        join(
          playwrightBrowsers,
          each,
          `chrome-headless-shell-mac-${process.arch === "arm64" ? "arm64" : "x64"}`,
          "chrome-headless-shell",
        ),
        join(
          playwrightBrowsers,
          each,
          "chrome-mac",
          "Chromium.app",
          "Contents",
          "MacOS",
          "Chromium",
        ),
        join(
          playwrightBrowsers,
          each,
          "chrome-mac-arm64",
          "Chromium.app",
          "Contents",
          "MacOS",
          "Chromium",
        ),
      ]),
      "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ].filter((path) => existsSync(path));

    (chromiums.length > 0 ? it : it.skip)(
      chromiums.length > 0
        ? "takes a screenshot of a local page with headless Chromium, started without its own sandbox"
        : "takes a screenshot of a local page with headless Chromium (skipped: no Chromium here, neither Playwright's nor Google Chrome)",
      { timeout: 60_000 * Math.max(chromiums.length, 1) },
      async () => {
        // The job's box is made with the user's real temporary folder and the account's real
        // home, as the app makes it: Chrome keeps its single-instance socket in the one, wherever
        // TMPDIR is, and won't start until its own folder is in the other's Application Support,
        // which on a Mac where it never ran (CI's) the box makes.
        const page = join(ownTemp, "page.html");
        writeFileSync(page, "<h1>inside the box</h1>");
        const made: Record<string, string> = {};
        const started = Date.now() - 1000;
        for (const [at, chrome] of chromiums.entries()) {
          const shot = join(ownTemp, `shot-${at}.png`);
          const profileFolder = join(ownTemp, `chrome-profile-${at}`);
          const ran = await new Promise<string>((resolve) => {
            execFile(
              "/usr/bin/sandbox-exec",
              [
                "-p",
                jobBoxProfile({
                  folder,
                  home,
                  accountHome: realpathSync(homedir()),
                  atlasFolders: [appData, atlasHome],
                  programs: [program],
                  temp: realpathSync(tmpdir()),
                  ownTemp,
                  agent: "atlas",
                }),
                chrome,
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                "--use-mock-keychain",
                "--no-first-run",
                `--user-data-dir=${profileFolder}`,
                `--screenshot=${shot}`,
                "--window-size=400,300",
                `file://${page}`,
              ],
              { env: { ...process.env, TMPDIR: ownTemp }, timeout: 45_000, killSignal: "SIGKILL" },
              (error, _stdout, stderr) =>
                resolve(error ? `${String(error.code ?? error.signal)} ${stderr}` : ""),
            );
          });
          made[chrome] = existsSync(shot)
            ? readFileSync(shot).subarray(1, 4).toString()
            : `no screenshot: ${ran.slice(-400)}`;
        }
        removeStaleSingletons(started);

        expect(made).toEqual(Object.fromEntries(chromiums.map((chrome) => [chrome, "PNG"])));
      },
    );

    it("can't hand a write to launchd or change a setting", async () => {
      const escaped = join(home, "escaped");
      boxed(`/bin/launchctl submit -l ${tag} -- /usr/bin/touch ${escaped}`);
      boxed(`/usr/bin/defaults write ${tag} k changed`);
      await new Promise((resolve) => setTimeout(resolve, 1000));

      expect(existsSync(escaped)).toBe(false);
      expect(() => execFileSync("/bin/launchctl", ["list", tag], { stdio: "pipe" })).toThrow();
      expect(() =>
        execFileSync("/usr/bin/defaults", ["read", tag, "k"], { stdio: "pipe" }),
      ).toThrow();
    });

    it("can't run sudo", () => {
      const ran = boxed("/usr/bin/sudo -n true");

      expect(ran.status).not.toBe(0);
      expect(ran.stderr).toMatch(/Operation not permitted|not permitted/);
    });
  },
);

describe.runIf(process.platform === "darwin")(
  "a coding job's temporary folder in its box on this Mac",
  { timeout: 30_000 },
  () => {
    afterEach(stopRunners);

    it("starts Python's multiprocessing Manager, whose Unix socket macOS caps at 104 bytes, in the job's own temporary folder", async () => {
      const { home, runner, ended } = mac("manager", { box: boxedJob });

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      const said = readFileSync(
        join(home, "Atlas", "coding-jobs", JOB, "state", "manager.txt"),
        "utf8",
      );
      const [given = "", ...rest] = said.trim().split("\n");
      const temp = given.replace(/^TMPDIR=/, "");
      expect(rest.at(-1)?.startsWith(`${temp}/pymp-`), said).toBe(true);
    });
  },
);

describe("a coding job's box profile", () => {
  const home = "/Users/dana";
  const folder = `${home}/Atlas/coding-jobs/job-0123456789abcdef01234567`;
  const readable = (agent: MacCodingAgent) =>
    readsFile(
      jobBoxProfile({
        folder,
        home,
        accountHome: home,
        atlasFolders: [`${home}/Library/Application Support/Atlas`, `${home}/.atlas`],
        programs: [],
        temp: "/private/var/folders/xy/T",
        ownTemp: "/private/tmp/atlas-0123456789ab",
        agent,
      }),
    );
  const agents = ["atlas", "claude_code", "codex"] as const;

  it("reads no place where keys and sign-ins are kept at any depth, a certificate bundle in one neither", () => {
    for (const agent of agents) {
      for (const path of [
        `${home}/Documents/old-mac/.aws/credentials`,
        `${home}/Documents/project/.ssh/config`,
        `/System/Volumes/Data${home}/Documents/old-mac/.AWS/credentials`,
        `/Volumes/Backup/Users/dana/.gnupg/pubring.kbx`,
        `${home}/Work/site/.docker/config.json`,
        `${home}/Work/site/.kube/config`,
        `${home}/Documents/old-mac/Library/Keychains/login.keychain-db`,
        `${home}/Documents/old-mac/Library/Application Support/Google/Chrome/Default/Cookies`,
        `${home}/Documents/project/.ssh/certifi/cacert.pem`,
      ]) {
        expect(readable(agent)(path), `${agent}: ${path}`).toBe(false);
      }
    }
  });

  it("reads a project's look-alikes and its certificate bundle, and keeps Docker's folder off-limits at home alone", () => {
    for (const agent of agents) {
      const reads = readable(agent);
      for (const path of [
        `${home}/Work/site/.docker/Dockerfile`,
        `${home}/Work/site/.sshrc`,
        `${home}/Work/my.aws/notes.md`,
        `${home}/Work/site/.venv/lib/python3.12/site-packages/certifi/cacert.pem`,
        `${folder}/repo/.env`,
      ]) {
        expect(reads(path), `${agent}: ${path}`).toBe(true);
      }
      for (const path of [
        `${home}/.docker/run/docker.sock`,
        `${home}/.kube/config`,
        `${home}/.azure/msal_token_cache.json`,
      ]) {
        expect(reads(path), `${agent}: ${path}`).toBe(false);
      }
    }
  });

  it("reads the keychain's files at home only for the user's Claude Code", () => {
    const keychain = `${home}/Library/Keychains/login.keychain-db`;

    expect(readable("claude_code")(keychain)).toBe(true);
    expect(readable("claude_code")(`/System/Volumes/Data${keychain}`)).toBe(true);
    expect(readable("atlas")(keychain)).toBe(false);
    expect(readable("codex")(keychain)).toBe(false);
  });

  it("reads no file named as a secret among the keychain's files, not for the user's Claude Code either", () => {
    for (const agent of agents) {
      for (const path of [
        `${home}/Library/Keychains/server.pem`,
        `${home}/Library/Keychains/certifi/cacert.pem`,
        `${home}/Library/Keychains/.env`,
      ]) {
        expect(readable(agent)(path), `${agent}: ${path}`).toBe(false);
      }
    }
  });
});

/** Whether a profile lets a path be read, as sandbox-exec decides: the last `file-read*` rule
 * whose regex or subpath matches wins, and `(allow default)` when none does. */
function readsFile(profile: string): (path: string) => boolean {
  const filter = /\((regex #"((?:[^"\\]|\\.)*)"|subpath "((?:[^"\\]|\\.)*)")\)/g;
  const rules = profile.split("\n").flatMap((line) => {
    const verdict = /^\((allow|deny) file-read\* /.exec(line)?.[1];
    if (verdict === undefined) return [];
    const matches = [...line.matchAll(filter)].map(([, , regex, subpath]) =>
      regex !== undefined
        ? (path: string) => new RegExp(regex.replace(/\\"/g, '"')).test(path)
        : (path: string) => {
            const root = (subpath ?? "").replace(/\\(.)/g, "$1");
            return path === root || path.startsWith(`${root}/`);
          },
    );
    return [{ allows: verdict === "allow", matches }];
  });
  return (path) =>
    rules.reduce(
      (allowed, rule) => (rule.matches.some((matches) => matches(path)) ? rule.allows : allowed),
      true,
    );
}

/** Removes the folders a boxed Chrome made since `since` in the user's temporary folder for its
 * single-instance socket, which the box keeps it from removing itself: those whose socket no
 * longer answers, so a Chrome of the user's started meanwhile keeps its own. One another Chrome
 * removed meanwhile, as it quit, is skipped. */
function removeStaleSingletons(since: number): void {
  const temp = realpathSync(tmpdir());
  for (const name of readdirSync(temp)) {
    const place = join(temp, name);
    if (!/^(com\.google\.Chrome|org\.chromium\.Chromium)\./.test(name)) continue;
    const found = statSync(place, { throwIfNoEntry: false });
    if (found === undefined || found.mtimeMs < since) continue;
    const answered = spawnSync("/usr/bin/nc", ["-U", join(place, "SingletonSocket")], {
      input: "",
      timeout: 2000,
    });
    if (answered.status !== 0) rmSync(place, { recursive: true, force: true });
  }
}

function dirnameOf(path: string): string {
  return path.slice(0, path.lastIndexOf("/"));
}

/** A word quoted for sh. */
function q(word: string): string {
  return `'${word.replace(/'/g, `'\\''`)}'`;
}
