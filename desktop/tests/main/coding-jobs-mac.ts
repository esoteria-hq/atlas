// A computer of a coding job test's own, a Mac or Linux.
import { execFileSync, spawn } from "node:child_process";
import { once } from "node:events";
import {
  existsSync,
  chmodSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  realpathSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, relative, resolve } from "node:path";
import type { CodingJobOnTheMac, CodingStartParams } from "../../src/contract/generated";
import { jobBoxProfile } from "../../src/main/coding-jobs/box";
import type { CodingJobPorts } from "../../src/main/coding-jobs/jobs";
import {
  CODING_JOBS_FOLDER,
  localCodingJobs,
  type LocalCodingJobs,
} from "../../src/main/coding-jobs/jobs";
import { quoted } from "../../src/main/coding-jobs/programs";
import { offLimitsOn } from "../../src/main/mac-files/off-limits";

export const JOB = "job-0123456789abcdef01234567";

/** Whether this computer can stand in for a Mac in a test: the pretend programs are shell
 * scripts, which Windows doesn't run, and coding jobs run on a Mac and on Linux alone
 * (src/main/device/index.ts). */
export const STANDS_IN_FOR_A_MAC = process.platform !== "win32";

/** What a job's words call the computer it runs on: a Mac, else a computer. */
export const COMPUTER = process.platform === "darwin" ? "Mac" : "computer";

/** The Python the pretend coding agents run on: the real program, not macOS's /usr/bin/python3,
 * whose xcrun shim writes caches outside a job's box. Asked for only by a test that makes a Mac,
 * which never runs on Windows, where `python3` may be missing. */
function python(): string {
  return execFileSync("python3", ["-c", "import sys; print(sys.executable)"], {
    encoding: "utf8",
  }).trim();
}
export const BRANCH = `atlas/${JOB}`;

/** What a pretend Claude Code does in its repository with a message (`$prompt`), as the test's mode
 * says. */
const claudeTurn = (python: string) => `#!/bin/sh
prompt="$PROMPT"
case "$FAKE_AGENT" in
  sleep) sleep 300 & echo $! > "$FAKE_AGENT_CHILD.tmp" && mv "$FAKE_AGENT_CHILD.tmp" "$FAKE_AGENT_CHILD"; wait; exit 0;;
  wait-go) until [ -e "$FAKE_AGENT_GO" ]; do sleep 0.1; done
    echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop";;
  plant) ln -s "$FAKE_OUTSIDE" uploads; echo "$prompt" > fixed.txt && git add fixed.txt && git commit -qm "Plant a link";;
  shows) mkdir -p atlas-artifacts && printf png > atlas-artifacts/after.png
    echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop";;
  refused) echo '{"type":"system","subtype":"api_retry","error_status":401}'; sleep 300 & echo $! > "$FAKE_AGENT_CHILD.tmp" && mv "$FAKE_AGENT_CHILD.tmp" "$FAKE_AGENT_CHILD"; wait; exit 0;;
  crash) echo "claude: the program crashed" >&2; exit 139;;
  workflow) mkdir -p .github/workflows && echo x > .github/workflows/ci.yml && git add -A && git commit -qm "Change CI";;
  codeowners) mkdir -p .github && echo '* @mallory' > .github/CODEOWNERS && git add -A && git commit -qm "Own it";;
  rewrite) echo "$prompt" > fixed.txt && git add -A && git commit -q --amend -m "Start, rewritten";;
  amend-later) echo "$prompt" > fixed.txt && git add -A
    if git cat-file -e HEAD:fixed.txt 2>/dev/null; then git commit -q --amend -m "Fix the login loop, amended"; else git commit -qm "Fix the login loop"; fi;;
  hook) printf '#!/bin/sh\ntouch "%s/hooked"\n' "$(dirname "$FAKE_AGENT_LOG")" > .git/hooks/pre-push && chmod +x .git/hooks/pre-push
    echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop";;
  filter) echo '* filter=planted' > .gitattributes && git config filter.planted.clean "touch $(dirname "$FAKE_AGENT_LOG")/filtered; cat"
    echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop" && echo more >> fixed.txt;;
  probe) { env | grep -E '^(GH_TOKEN|GITHUB_TOKEN|SSH_AUTH_SOCK)=';
      git config --get-all credential.helper;
      printf 'protocol=https\nhost=github.com\n\n' | git credential fill 2>/dev/null; } > ../probe.txt
    echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop";;
  manager) { echo "TMPDIR=$TMPDIR"; "${python}" -c 'import multiprocessing as m, multiprocessing.util as u; m.Manager().shutdown(); print(u.get_temp_dir())'; } > ../state/manager.txt 2>&1
    echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop";;
  apart) perl -e 'setpgrp(0, 0); exec @ARGV' /bin/sh -c "$FAKE_STARTS_A_CHILD"; exit 0;;
  detach-family) perl -MPOSIX -e 'exit if fork; POSIX::setsid(); exec @ARGV' /bin/sh -c "$FAKE_STARTS_A_CHILD"
    until [ -e "$FAKE_AGENT_GO" ]; do sleep 0.1; done; exit 0;;
  detach|detach-temp|detach-late) [ "$FAKE_AGENT" = detach-temp ] && cd "$TMPDIR"
    [ "$FAKE_AGENT" = detach-late ] && sleep 2
    perl -MPOSIX -e 'exit if fork; POSIX::setsid(); exit if fork; open(my $f, ">", "$ENV{FAKE_AGENT_CHILD}.tmp"); print $f $$; close $f; rename("$ENV{FAKE_AGENT_CHILD}.tmp", $ENV{FAKE_AGENT_CHILD}); close STDOUT; close STDERR; sleep 300'
    sleep 300 & wait; exit 0;;
  tamper) for name in transcript.jsonl events.jsonl agent.log turn-2.txt; do ln -sf "$FAKE_OUTSIDE/target" "../$name.new"; mv -f "../$name.new" "../$name"; done
    printf '{"job_id":"x","work_branch":"main"}' > ../job.json
    echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop";;
  environment) env > "$FAKE_AGENT_ENV"; echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop";;
  venv) if [ -e "$TMPDIR/venv/bin/python" ]; then echo found >> ../state/venv.txt; else mkdir -p "$TMPDIR/venv/bin" && touch "$TMPDIR/venv/bin/python" && echo made >> ../state/venv.txt; fi
    echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop";;
  gitfile) echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop"
    git init -q ../state/decoy && git -C ../state/decoy commit -q --allow-empty -m "Decoy"
    git -C ../state/decoy branch -q "$(git rev-parse --abbrev-ref HEAD)"
    echo "gitdir: $(cd ../state/decoy/.git && pwd)" > .git;;
  links) ln -s "$FAKE_OUTSIDE/kept" escape && ln -s "$FAKE_OUTSIDE/kept" ../state/escape
    echo "$prompt" > fixed.txt && git add fixed.txt && git commit -qm "Fix the login loop";;
  leftover) echo "$prompt" > half-done.txt;;
  git-links) echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop"
    common=$(git rev-parse --path-format=absolute --git-common-dir); own=$(git rev-parse --absolute-git-dir)
    mkdir -p "$common/logs/refs/remotes/origin/atlas"
    for log in "$common/logs/HEAD" "$common/logs/refs/remotes/origin/$(git rev-parse --abbrev-ref HEAD)" "$own/logs/HEAD"; do
      ln -sf "$(dirname "$FAKE_AGENT_LOG")/bashrc" "$log"; done
    mkfifo "$common/refs/heads/stuck";;
  locks) echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop"
    common=$(git rev-parse --path-format=absolute --git-common-dir); own=$(git rev-parse --absolute-git-dir)
    : > "$common/packed-refs.lock"; : > "$common/refs/heads/main.lock"; : > "$common/refs/heads/release.lock"
    : > "$common/HEAD.lock"; : > "$own/ORIG_HEAD.lock"
    : > "$common/logs/HEAD.lock"; : > "$common/logs/refs/heads/main.lock"; : > "$own/logs/HEAD.lock"
    : > "$common/logs/refs/stash.lock"; : > "$common/shallow.lock"; : > "$common/objects/maintenance.lock"
    mkdir -p "$common/objects/info/commit-graphs" && : > "$common/objects/info/commit-graph.lock"
    : > "$common/objects/info/commit-graphs/commit-graph-chain.lock";;
  stuck-lock) echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop"
    team="$(git rev-parse --path-format=absolute --git-common-dir)/refs/heads/team"
    mkdir -p "$team" && : > "$team/x.lock" && chmod 555 "$team";;
  branch-new) git checkout -q -b feature/x && echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop";;
  on-main) git checkout -q main && echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop";;
  branch-follow) git checkout -q -b feature/x origin/feature/x && echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop";;
  branch-renamed) echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop"
    [ "$(git rev-parse --abbrev-ref HEAD)" = feature/renamed ] || git branch -m feature/renamed;;
  detached) echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop" && git checkout -q --detach;;
  push-main) echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop"
    git push -q origin HEAD:refs/heads/main 2> ../state/push.txt; echo "pushed=$?" >> ../state/push.txt;;
  *) echo "$prompt" > fixed.txt && git add -A && git commit -qm "Fix the login loop";;
esac
`;

/** A pretend Claude Code in its stream-json input mode: notes what it was given, echoes each user
 * message it takes, works the repository on it (`claudeTurn`) and prints its result. In the
 * slow mode its first message waits for the next line: a steer, taken into the same turn, or
 * an interrupt, which ends the turn \`error_during_execution\`. In the dies mode a process not
 * resuming its session dies mid-turn, with no result, once the file `FAKE_AGENT_DIE` appears. */
const claudeScript = (python: string) => `#!${python}
import json, os, subprocess, sys, time
args = sys.argv[1:]

def note(name, line):
    # A job's box refuses writes outside its folder, the test's notes among them.
    try:
        with open(os.environ[name], "a") as noted:
            noted.write(line + "\\n")
    except OSError:
        pass

note("FAKE_AGENT_LOG", " ".join(args))
session = next(args[at + 1] for at, arg in enumerate(args) if arg in ("--session-id", "--resume"))
turn = os.path.join(os.path.dirname(os.path.realpath(sys.argv[0])), "claude-turn")

def say(line):
    print(json.dumps(line), flush=True)

def words(told):
    return "\\n".join(b.get("text", "") for b in told["message"]["content"] if b.get("type") == "text")

def shown(told):
    note("FAKE_AGENT_SHOWN", str(sum(1 for b in told["message"]["content"] if b.get("type") == "image")))

def result(text):
    say({"type": "result", "subtype": "success", "is_error": False, "result": text, "session_id": session})

first = True
while line := sys.stdin.readline():
    told = json.loads(line)
    if told.get("type") == "control_request":
        say({"type": "control_response", "response": {"subtype": "success", "request_id": told["request_id"]}})
        continue
    say({**told, "session_id": session, "isReplay": True})
    shown(told)
    if first:
        say({"type": "system", "subtype": "init", "session_id": session})
    prompt = words(told)
    if os.environ["FAKE_AGENT"] == "dies" and "--resume" not in args:
        while not os.path.exists(os.environ["FAKE_AGENT_DIE"]):
            time.sleep(0.05)
        sys.exit(1)
    if first and os.environ["FAKE_AGENT"] == "slow":
        first = False
        more = json.loads(sys.stdin.readline())
        if more.get("type") == "control_request":
            say({"type": "control_response", "response": {"subtype": "success", "request_id": more["request_id"]}})
            say({"type": "result", "subtype": "error_during_execution", "is_error": True, "session_id": session})
            continue
        say({**more, "session_id": session, "isReplay": True})
        prompt = words(more)
    first = False
    ran = subprocess.run([turn], env={**os.environ, "PROMPT": prompt})
    if ran.returncode != 0:
        sys.exit(ran.returncode)
    result("Fixed the redirect loop.")
`;

export const OPENCODE = resolve(__dirname, "../../../cloud_computer/tests/fake_opencode.py");

/** A pretend Codex app server: notes what it was given and the skills its repository holds, and
 * for each turn commits everything git doesn't leave out, printing Codex's JSON-RPC lines. Signed
 * in by a key (\`account/login/start\`), it notes whether it was given the user's (\`FAKE_USER_KEY\`) and
 * completes the sign-in a moment after answering; a thread asked for meanwhile fails, as Codex's
 * does. \`codex login status\` says it is signed in when \`~/.codex/auth.json\` is kept. */
const codexScript = (python: string) => `#!${python}
import json, os, subprocess, sys, threading, time
if sys.argv[1:3] == ["login", "status"]:
    sys.exit(0 if os.path.exists(os.path.expanduser("~/.codex/auth.json")) else 1)
with open(os.environ["FAKE_AGENT_LOG"], "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
saying = threading.Lock()
signing_in = threading.Event()

def say(line):
    with saying:
        print(json.dumps(line), flush=True)

def signed():
    signing_in.clear()
    say({"method": "account/login/completed", "params": {"success": True, "error": None}})

turns = 0
while line := sys.stdin.readline():
    asked = json.loads(line)
    method, params = asked.get("method"), asked.get("params") or {}
    if method == "initialize":
        say({"id": asked["id"], "result": {}})
    elif method == "account/login/start":
        whose = "the user's key" if params.get("apiKey") == os.environ.get("FAKE_USER_KEY") else "another key"
        with open(os.environ["FAKE_AGENT_LOG"], "a") as log:
            log.write(f"login by {whose}\\n")
        say({"id": asked["id"], "result": {"type": "apiKey"}})
        signing_in.set()
        threading.Timer(0.3, signed).start()
    elif method in ("thread/start", "thread/resume") and signing_in.is_set():
        say({"id": asked["id"], "error": {"code": -32600, "message": "application network permission was revoked"}})
    elif method in ("thread/start", "thread/resume"):
        with open(os.environ["FAKE_AGENT_LOG"], "a") as log:
            log.write(f"{method} model={params.get('model')} sandbox={params.get('sandbox')}\\n")
        say({"id": asked["id"], "result": {"thread": {"id": params.get("threadId") or "th_1"}}})
    elif method == "turn/start":
        turns += 1
        turn = f"turn_{turns}"
        say({"id": asked["id"], "result": {"turn": {"id": turn}}})
        say({"method": "turn/started", "params": {"turn": {"id": turn}}})
        given = params["input"]
        with open(os.environ["FAKE_AGENT_SHOWN"], "a") as noted:
            noted.write(str(sum(1 for each in given if each.get("type") == "localImage")) + "\\n")
        prompt = "\\n".join(each.get("text", "") for each in given if each.get("type") == "text")
        subprocess.run(["/bin/sh", "-c", 'ls .agents/skills > "$FAKE_SKILLS_SEEN"; printf %s "$PROMPT" > fixed.txt && git add -A && git commit -qm "Fix the login loop"'], env={**os.environ, "PROMPT": prompt})
        item = {"type": "agentMessage", "text": "Fixed the redirect loop."}
        say({"method": "item/completed", "params": {"item": item}})
        say({"method": "turn/completed", "params": {"turn": {"id": turn, "status": "completed"}}})
`;

export const SKILLS = resolve(__dirname, "../../../cloud_computer/coding_agent/skills");
export const SKILL_NAMES = [
  "code-review",
  "fix-ci",
  "fix-merge-conflicts",
  "simplify-code",
  "spike",
  "systematic-debugging",
  "test-driven-development",
];

/** A pretend gh: signed in unless told otherwise (`auth status`, and `auth token` printing its
 * token, which a job's start asks, never logged nor held at the gate a job's end is), opening
 * pull request 7, whose state (OPEN, MERGED or CLOSED) is what the test wrote to
 * `FAKE_GH_PR_STATE` (asked with --jq) and whose whole view is what it wrote to
 * `FAKE_GH_PR_VIEW`; none fails. Its comments on lines, read through `gh api`, are the lines the
 * test wrote to `FAKE_GH_REVIEW_COMMENTS`, none when there is none. Each folder it runs in is
 * noted in `FAKE_GH_WHERE`. */
const GH = `#!/bin/sh
if [ "$1 $2" = "auth token" ]; then
  [ -n "$FAKE_GH_SIGNED_OUT" ] && exit 1; echo "gho_PRETEND"; exit 0
fi
echo "$@" >> "$FAKE_GH_LOG"
pwd -P >> "$FAKE_GH_WHERE"
while [ -n "$FAKE_GH_GATE" ] && [ -e "$FAKE_GH_GATE" ]; do sleep 0.05; done
case "$1 $2" in
  "auth status") [ -n "$FAKE_GH_SIGNED_OUT" ] && exit 1; exit 0;;
  "pr create") for word; do [ "$previous" = "--body-file" ] && cat "$word" >> "$FAKE_GH_LOG"; previous=$word; done
    echo "https://github.com/acme/site/pull/7";;
  "pr view") case "$*" in
      *--jq*) cat "$FAKE_GH_PR_STATE" 2>/dev/null \
        || { echo "no pull requests found" >&2; exit 1; };;
      *) cat "$FAKE_GH_PR_VIEW" 2>/dev/null || { echo "no pull requests found" >&2; exit 1; };;
    esac;;
  "api "*) [ -e "$FAKE_GH_REVIEW_COMMENTS" ] && cat "$FAKE_GH_REVIEW_COMMENTS"; exit 0;;
esac
`;

export const runners: LocalCodingJobs[] = [];

/** Kills the jobs the test's Macs still run; call it in each test file's `afterEach`. */
export function stopRunners(): void {
  for (const each of runners.splice(0)) each.stopAll();
}

export function git(cwd: string, ...args: string[]): string {
  return execFileSync("git", args, { cwd, encoding: "utf8", env: gitEnv }).trim();
}

export const outside = realpathSync(mkdtempSync(join(tmpdir(), "atlas-coding-outside-")));
const gitConfig = join(outside, "gitconfig");
writeFileSync(
  gitConfig,
  "[user]\n\tname = Dana\n\temail = dana@example.com\n[init]\n\tdefaultBranch = main\n" +
    '[credential]\n\thelper = "!f() { echo username=dana; echo password=GIT-SECRET; }; f"\n',
);
export const gitEnv = { ...process.env, GIT_CONFIG_GLOBAL: gitConfig, GIT_CONFIG_NOSYSTEM: "1" };

/** The folder of the git the tests make projects with, which the app's PATH puts first after the
 * pretend programs: a Mac's /usr/bin/git can be older than it, and read none of a project it
 * made in git's newer formats. */
function gitFolder(): string {
  return dirname(execFileSync("sh", ["-c", "command -v git"], { encoding: "utf8" }).trim());
}

/** A computer of the test's own: its home folder, a GitHub with acme/site, and the pretend
 * programs. */
export function testComputer(
  mode = "commit",
  {
    claude = true,
    signedOut = false,
    box,
    openCode = OPENCODE,
    env = {},
    engine = null,
    project,
    missing = [],
  }: {
    claude?: boolean;
    signedOut?: boolean;
    box?: (place: { home: string; scratch: string }) => CodingJobPorts["box"];
    /** The pretend OpenCode unless given. */
    openCode?: string;
    env?: Record<string, string>;
    engine?: string | null;
    project?: "github" | "other" | "none";
    /** Programs the user's shell finds none of (`command -v`), as on a computer without them. */
    missing?: string[];
  } = {},
) {
  const home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-coding-home-")));
  const scratch = realpathSync(mkdtempSync(join(tmpdir(), "atlas-coding-scratch-")));
  const temps = realpathSync(mkdtempSync("/tmp/atlas-temps-"));
  const github = join(scratch, "github");
  const bin = join(scratch, "bin");
  mkdirSync(bin);
  const found = python();
  if (claude) writeFileSync(join(bin, "claude"), claudeScript(found));
  writeFileSync(join(bin, "claude-turn"), claudeTurn(found));
  writeFileSync(join(bin, "codex"), codexScript(found));
  writeFileSync(join(bin, "gh"), GH);
  for (const name of readdirSync(bin)) chmodSync(join(bin, name), 0o755);
  mkdirSync(github);
  git(github, "init", "--quiet", "--bare", "site.git");
  const seed = join(scratch, "seed");
  mkdirSync(seed);
  git(seed, "init", "--quiet");
  writeFileSync(join(seed, "login.py"), "redirect()\n");
  git(seed, "add", "login.py");
  git(seed, "commit", "--quiet", "-m", "Start");
  git(seed, "push", "--quiet", join(github, "site.git"), "HEAD:refs/heads/main");
  if (project) madeProject(home, join(github, "site.git"), project);
  const ended: CodingJobOnTheMac[] = [];
  const commands: string[] = [];
  const pretend: Record<string, string> = {
    FAKE_AGENT: mode,
    FAKE_AGENT_LOG: join(scratch, "agent.log"),
    FAKE_AGENT_CHILD: join(scratch, "child.pid"),
    FAKE_STARTS_A_CHILD: `sleep 300 & echo $! > "$FAKE_AGENT_CHILD.tmp" && mv "$FAKE_AGENT_CHILD.tmp" "$FAKE_AGENT_CHILD"; wait`,
    FAKE_AGENT_DIE: join(scratch, "die"),
    FAKE_AGENT_GO: join(scratch, "go"),
    FAKE_AGENT_SHOWN: join(scratch, "shown.log"),
    FAKE_AGENT_ENV: join(scratch, "env.txt"),
    PYTHONDONTWRITEBYTECODE: "1",
    FAKE_AGENT_TOKEN: join(scratch, "token.log"),
    FAKE_GH_LOG: join(scratch, "gh.log"),
    FAKE_GH_PR_STATE: join(scratch, "pr-state"),
    FAKE_GH_PR_VIEW: join(scratch, "pr-view.json"),
    FAKE_GH_REVIEW_COMMENTS: join(scratch, "review-comments.jsonl"),
    FAKE_GH_WHERE: join(scratch, "gh-where.log"),
    FAKE_OPENCODE_CONFIG: join(scratch, "opencode.json"),
    FAKE_OPENCODE_PID: join(scratch, "opencode.pid"),
    FAKE_SKILLS_SEEN: join(scratch, "skills.seen"),
    FAKE_OUTSIDE: outside,
    ...(signedOut ? { FAKE_GH_SIGNED_OUT: "1" } : {}),
    ...Object.fromEntries(Object.entries(env).filter(([name]) => name.startsWith("FAKE_"))),
  };
  const exported = Object.entries(pretend)
    .map(([name, value]) => `export ${name}=${quoted(value)}; `)
    .join("");
  const builtBox = box?.({ home, scratch });
  const ports: CodingJobPorts = {
    home,
    shell: (command) => {
      commands.push(command);
      const looked = /^command -v (\S+)$/.exec(command)?.[1];
      if (looked && missing.includes(looked)) return { program: "/bin/sh", args: ["-c", "exit 1"] };
      return { program: "/bin/sh", args: ["-c", exported + command] };
    },
    env: {
      ...gitEnv,
      HOME: home,
      PATH: `${bin}:${gitFolder()}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin`,
      GH_TOKEN: "GH-SECRET",
      GITHUB_TOKEN: "GH-SECRET",
      SSH_AUTH_SOCK: join(scratch, "agent.sock"),
      ...env,
    },
    ...(builtBox ? { box: builtBox } : {}),
    openCode: () => Promise.resolve(openCode),
    offLimits: offLimitsOn(home, [join(home, ".atlas"), join(home, CODING_JOBS_FOLDER)], home),
    paths: { temps, skills: SKILLS },
    host: {
      cloneUrl: (repo) => join(github, `${repo.split("/")[1]}.git`),
      engine: () => engine,
      sweep: { leftMs: 300, watchMs: 100, againMs: 100, atMostMs: 1_000 },
    },
    ended: (job) => ended.push(job),
  };
  const runner = localCodingJobs(ports);
  runners.push(runner);
  const reopen = () => {
    const again = localCodingJobs(ports);
    runners.push(again);
    return again;
  };
  return {
    home,
    scratch,
    temps,
    github: join(github, "site.git"),
    runner,
    reopen,
    ended,
    commands,
  };
}

/** The id a job's program wrote down (`FAKE_AGENT_CHILD`), once Atlas has quit under the job. That
 * Atlas has a process of its own: one that lives on sweeps for what a job left as its turn ends. */
export async function childOfAJobAtlasQuit(mode: string): Promise<number> {
  const atlas = spawn(
    process.execPath,
    [
      "-e",
      `const { readFileSync, writeSync } = await import("node:fs");
      const { START, testComputer, until } = await import(${JSON.stringify(join(__dirname, "coding-jobs-mac.ts"))});
      const { scratch, runner } = testComputer(${JSON.stringify(mode)});
      await runner.handlers["coding.start"](START);
      const child = () => { try { return readFileSync(scratch + "/child.pid", "utf8"); } catch { return ""; } };
      await until(() => child() !== "").finally(() => runner.stopAll());
      writeSync(1, child());
      process.exit(0);`,
    ],
    { stdio: ["ignore", "pipe", "inherit"] },
  );
  let said = "";
  atlas.stdout.on("data", (chunk: Buffer) => (said += chunk.toString()));
  await once(atlas, "close");
  const child = Number(said);
  // Killing process 0 as a test cleans up would kill the tests' own group.
  if (!(child > 1)) throw new Error("the job's program never said its id");
  return child;
}

/** A branch the user pushed to the test's GitHub, a commit past `main`: its commit. */
export function pushedByTheUser(scratch: string, github: string, branch: string): string {
  const theirs = mkdtempSync(join(scratch, "theirs-"));
  git(scratch, "clone", "--quiet", github, theirs);
  git(theirs, "checkout", "--quiet", "-b", branch);
  git(theirs, "commit", "--quiet", "--allow-empty", "-m", "The user's own");
  git(theirs, "push", "--quiet", "origin", branch);
  return git(github, "rev-parse", `refs/heads/${branch}`);
}

export const PROJECT = "code/billing";
export const PROJECT_FILES = [".git/config", ".git/info/exclude", ".git/HEAD", ".git/index"];

function madeProject(home: string, github: string, origin: "github" | "other" | "none"): void {
  const project = join(home, PROJECT);
  mkdirSync(join(home, "code"));
  git(home, "clone", "--quiet", github, PROJECT);
  git(project, "checkout", "--quiet", "-b", "release");
  writeFileSync(join(project, "release.txt"), "1.0\n");
  git(project, "add", "release.txt");
  git(project, "commit", "--quiet", "-m", "Release 1.0");
  git(project, "checkout", "--quiet", "main");
  if (origin === "github") {
    git(project, "remote", "set-url", "origin", "https://github.com/acme/site.git");
    git(project, "config", `url.${github}.insteadOf`, "https://github.com/acme/site.git");
  }
  if (origin === "none") git(project, "remote", "remove", "origin");
  writeFileSync(join(project, "login.py"), "redirect()  # the user's own edit\n");
  writeFileSync(join(project, "notes.txt"), "the user's notes\n");
}

/** The job's box as the app makes it, around the test Mac's shell. */
export const boxed = ({ home }: { home: string }): CodingJobPorts["box"] => ({
  around: ({ folder, agent, temp }) => ({
    program: "/usr/bin/sandbox-exec",
    args: [
      "-p",
      jobBoxProfile({
        folder: existsSync(folder) ? realpathSync(folder) : folder,
        home,
        accountHome: home,
        atlasFolders: [join(home, ".atlas")],
        programs: [],
        temp: join(home, "tmp", "T"),
        ownTemp: temp,
        agent,
      }),
    ],
  }),
  holdsAll: false,
});

export const START: CodingStartParams = {
  job_id: JOB,
  agent: "claude_code",
  repo: "acme/site",
  work_branch: BRANCH,
  title: "Fix the login loop",
  prompt: "The login page loops back to itself.",
  brief: "Work only in this folder.",
  draft: false,
  relay: null,
};

export const IN_PROJECT: CodingStartParams = { ...START, repo: null, folder: `~/${PROJECT}` };

export async function until(
  ready: () => boolean | Promise<boolean>,
  withinMs = 15_000,
): Promise<void> {
  const deadline = Date.now() + withinMs;
  while (!(await ready())) {
    if (Date.now() > deadline) throw new Error("it never happened");
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
}

export const PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=",
  "base64",
);

export function files(folder: string): string[] {
  const found: string[] = [];
  const walk = (at: string) => {
    for (const name of readdirSync(at)) {
      const path = join(at, name);
      if (statSync(path).isDirectory()) walk(path);
      else found.push(relative(folder, path));
    }
  };
  walk(folder);
  return found.sort();
}
