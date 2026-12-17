// The Code workspace: the landing that starts a direct coding session, one session's single
// thread (activity folded into calm lines, a permission ask in place, its one composer), the Diff
// Drawer with clean per-file cards, line comments, its Commit / Push & PR footer, and the ⋯ menu.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CodingJobCard, CodingJobEntry } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { CodeWorkspacePage } from "../../src/renderer/app/code/CodeWorkspacePage";
import { parsePatch } from "../../src/renderer/app/code/diff-parse";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";

const TITLE = "Harden OAuth callback";
const SESSION = "chat-oauth";

const PATCH = [
  "diff --git a/src/oauth.ts b/src/oauth.ts",
  "index 3b18e51..a9c4f02 100644",
  "--- a/src/oauth.ts",
  "+++ b/src/oauth.ts",
  "@@ -10,3 +10,3 @@ export function callback(req) {",
  " const state = readState();",
  "-if (!state) return;",
  "+if (!state || !verifyState(state)) throw new OAuthStateError();",
  " return finish(state);",
  "diff --git a/tests/oauth.test.ts b/tests/oauth.test.ts",
  "index 77aa001..88bb002 100644",
  "--- a/tests/oauth.test.ts",
  "+++ b/tests/oauth.test.ts",
  "@@ -1,2 +1,4 @@",
  " import { verifyState } from '../src/oauth';",
  "-expect(ok).toBe(true);",
  "+expect(verifyState('bad')).toBe(false);",
  "+expect(verifyState('good')).toBe(true);",
  "+expect(verifyState('')).toBe(false);",
  "",
].join("\n");

const DONE_WORK: CodingJobEntry[] = [
  { role: "user", text: "Harden the OAuth callback's state check." },
  {
    role: "assistant",
    text: "",
    steps: [
      { tool: "read_file", status: "completed", title: "src/oauth.ts" },
      { tool: "read_file", status: "completed", title: "tests/oauth.test.ts" },
    ],
  },
  {
    role: "assistant",
    text: "",
    steps: [
      { tool: "edit_file", status: "completed", title: "src/oauth.ts" },
      {
        tool: "bash",
        status: "completed",
        title: "pytest tests/test_oauth.py",
        output: "4 passed in 0.12s",
      },
    ],
  },
  { role: "assistant", text: "I added **HMAC verification** for the OAuth state.", steps: [] },
];

const jobCard = (extra: Partial<CodingJobCard> = {}): CodingJobCard => ({
  id: "job-1",
  session_id: SESSION,
  title: TITLE,
  agent: "Pi",
  where: "mac",
  computer: "Mac",
  project: "esoteria/atlas",
  state: "done",
  branch: "fix/oauth",
  changes: { added: 4, removed: 2, files: 2 },
  started_at: 1_791_550_000,
  ...extra,
});

let unmount: (() => void) | null = null;

afterEach(() => {
  unmount?.();
  unmount = null;
  sessionStorage.clear();
  Reflect.deleteProperty(window, "atlas");
  vi.unstubAllGlobals();
});

/** Opens the Code workspace alone over `engine`, on job `id` or on its landing. */
function openCode(engine: FakeEngine, id: string | null = null) {
  vi.stubGlobal("WebSocket", engine.WebSocket);
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
  const client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  client.start();
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const navigator = createNavigator("code");
  if (id) navigator.go("code", { id });
  else navigator.go("code");
  const rendered = render(
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>
        <NavigatorContext value={navigator}>
          <CodeWorkspacePage />
        </NavigatorContext>
      </EngineContext>
    </QueryClientProvider>,
  );
  unmount = () => {
    rendered.unmount();
    client.close();
  };
  return { user: userEvent.setup(), navigator };
}

function engineWithJob(extra: Partial<CodingJobCard> = {}, entries = DONE_WORK): FakeEngine {
  const engine = new FakeEngine();
  engine.seed(SESSION, [["rep", "Harden OAuth callback"]], TITLE);
  engine.codingJobs.launch(jobCard(extra));
  engine.codingJobs.work.set("job-1", { entries, summary: "Verified OAuth state with HMAC." });
  engine.codingJobs.diffs.set("job-1", {
    files: [
      { path: "src/oauth.ts", added: 1, removed: 1, binary: false },
      { path: "tests/oauth.test.ts", added: 3, removed: 1, binary: false },
    ],
    patch: PATCH,
    truncated: false,
  });
  engine.codingHarnesses.custom = [
    {
      id: "hermes",
      name: "Hermes",
      command: "hermes",
      args: ["acp"],
      stateDirs: [".hermes"],
      model: null,
    },
  ];
  return engine;
}

const thread = () => screen.getByRole("list", { name: "Coding thread" });
const drawer = () => screen.getByRole("complementary", { name: "Changes" });

describe("diff-parse", () => {
  it("reads a git patch into files and numbered lines, leaving git's plumbing out", () => {
    const files = parsePatch(PATCH);
    expect(files.map((file) => [file.path, file.added, file.removed])).toEqual([
      ["src/oauth.ts", 1, 1],
      ["tests/oauth.test.ts", 3, 1],
    ]);
    const [hunk] = files[0]?.hunks ?? [];
    expect(hunk?.header).toBe("export function callback(req) {");
    expect(hunk?.lines).toEqual([
      { kind: "ctx", oldLine: 10, newLine: 10, text: "const state = readState();" },
      { kind: "del", oldLine: 11, newLine: null, text: "if (!state) return;" },
      {
        kind: "add",
        oldLine: null,
        newLine: 11,
        text: "if (!state || !verifyState(state)) throw new OAuthStateError();",
      },
      { kind: "ctx", oldLine: 12, newLine: 12, text: "return finish(state);" },
    ]);
    const everyLine = files.flatMap((file) => file.hunks.flatMap((each) => each.lines));
    expect(
      everyLine.some((line) => /^(diff --git|index |--- a\/|\+\+\+ b\/)/.test(line.text)),
    ).toBe(false);
  });

  it("marks new, deleted, renamed and binary files", () => {
    const files = parsePatch(
      [
        "diff --git a/new.txt b/new.txt",
        "new file mode 100644",
        "--- /dev/null",
        "+++ b/new.txt",
        "@@ -0,0 +1 @@",
        "+hello",
        "diff --git a/gone.txt b/gone.txt",
        "deleted file mode 100644",
        "--- a/gone.txt",
        "+++ /dev/null",
        "@@ -1 +0,0 @@",
        "-bye",
        "diff --git a/old.ts b/moved.ts",
        "similarity index 100%",
        "rename from old.ts",
        "rename to moved.ts",
        "diff --git a/logo.png b/logo.png",
        "Binary files a/logo.png and b/logo.png differ",
      ].join("\n"),
    );
    expect(files.map((file) => [file.path, file.status, file.binary])).toEqual([
      ["new.txt", "added", false],
      ["gone.txt", "deleted", false],
      ["moved.ts", "renamed", false],
      ["logo.png", "modified", true],
    ]);
    expect(files[2]?.oldPath).toBe("old.ts");
  });
});

describe("the Code workspace landing", () => {
  it("picks a recent repo by its chip and starts a direct session, opening it", async () => {
    const engine = engineWithJob();
    engine.codingJobs.projects = [
      { name: "atlas-calc", path: "/Users/me/atlas-calc", branch: "main", repo: null },
    ];
    engine.codingJobs.repositories = ["esoteria/atlas"];
    const { user, navigator } = openCode(engine);

    expect(
      await screen.findByRole("heading", { name: "What should we build?" }),
    ).toBeInTheDocument();
    const chips = await screen.findByRole("group", { name: "Recent projects" });
    const calc = await within(chips).findByRole("button", { name: /atlas-calc/ });
    expect(within(chips).getByRole("button", { name: /esoteria\/atlas/ })).toBeInTheDocument();
    await user.click(calc);
    expect(calc).toHaveAttribute("aria-pressed", "true");

    const box = screen.getByRole("textbox", { name: "Describe what to build" });
    expect(box).toHaveAttribute("placeholder", "Ask anything, @ to mention files, / for skills");
    expect(await screen.findByRole("button", { name: "Model and reasoning effort" })).toBeVisible();
    expect(await screen.findByRole("button", { name: "Model usage" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Dictate" })).toBeVisible();

    const shield = screen.getByRole("button", { name: "Coding approval mode" });
    await user.click(shield);
    const modes = await screen.findByRole("radiogroup", { name: "Coding approval mode" });
    expect(within(modes).getByRole("radio", { name: "Auto-approve" })).toBeVisible();
    expect(within(modes).getByRole("radio", { name: "Ask before edits" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    await user.click(within(modes).getByRole("radio", { name: "Plan only" }));
    expect(shield).toHaveAttribute("data-mode", "plan");

    const footer = screen.getByRole("group", { name: "Session details" });
    expect(
      within(footer).getByRole("button", { name: "Repository: atlas-calc · Worktree" }),
    ).toBeVisible();

    await user.type(box, "Add a square root key{Enter}");

    await waitFor(() => expect(engine.codingJobs.directStarts).toHaveLength(1));
    expect(engine.codingJobs.directStarts[0]).toMatchObject({
      prompt: "Add a square root key",
      folder: "/Users/me/atlas-calc",
      workspace_mode: "worktree",
      mode: "plan",
    });
    const started = engine.codingJobs.cards.at(-1);
    await waitFor(() => expect(navigator.$nav.get().id).toBe(started?.id));
    expect(await screen.findByRole("heading", { name: "Add a square root key" })).toBeVisible();
    expect(screen.getAllByRole("textbox")).toHaveLength(1);
  });

  it("asks for a repo before starting when none is picked", async () => {
    const engine = engineWithJob();
    const { user } = openCode(engine);
    const box = await screen.findByRole("textbox", { name: "Describe what to build" });
    await user.type(box, "Build something{Enter}");
    expect(engine.codingJobs.directStarts).toHaveLength(0);
    expect(box).toHaveValue("Build something");
  });

  it("picks repo, workspace mode, harness, + menu, and inline mic on the landing", async () => {
    const engine = engineWithJob();
    engine.codingJobs.projects = [
      { name: "atlas-calc", path: "/Users/me/atlas-calc", branch: "main", repo: null },
    ];
    engine.codingJobs.repositories = ["esoteria/atlas"];
    const { user } = openCode(engine);
    const stop = vi.fn(async () => "and add tests");
    const dictate = vi.fn(async () => ({ stop, cancel: vi.fn() }));
    Reflect.set(window.atlas, "voice", { dictate, compose: vi.fn() });

    const box = await screen.findByRole("textbox", { name: "Describe what to build" });
    await user.click(screen.getByRole("button", { name: "Add attachment or skill" }));
    expect(await screen.findByRole("menuitem", { name: /Insert skill/ })).toBeVisible();
    expect(screen.getByRole("menuitem", { name: /Mention file/ })).toBeVisible();
    expect(screen.queryByRole("menuitem", { name: "Attach file or image" })).toBeNull();
    await user.keyboard("{Escape}");

    const footer = screen.getByRole("group", { name: "Session details" });
    await user.click(within(footer).getByRole("button", { name: "Pick a repo" }));
    const popover = await screen.findByRole("dialog", { name: "Repository and workspace" });
    await user.click(
      within(within(popover).getByRole("radiogroup", { name: "Workspace" })).getByRole("radio", {
        name: "Direct",
      }),
    );
    await user.click(within(popover).getByRole("button", { name: /atlas-calc/ }));
    expect(
      within(footer).getByRole("button", { name: "Repository: atlas-calc · Direct" }),
    ).toBeVisible();

    await user.click(within(footer).getByRole("button", { name: /^Coding harness:/ }));
    await user.click(await screen.findByRole("menuitemradio", { name: "Hermes" }));
    expect(within(footer).getByRole("button", { name: "Coding harness: Hermes" })).toBeVisible();

    await user.type(box, "Refactor parser");
    await user.click(screen.getByRole("button", { name: "Dictate" }));
    await user.click(await screen.findByRole("button", { name: "Stop dictating" }));
    await waitFor(() => expect(box).toHaveValue("Refactor parser and add tests"));
    await user.type(box, "{Enter}");

    await waitFor(() => expect(engine.codingJobs.directStarts).toHaveLength(1));
    expect(engine.codingJobs.directStarts[0]).toMatchObject({
      prompt: "Refactor parser and add tests",
      folder: "/Users/me/atlas-calc",
      workspace_mode: "direct",
      agent: "acp:hermes",
      mode: "build",
    });
  });
});

describe("a coding session's thread", () => {
  it("shows one calm thread: the ask, folded activity, the answer, and one composer", async () => {
    const engine = engineWithJob();
    const { user } = openCode(engine, "job-1");

    expect(await screen.findByRole("heading", { name: TITLE })).toBeVisible();
    const head = screen.getByRole("banner");
    expect(within(head).getByText("esoteria/atlas")).toBeInTheDocument();
    expect(within(head).getByText("fix/oauth")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Done");

    const footer = screen.getByRole("group", { name: "Session details" });
    expect(within(footer).getByText("This computer")).toBeVisible();
    expect(within(footer).getByText("esoteria/atlas")).toBeVisible();
    expect(within(footer).getByText("fix/oauth")).toBeVisible();
    expect(within(footer).getByRole("button", { name: "Coding harness: Pi" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Coding approval mode" })).toBeNull();
    expect(await screen.findByRole("button", { name: "Model and reasoning effort" })).toBeVisible();
    expect(await screen.findByRole("button", { name: "Model usage" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Dictate" })).toBeVisible();

    const list = thread();
    expect(within(list).getByText("Harden the OAuth callback's state check.")).toBeVisible();
    expect(within(list).getByText("HMAC verification")).toBeVisible();
    expect(list).not.toHaveTextContent(/Started Pi/);
    expect(screen.queryByRole("button", { name: "Steps" })).toBeNull();

    // The two runs of tool calls, back to back, fold into one line.
    const groups = within(list).getAllByRole("region", { name: "Agent activity" });
    expect(groups).toHaveLength(1);
    const fold = within(groups[0] as HTMLElement).getByRole("button", { expanded: false });
    expect(fold).toHaveTextContent("Worked · Explored 2 files, edited 1, ran 1 command");
    expect(within(groups[0] as HTMLElement).queryByRole("list", { name: "Its steps" })).toBeNull();

    await user.click(fold);
    expect(fold).toHaveAttribute("aria-expanded", "true");
    expect(fold).toHaveTextContent("Hide");
    const steps = within(groups[0] as HTMLElement).getByRole("list", { name: "Its steps" });
    expect(within(steps).getAllByRole("listitem")).toHaveLength(4);
    expect(within(steps).getByText("pytest tests/test_oauth.py")).toBeVisible();
    expect(within(steps).queryByText("4 passed in 0.12s")).toBeNull();
    await user.click(
      within(steps).getByRole("button", { name: "Show output of pytest tests/test_oauth.py" }),
    );
    expect(within(steps).getByText("4 passed in 0.12s")).toBeVisible();

    expect(screen.getAllByRole("textbox")).toHaveLength(1);
    expect(screen.getByRole("textbox", { name: "Message the coding agent" })).toBeVisible();
  });

  it("streams live progress, asks for permission in place, and steers from the one composer", async () => {
    const engine = engineWithJob({ state: "working", changes: null }, [
      { role: "user", text: "Harden the OAuth callback's state check." },
    ]);
    engine.codingJobs.repoFiles = ["src/oauth.ts", "tests/oauth.test.ts"];
    const { user } = openCode(engine, "job-1");
    expect(await screen.findByRole("heading", { name: TITLE })).toBeVisible();
    await waitFor(() => expect(engine.calls).toContain("session.resume"));

    await act(async () => {
      engine.codingJobs.progress(
        "job-1",
        [
          { role: "user", text: "Harden the OAuth callback's state check." },
          {
            role: "assistant",
            text: "",
            steps: [
              { tool: "read_file", status: "completed", title: "src/oauth.ts" },
              { tool: "read_file", status: "completed", title: "src/state.ts" },
              { tool: "read_file", status: "completed", title: "src/hmac.ts" },
              { tool: "edit_file", status: "completed", title: "src/oauth.ts" },
              { tool: "edit_file", status: "completed", title: "src/state.ts" },
              { tool: "bash", status: "running", title: "pytest tests/test_oauth.py" },
            ],
          },
        ],
        {
          request_id: "perm-1",
          tool: "bash",
          title: "Run pytest tests/test_oauth.py",
          command: "pytest tests/test_oauth.py",
        },
      );
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    const fold = await within(thread()).findByRole("button", { expanded: false });
    expect(fold).toHaveTextContent("Working · Read 3 files, edited 2, running tests…");
    const ask = await screen.findByRole("region", { name: "Permission required" });
    expect(ask).toHaveTextContent("Run pytest tests/test_oauth.py");
    expect(screen.getByRole("status")).toHaveTextContent("Needs approval");
    await user.click(within(ask).getByRole("button", { name: "Allow for session" }));
    await waitFor(() =>
      expect(engine.codingJobs.permissionReplies).toEqual([
        { jobId: "job-1", requestId: "perm-1", decision: "allow_always" },
      ]),
    );
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Permission required" })).toBeNull(),
    );

    const box = screen.getByRole("textbox", { name: "Message the coding agent" });
    await user.type(box, "Also cover @oau");
    const options = await screen.findByRole("listbox", { name: "Mention suggestions" });
    await user.click(await within(options).findByRole("option", { name: /src\/oauth\.ts/ }));
    expect(box).toHaveValue("Also cover @src/oauth.ts ");
    await user.type(box, "{Enter}");
    await waitFor(() => expect(engine.codingJobs.replies).toHaveLength(1));
    expect(engine.codingJobs.replies[0]).toEqual({
      jobId: "job-1",
      text: "Also cover @src/oauth.ts",
      mode: "steer",
    });
    expect(box).toHaveValue("");
    expect(within(thread()).getByText("Also cover @src/oauth.ts")).toBeVisible();
  });
});

describe("the Diff Drawer", () => {
  it("opens from Diff or a file chip with clean per-file cards and no git plumbing", async () => {
    const engine = engineWithJob();
    const { user } = openCode(engine, "job-1");
    expect(await screen.findByRole("heading", { name: TITLE })).toBeVisible();

    const diffKey = screen.getByRole("button", { name: /^Diff/ });
    expect(diffKey).toHaveTextContent("Diff +4 −2");
    expect(screen.queryByRole("complementary", { name: "Changes" })).toBeNull();

    const strip = await within(thread()).findByRole("group", { name: "Changed files" });
    const chip = await within(strip).findByRole("button", { name: /oauth\.test\.ts/ });
    expect(chip).toHaveTextContent("oauth.test.ts+3 −1");
    await user.click(chip);

    expect(drawer()).toHaveTextContent("Changes · 2 files");
    const files = within(drawer()).getAllByRole("region");
    expect(files.map((file) => file.getAttribute("aria-label"))).toEqual([
      "src/oauth.ts",
      "tests/oauth.test.ts",
    ]);
    const oauth = await within(drawer()).findByRole("region", { name: "src/oauth.ts" });
    expect(within(oauth).getByRole("button", { expanded: true })).toHaveTextContent(
      "src/oauth.ts+1−1",
    );
    expect(
      within(oauth).getByText("if (!state || !verifyState(state)) throw new OAuthStateError();"),
    ).toBeVisible();
    const text = drawer().textContent ?? "";
    expect(text).not.toMatch(/diff --git/);
    expect(text).not.toMatch(/index [0-9a-f]+\.\.[0-9a-f]+/);
    expect(text).not.toMatch(/--- a\//);
    expect(text).not.toMatch(/\+\+\+ b\//);
    expect(text).not.toMatch(/@@/);

    await user.click(within(oauth).getByRole("button", { expanded: true }));
    expect(within(oauth).queryByText(/verifyState\(state\)/)).toBeNull();

    await user.click(within(drawer()).getByRole("button", { name: "Close changes" }));
    expect(screen.queryByRole("complementary", { name: "Changes" })).toBeNull();
    await user.click(diffKey);
    expect(drawer()).toBeInTheDocument();
    expect(diffKey).toHaveAttribute("aria-pressed", "true");
  });

  it("sends a comment on a line to the thread", async () => {
    const engine = engineWithJob();
    const { user } = openCode(engine, "job-1");
    await user.click(await screen.findByRole("button", { name: /^Diff/ }));

    await user.click(
      await within(drawer()).findByRole("button", { name: "Comment on src/oauth.ts:11" }),
    );
    const form = within(drawer()).getByRole("form", { name: "Comment on src/oauth.ts:11" });
    expect(form).toHaveTextContent("Comment on src/oauth.ts:11");
    await user.type(within(form).getByLabelText("Review comment"), "Use a typed error here.");
    await user.click(within(form).getByRole("button", { name: "Send to thread" }));

    await waitFor(() => expect(engine.codingJobs.replies).toHaveLength(1));
    const sent = engine.codingJobs.replies[0];
    expect(sent?.mode).toBe("queue");
    expect(sent?.text).toContain("`src/oauth.ts:11`");
    expect(sent?.text).toContain("if (!state || !verifyState(state))");
    expect(sent?.text).toContain("Use a typed error here.");
    await waitFor(() =>
      expect(within(drawer()).queryByRole("form", { name: /Comment on/ })).toBeNull(),
    );
  });

  it("commits, pushes and opens a PR from its footer", async () => {
    const engine = engineWithJob();
    const { user } = openCode(engine, "job-1");
    await user.click(await screen.findByRole("button", { name: /^Diff/ }));
    const footer = within(drawer()).getByRole("group", { name: "Change actions" });
    expect(footer).toHaveTextContent("fix/oauth");

    await user.click(within(footer).getByRole("button", { name: "Commit" }));
    await user.type(within(drawer()).getByLabelText("Commit message"), "Harden OAuth state");
    await user.click(within(drawer()).getByRole("button", { name: "Commit changes" }));
    await waitFor(() =>
      expect(engine.codingJobs.gitActions).toContainEqual({
        jobId: "job-1",
        action: "commit",
        message: "Harden OAuth state",
      }),
    );

    await user.click(within(footer).getByRole("button", { name: "Push & PR" }));
    await waitFor(() =>
      expect(engine.codingJobs.gitActions).toContainEqual({
        jobId: "job-1",
        action: "push_pr",
        message: undefined,
      }),
    );
    expect(await within(footer).findByRole("link", { name: "View PR" })).toHaveAttribute(
      "href",
      "https://github.com/esoteria/atlas/pull/999",
    );
  });
});

describe("the session's head", () => {
  it("opens the editor, and keeps hand-off, Save as skill and Open folder in its ⋯ menu", async () => {
    const engine = engineWithJob();
    const { user, navigator } = openCode(engine, "job-1");
    expect(await screen.findByRole("heading", { name: TITLE })).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Open in Editor" }));
    await waitFor(() =>
      expect(engine.codingJobs.gitActions).toContainEqual({
        jobId: "job-1",
        action: "open_editor",
        message: undefined,
      }),
    );

    const more = screen.getByRole("button", { name: "More session actions" });
    await user.click(more);
    expect(screen.queryByRole("menuitem", { name: "Stop" })).toBeNull();
    await user.click(await screen.findByRole("menuitem", { name: "Open folder" }));
    await waitFor(() => expect(engine.codingJobs.openedFolders).toEqual(["job-1"]));

    await user.click(more);
    await user.click(await screen.findByRole("menuitem", { name: "Save as skill" }));
    const skill = await screen.findByRole("form", { name: "Save as skill" });
    expect(within(skill).getByLabelText("Skill name")).toHaveValue("harden-oauth-callback");
    expect(within(skill).getByLabelText("Description")).toHaveValue(TITLE);
    expect(within(skill).getByLabelText("Instructions")).toHaveValue(
      "Verified OAuth state with HMAC.",
    );
    await user.click(within(skill).getByRole("button", { name: "Save skill" }));
    await waitFor(() =>
      expect(
        engine.skills.entries.some((each) => each.id === "personal:harden-oauth-callback"),
      ).toBe(true),
    );
    await waitFor(() => expect(screen.queryByRole("form", { name: "Save as skill" })).toBeNull());

    await user.click(more);
    await user.click(await screen.findByRole("menuitem", { name: "Hand off to another harness" }));
    await user.click(await screen.findByRole("menuitem", { name: "Hermes" }));
    await waitFor(() =>
      expect(engine.codingJobs.handoffs).toEqual([
        { jobId: "job-1", targetAgent: "acp:hermes", model: undefined },
      ]),
    );
    const next = engine.codingJobs.cards.at(-1);
    await waitFor(() => expect(navigator.$nav.get().id).toBe(next?.id));
  });

  it("stops a working session from the ⋯ menu", async () => {
    const engine = engineWithJob({ state: "working" });
    const { user } = openCode(engine, "job-1");
    expect(await screen.findByRole("heading", { name: TITLE })).toBeVisible();
    expect(screen.getByRole("status")).toHaveTextContent("Working");
    await user.click(screen.getByRole("button", { name: "More session actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Stop" }));
    await waitFor(() => expect(engine.codingJobs.stopped).toEqual(["job-1"]));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Stopped"));
  });
});
