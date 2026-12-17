// The coding job card: under
// the words of the latest message that lists the job, which it never replaces, so it shows once; the coding agent and its kind
// on the top line, its state in the pill, where it runs, its Repository or "New project", a branch
// that reads as words, its change counts, its pull request's state and View PR, the files it saved,
// Stop while it works (sent once per press) and Open, which shows its work beside the chat. Several
// jobs in one message are one card of rows, each with Stop while it works. It asks nothing, carries
// no Grow, Save or Answer tag, and follows the job live without holding the chat's working line.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, onTestFinished, vi } from "vitest";
import type { CodingJobCard, CodingJobState, HistoryPart } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { engineDoes, messageBox, openFromRail, openSessionPage } from "./open-session";

const TITLE = "Fix the login loop";
const MESSAGE = "I've handed the login fix to Atlas's coding agent. I'll tell you when it's done.";
const PR = "https://github.com/northwind/site/pull/42";

const job = (sessionId: string, more: Partial<CodingJobCard> = {}): CodingJobCard => ({
  id: "job-1",
  session_id: sessionId,
  title: TITLE,
  agent: "Atlas's coding agent",
  where: "cloud_computer",
  project: "northwind/site",
  state: "starting",
  branch: null,
  started_at: 1_791_550_000,
  ...more,
});

const ENDED = "The login fix is done and its pull request is open.";

const theCard = (name = TITLE) => screen.findByRole("region", { name });
const pill = (card: HTMLElement) => within(card).getAllByRole("status")[0];
const cardsUnder = (words: string) => {
  const message = screen.getByText(words).closest<HTMLElement>("[data-msgrow]");
  return message ? within(message).queryAllByRole("region").map(nameOf) : [];
};
const nameOf = (card: HTMLElement) => card.getAttribute("aria-label") ?? "";
const listing = (content: string, jobs: string[]): HistoryPart => ({
  kind: "message",
  tool_call_id: content,
  type: "text",
  content,
  images: [],
  attachment: null,
  voice_memo: false,
  coding_jobs: jobs,
});

async function launched({
  jobs,
  listed,
}: { jobs?: Partial<CodingJobCard>[]; listed?: string[] } = {}) {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Fix the login loop in our site's repo{Enter}");
  const run = await engine.nextRun();
  const started = (jobs ?? [{}]).map((more) => job(run.sessionId, more));
  await engineDoes(() => {
    for (const each of started) engine.codingJobs.launch(each);
    run.send(MESSAGE, { callId: "said", codingJobs: listed ?? started.map((each) => each.id) });
    run.complete(MESSAGE);
  });
  return { engine, user, run };
}

describe("the coding job card", () => {
  it("sits under the words of the message listing the job, never by itself", async () => {
    await launched({ jobs: [{ changes: { added: 0, removed: 0, files: 0 } }] });

    const card = await theCard();
    const message = card.closest<HTMLElement>("[data-msgrow]");
    expect(message && within(message).getByText(MESSAGE)).toBeTruthy();
    expect(card.querySelector("[data-card-top]")).toHaveTextContent(
      "Atlas's coding agent · Coding job",
    );
    expect(pill(card)).toHaveTextContent("Starting");
    expect(card).toHaveTextContent("On the cloud computer");
    expect(card).toHaveTextContent("northwind/site");
    expect(card).not.toHaveTextContent(/PR ·|files/);
    expect(within(card).getByRole("button", { name: "Stop" })).toBeEnabled();
    expect(within(card).getByRole("button", { name: "Open" })).toBeEnabled();
    expect(card).not.toHaveTextContent(/Grow|Save|Answer/);
    expect(within(card).queryByRole("link")).toBeNull();
  });

  it("moves the job's card to the latest message that lists it, so it shows once", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Fix the login loop in our site's repo{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      engine.codingJobs.launch(job(run.sessionId, { state: "working" }));
      run.send(MESSAGE, { codingJobs: ["job-1"] });
    });
    await theCard();
    expect(cardsUnder(MESSAGE)).toEqual([TITLE]);

    await engineDoes(() => {
      engine.codingJobs.move("job-1", "done");
      run.send(ENDED, { codingJobs: ["job-1"] });
      run.complete();
    });

    await waitFor(() => expect(cardsUnder(ENDED)).toEqual([TITLE]));
    expect(cardsUnder(MESSAGE)).toEqual([]);
    expect(screen.getAllByRole("region", { name: TITLE })).toHaveLength(1);
  });

  it("keeps under an earlier reply's message only the jobs no later message lists", async () => {
    const { engine, user } = await launched({
      jobs: [
        { id: "job-a", title: "Fix: redirect", state: "working" },
        { id: "job-b", title: "Fix: cookie", state: "working" },
      ],
    });
    expect(await theCard("2 coding jobs")).toBeInTheDocument();

    await user.type(messageBox(), "Is the cookie fix done?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      engine.codingJobs.move("job-b", "done");
      run.send(ENDED, { codingJobs: ["job-b"] });
      run.complete();
    });

    await waitFor(() => expect(cardsUnder(ENDED)).toEqual(["Fix: cookie"]));
    expect(cardsUnder(MESSAGE)).toEqual(["Fix: redirect"]);
    expect(screen.queryByRole("region", { name: "2 coding jobs" })).toBeNull();
  });

  it("is read back with the chat once, under the latest message that lists it", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "s-login",
      [
        ["rep", "Fix the login loop in our site's repo"],
        ["atlas", MESSAGE, [listing(MESSAGE, ["job-1"])]],
        ["rep", "Is it done?"],
        ["atlas", ENDED, [listing(ENDED, ["job-1"])]],
      ],
      "Login loop",
    );
    engine.codingJobs.cards.push(job("s-login", { state: "done" }));
    await openSessionPage(engine);

    await openFromRail("Login loop");

    await waitFor(() => expect(cardsUnder(ENDED)).toEqual([TITLE]));
    expect(cardsUnder(MESSAGE)).toEqual([]);
    expect(screen.getAllByRole("region", { name: TITLE })).toHaveLength(1);
  });

  it("shows no card when the message doesn't list the job", async () => {
    await launched({ listed: [] });

    await screen.findByText(MESSAGE);
    expect(screen.queryByRole("region", { name: TITLE })).toBeNull();
  });

  it("follows the job live to Done with its changes, its pull request's state and View PR", async () => {
    const { engine } = await launched();
    const card = await theCard();

    await engineDoes(() => engine.codingJobs.move("job-1", "working"));
    await waitFor(() => expect(pill(card)).toHaveTextContent("Working"));
    await engineDoes(() =>
      engine.codingJobs.move("job-1", "done", {
        branch: "fix/login-loop",
        changes: { added: 12, removed: 3, files: 2 },
        pull_request: { url: PR, state: "open" },
      }),
    );

    await waitFor(() => expect(pill(card)).toHaveTextContent("Done"));
    expect(card).toHaveTextContent("fix/login-loop");
    expect(card).toHaveTextContent("+12 −3 · 2 files");
    expect(card).toHaveTextContent("PR · Open");
    const link = within(card).getByRole("link", { name: "View PR" });
    expect(link).toHaveAttribute("href", PR);
    expect(link).toHaveAttribute("target", "_blank");
    expect(within(card).queryByRole("button", { name: "Stop" })).toBeNull();
  });

  it("says a job waiting its turn waits for another to finish and starts on its own, Stop still there", async () => {
    const { engine } = await launched({ jobs: [{ state: "waiting" }] });
    const card = await theCard();

    expect(pill(card)).toHaveTextContent("Waiting");
    expect(card).toHaveTextContent(
      "Waiting for another coding job to finish. It starts on its own.",
    );
    expect(within(card).getByRole("button", { name: "Stop" })).toBeEnabled();
    await engineDoes(() => engine.codingJobs.move("job-1", "working"));
    await waitFor(() => expect(pill(card)).toHaveTextContent("Working"));
    expect(card).not.toHaveTextContent("Waiting for another coding job");
  });

  it.each<[CodingJobState, string]>([
    ["failed", "Failed"],
    ["stopped", "Stopped"],
    ["unknown", "Outcome unknown"],
  ])("says a job that ended %s as such, with no Stop", async (state, word) => {
    const { engine } = await launched();
    const card = await theCard();

    await engineDoes(() => engine.codingJobs.move("job-1", state));

    await waitFor(() => expect(pill(card)).toHaveTextContent(word));
    expect(within(card).queryByRole("button", { name: "Stop" })).toBeNull();
  });

  it.each<["draft" | "merged" | "closed", string]>([
    ["draft", "Draft"],
    ["merged", "Merged"],
    ["closed", "Closed"],
  ])("says a pull request that is %s", async (state, word) => {
    await launched({ jobs: [{ state: "done", pull_request: { url: PR, state } }] });

    expect(await theCard()).toHaveTextContent(`PR · ${word}`);
  });

  it("names the user's own coding agent, their Mac and a new project, never an internal id", async () => {
    await launched({
      jobs: [{ agent: "Claude Code", where: "mac", state: "working", project: "New project" }],
    });
    const card = await theCard();

    expect(card.querySelector("[data-card-top]")).toHaveTextContent("Claude Code · Coding job");
    expect(card).toHaveTextContent("On your Mac");
    expect(card).toHaveTextContent("New project");
    expect(card).not.toHaveTextContent(/OpenCode|job-1|coding-jobs/);
  });

  it("names a job on the user's Linux computer as on their computer, never their Mac", async () => {
    await launched({ jobs: [{ where: "mac", computer: "computer", state: "working" }] });
    const card = await theCard();

    expect(card).toHaveTextContent("On your computer");
    expect(card).not.toHaveTextContent("Mac");
  });

  it("shows the pictures the job saved as tiles that open full size, and its files as chips", async () => {
    const engine = new FakeEngine();
    engine.publishedFiles.set("f-shot", {
      id: "f-shot",
      task_id: "t",
      session_id: "s",
      reply_id: null,
      name: "after.png",
      kind: "image",
      media_type: "image/png",
      size: 10,
      digest: "d",
      created_at: 1,
    });
    engine.publishedBytes.set("f-shot", new Uint8Array(10));
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Fix it and show me{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      engine.codingJobs.launch(
        job(run.sessionId, {
          state: "done",
          artifacts: [
            {
              name: "after.png",
              kind: "image",
              bytes: 10,
              path: "~/a/after.png",
              file_id: "f-shot",
            },
            { name: "timings.csv", kind: "file", bytes: 2_310, path: "~/a/timings.csv" },
          ],
        }),
      );
      run.send(MESSAGE, { codingJobs: ["job-1"] });
      run.complete(MESSAGE);
    });
    const card = await theCard();

    expect(card).toHaveTextContent("timings.csv · 2 KB");
    await user.click(within(card).getByRole("button", { name: "View after.png" }));
    expect(await screen.findByRole("dialog", { name: "after.png" })).toBeInTheDocument();
  });

  it("shows a Mac job's saved file by its place in the job's repository, never its folder", async () => {
    const repository = "~/Atlas/coding-jobs/job-7f9fb8faf90b80982ef1f490/repo";
    const SHOT = `${repository}/atlas-artifacts/desktop.png`;
    const engine = new FakeEngine();
    const { user, computer } = await openMainWindow({ engine });
    computer.macFiles.set(SHOT, {
      path: SHOT,
      name: "desktop.png",
      folder: `${repository}/atlas-artifacts`,
      kind: "image",
      size: 227_721,
    });
    await user.type(messageBox(), "Build the pricing page on my Mac{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      engine.codingJobs.launch(
        job(run.sessionId, {
          where: "mac",
          state: "done",
          artifacts: [{ name: "desktop.png", kind: "image", bytes: 227_721, path: SHOT }],
        }),
      );
      run.send(MESSAGE, { codingJobs: ["job-1"] });
      run.complete(MESSAGE);
    });
    const card = await theCard();

    const tile = await waitFor(() => {
      const found = within(card).getByRole("group", { name: "desktop.png" });
      expect(found).toHaveTextContent("atlas-artifacts · 222 KB");
      return found;
    });
    expect(tile).not.toHaveTextContent("coding-jobs");
    expect(tile).not.toHaveTextContent("job-7f9f");
  });

  it("stops the job from its card, once per press", async () => {
    const { engine, user } = await launched({ jobs: [{ state: "working" }] });
    const card = await theCard();

    await user.click(within(card).getByRole("button", { name: "Stop" }));

    expect(engine.codingJobs.stopped).toEqual(["job-1"]);
    const stops = engine.requestKeys.sent.filter(({ method }) => method === "coding_job.stop");
    expect(stops).toHaveLength(1);
    expect(pill(card)).toHaveTextContent("Stopped");
    expect(within(card).queryByRole("button", { name: "Stop" })).toBeNull();
  });

  it("says why a Stop didn't go through, in the engine's words", async () => {
    const { engine, user } = await launched({ jobs: [{ state: "working" }] });
    const card = await theCard();
    engine.codingJobs.stopRefusal = "Atlas can't reach that coding job now.";

    await user.click(within(card).getByRole("button", { name: "Stop" }));

    expect(await within(card).findByRole("alert")).toHaveTextContent(
      "Atlas can't reach that coding job now.",
    );
    expect(pill(card)).toHaveTextContent("Working");
  });

  it("puts several jobs in one message into one card of rows, each with Stop while it works", async () => {
    const { engine, user } = await launched({
      jobs: [
        { id: "job-a", title: "Fix: redirect", state: "working" },
        { id: "job-b", title: "Fix: cookie", state: "starting", branch: "fix/cookie" },
        {
          id: "job-c",
          title: "Fix: cache",
          state: "done",
          pull_request: { url: PR, state: "merged" },
        },
      ],
    });
    const group = await theCard("3 coding jobs");
    const row = (name: string) => within(group).getByRole("group", { name });
    expect(group.querySelector("[data-card-top]")).toHaveTextContent(/^3 coding jobs$/);

    expect(screen.queryByRole("region", { name: "Fix: redirect" })).toBeNull();
    expect(within(row("Fix: redirect")).getByRole("status")).toHaveTextContent("Working");
    expect(row("Fix: cookie")).toHaveTextContent("fix/cookie");
    const merged = within(row("Fix: cache")).getByRole("link", { name: "Open the pull request" });
    expect(merged).toHaveTextContent("PR · Merged");
    expect(within(row("Fix: cache")).queryByRole("button", { name: /^Stop/ })).toBeNull();

    engine.codingJobs.stopRefusal = "Atlas can't reach that coding job now.";
    await user.click(within(row("Fix: cookie")).getByRole("button", { name: "Stop Fix: cookie" }));
    expect(await within(row("Fix: cookie")).findByRole("alert")).toHaveTextContent("Couldn't stop");

    engine.codingJobs.stopRefusal = null;
    await user.click(
      within(row("Fix: redirect")).getByRole("button", { name: "Stop Fix: redirect" }),
    );
    await waitFor(() =>
      expect(within(row("Fix: redirect")).getByRole("status")).toHaveTextContent("Stopped"),
    );
    expect(engine.codingJobs.stopped).toEqual(["job-a"]);
  });

  it("opens the job's own work beside the chat, its steps arriving as it goes", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"], shouldAdvanceTime: true });
    onTestFinished(() => void vi.useRealTimers());
    const { engine, user } = await launched({ jobs: [{ state: "working" }] });
    engine.codingJobs.said("job-1", { role: "user", text: "Fix the login loop." });
    engine.codingJobs.said("job-1", {
      role: "assistant",
      text: "Reading the login handler.",
      steps: [{ tool: "read", status: "completed", title: "src/login.ts" }],
    });
    const card = await theCard();

    await user.click(within(card).getByRole("button", { name: "Open" }));

    const pane = await screen.findByRole("complementary", { name: "Coding job" });
    const work = await within(pane).findByRole("region", { name: `${TITLE}: its work` });
    expect(work).toHaveTextContent("Reading the login handler.");
    expect(within(work).getByRole("list", { name: "Its steps" })).toHaveTextContent(
      "Readsrc/login.ts",
    );
    expect(screen.getByRole("log", { name: "Messages" })).not.toHaveTextContent("src/login.ts");

    engine.codingJobs.said("job-1", {
      role: "assistant",
      text: "Fixed the redirect.",
      steps: [{ tool: "edit", status: "completed", title: "src/redirect.ts" }],
    });
    await act(() => vi.advanceTimersByTimeAsync(10_500));
    await waitFor(() => expect(work).toHaveTextContent("src/redirect.ts"));
    expect(within(card).getByRole("button", { name: "Hide" })).toBeInTheDocument();
  });

  it("says each step of the job's work in plain words, never the coding agent's own tool names", async () => {
    const { engine, user } = await launched({ jobs: [{ state: "working" }] });
    engine.codingJobs.said("job-1", {
      role: "assistant",
      text: "Fixed it.",
      steps: [
        { tool: "exec_command", status: "completed", title: "npm test" },
        { tool: "apply_patch", status: "completed", title: "src/login.ts" },
        { tool: "TodoWrite", status: "completed", title: "" },
        { tool: "some_new_tool", status: "completed", title: "x" },
      ],
    });
    const card = await theCard();

    await user.click(within(card).getByRole("button", { name: "Open" }));

    const pane = await screen.findByRole("complementary", { name: "Coding job" });
    const work = await within(pane).findByRole("region", { name: `${TITLE}: its work` });
    const steps = await within(work).findByRole("list", { name: "Its steps" });
    expect(
      within(steps)
        .getAllByRole("listitem")
        .map((step) => step.textContent),
    ).toEqual([
      "Ran a commandnpm test",
      "Edited filessrc/login.ts",
      "Updated its plan",
      "Some new toolx",
    ]);
  });

  it("shows the job's messages as Markdown, as the chat shows Atlas's", async () => {
    const { engine, user } = await launched({ jobs: [{ state: "working" }] });
    engine.codingJobs.said("job-1", {
      role: "assistant",
      text: "**What changed**\n\n- `pipeline_sim/` split into modules\n- a README",
      steps: [],
    });
    const card = await theCard();

    await user.click(within(card).getByRole("button", { name: "Open" }));

    const pane = await screen.findByRole("complementary", { name: "Coding job" });
    const work = await within(pane).findByRole("region", { name: `${TITLE}: its work` });
    await waitFor(() => expect(work).toHaveTextContent("What changed"));
    expect(work).not.toHaveTextContent("**");
    expect(work).not.toHaveTextContent("`");
    expect(within(work).getByText("What changed").tagName).toBe("STRONG");
    expect(within(work).getByText("pipeline_sim/").tagName).toBe("CODE");
    expect(within(work).getByText("a README").tagName).toBe("LI");
  });

  it("shows the job's summary once when its last message says it", async () => {
    const summary = "The branch was empty, so this was built from scratch.";
    const { engine, user } = await launched({ jobs: [{ state: "done" }] });
    engine.codingJobs.work.set("job-1", {
      entries: [
        { role: "user", text: "Build the pipeline simulator.", steps: [] },
        { role: "assistant", text: summary, steps: [] },
      ],
      summary,
    });
    const card = await theCard();

    await user.click(within(card).getByRole("button", { name: "Open" }));

    const pane = await screen.findByRole("complementary", { name: "Coding job" });
    const work = await within(pane).findByRole("region", { name: `${TITLE}: its work` });
    await waitFor(() => expect(work).toHaveTextContent(summary));
    expect(work.textContent?.split(summary).length).toBe(2);
    expect(within(work).queryByText("Its summary")).toBeNull();
  });

  it("shows the summary of a job whose steps can't be read now", async () => {
    const { engine, user } = await launched({ jobs: [{ state: "done", where: "mac" }] });
    engine.codingJobs.work.set("job-1", {
      entries: [],
      summary: "Fixed the login loop.",
      unavailable: "Atlas can't reach your Mac to read its steps right now.",
    });
    const card = await theCard();

    await user.click(within(card).getByRole("button", { name: "Open" }));

    const pane = await screen.findByRole("complementary", { name: "Coding job" });
    const work = await within(pane).findByRole("region", { name: `${TITLE}: its work` });
    await waitFor(() => expect(work).toHaveTextContent("Its summary"));
    expect(work).toHaveTextContent("Fixed the login loop.");
  });

  it("never says the job hasn't started while it works on its first step", async () => {
    const { user } = await launched({ jobs: [{ state: "working" }] });
    const card = await theCard();

    await user.click(within(card).getByRole("button", { name: "Open" }));

    const pane = await screen.findByRole("complementary", { name: "Coding job" });
    const work = await within(pane).findByRole("region", { name: `${TITLE}: its work` });
    expect(work).toHaveTextContent("Its steps show here as it takes them.");
    expect(work).not.toHaveTextContent("hasn't taken a step");
  });

  it("shows a job's changes, a count of none left out", async () => {
    await launched({ jobs: [{ state: "done", changes: { added: 1742, removed: 0, files: 14 } }] });

    const card = await theCard();
    expect(card).toHaveTextContent("+1742 · 14 files");
    expect(card).not.toHaveTextContent("−0");
  });

  it("shows only what a job removed when it added nothing", async () => {
    await launched({ jobs: [{ state: "done", changes: { added: 0, removed: 5, files: 1 } }] });

    const card = await theCard();
    expect(card).toHaveTextContent("−5 · 1 file");
    expect(card).not.toHaveTextContent("+0");
  });

  it("doesn't hold the chat's working line once the turn ended, though the job still starts", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Fix the login loop in our site's repo{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      engine.codingJobs.launch(job(run.sessionId));
      run.send(MESSAGE, { codingJobs: ["job-1"] });
      engine.tasks.set("t-login", {
        steps: [],
        id: "t-login",
        session_id: run.sessionId,
        instruction: "Fix the login loop",
        parent_id: null,
        status: "waiting",
        wait_reason: "coding-job",
        result: "",
        stop_requested: false,
        iterations: 1,
        spent_usd: 0,
        reserved_usd: 0,
        created_at: 1,
        updated_at: 2,
      });
      run.complete(MESSAGE);
    });
    const card = await theCard();

    await engineDoes(() => engine.codingJobs.move("job-1", "starting"));
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 100));
    });

    expect(pill(card)).toHaveTextContent("Starting");
    expect(screen.queryByRole("status", { name: "Atlas is working" })).toBeNull();
  });

  it("is read back with the chat, under the message that listed it", async () => {
    const engine = new FakeEngine();
    const said: HistoryPart = {
      kind: "message",
      tool_call_id: "said",
      type: "text",
      content: MESSAGE,
      images: [],
      attachment: null,
      voice_memo: false,
      coding_jobs: ["job-1"],
    };
    engine.seed(
      "s-login",
      [
        ["rep", "Fix the login loop in our site's repo"],
        ["atlas", MESSAGE, [said]],
      ],
      "Login loop",
    );
    engine.codingJobs.cards.push(
      job("s-login", { state: "done", pull_request: { url: PR, state: "open" } }),
    );
    await openSessionPage(engine);

    await openFromRail("Login loop");

    const card = await theCard();
    expect(pill(card)).toHaveTextContent("Done");
    expect(within(card).getByRole("link", { name: "View PR" })).toBeInTheDocument();
  });

  it("shows failed error, Retry, Coding settings, and Open folder on a local failed job", async () => {
    const { engine, user } = await launched({
      jobs: [
        {
          agent: "Pi",
          where: "mac",
          computer: "computer",
          state: "failed",
          error: "Pi isn't installed on this computer.",
        },
      ],
    });
    const card = await theCard();
    expect(card).toHaveTextContent("Pi isn't installed on this computer.");
    expect(within(card).getByRole("button", { name: "Coding settings" })).toBeInTheDocument();

    await user.click(within(card).getByRole("button", { name: "Open folder" }));
    await waitFor(() => expect(engine.codingJobs.openedFolders).toEqual(["job-1"]));

    await user.click(within(card).getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(engine.codingJobs.replies).toHaveLength(1));
    await waitFor(() => expect(pill(card)).toHaveTextContent("Working"));
  });

  it("shows ACP step labels, Changes diff tab, and inline follow-up inside the side pane", async () => {
    const { engine, user } = await launched({
      jobs: [
        {
          agent: "Goose",
          where: "mac",
          state: "done",
          changes: { added: 3, removed: 1, files: 1 },
        },
      ],
    });
    engine.codingJobs.said("job-1", {
      role: "assistant",
      text: "Updated the handler.",
      steps: [
        { tool: "developer__shell", status: "completed", title: "pytest" },
        { tool: "text_editor", status: "completed", title: "src/app.py" },
        { tool: "read_file", status: "completed", title: "README.md" },
      ],
    });
    engine.codingJobs.diffs.set("job-1", {
      files: [{ path: "src/app.py", added: 3, removed: 1, binary: false }],
      patch: "diff --git a/src/app.py b/src/app.py\n@@ -1 +1,3 @@\n-old\n+new\n",
      truncated: false,
    });

    const card = await theCard();
    await user.click(within(card).getByRole("button", { name: "Open" }));
    const pane = await screen.findByRole("region", { name: `${TITLE}: its work` });
    await waitFor(() => expect(pane).toHaveTextContent("Ran a command"));
    expect(pane).toHaveTextContent("Edited");
    expect(pane).toHaveTextContent("Read");

    await user.click(within(pane).getByRole("button", { name: "Changes (1)" }));
    await waitFor(() => expect(pane).toHaveTextContent("src/app.py"));
    expect(pane).toHaveTextContent("+new");

    await user.type(
      within(pane).getByRole("textbox", { name: "Follow up on coding job" }),
      "Add edge case test",
    );
    await user.click(within(pane).getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(engine.codingJobs.replies).toEqual([
        { jobId: "job-1", text: "Add edge case test", mode: "queue" },
      ]),
    );
  });

  it("shows unified diff changes and expandable step output in the work pane", async () => {
    const { engine, user } = await launched({ jobs: [{ state: "done" }] });
    engine.codingJobs.work.set("job-1", {
      entries: [
        {
          role: "assistant",
          text: "Ran tests and patched the redirect.",
          steps: [
            {
              tool: "bash",
              status: "completed",
              title: "pytest tests/test_login.py",
              output: "2 passed in 0.42s",
            },
            {
              tool: "read",
              status: "completed",
              title: "src/login.ts",
            },
          ],
        },
      ],
      diff: [
        "diff --git a/src/login.ts b/src/login.ts",
        "@@ -10,2 +10,2 @@",
        "-return '/login';",
        "+return '/home';",
      ].join("\n"),
    });
    const card = await theCard();

    await user.click(within(card).getByRole("button", { name: "Open" }));

    const pane = await screen.findByRole("complementary", { name: "Coding job" });
    const work = await within(pane).findByRole("region", { name: `${TITLE}: its work` });
    const diff = await within(work).findByLabelText("Unified diff");
    expect(diff).toHaveTextContent("-return '/login';");
    expect(diff).toHaveTextContent("+return '/home';");
    expect(within(work).getByText("Output")).toBeInTheDocument();
    expect(within(work).getByText("2 passed in 0.42s")).toBeInTheDocument();
  });

  it("jumps directly to the job in Code mode from Open in Code", async () => {
    const { user } = await launched({ jobs: [{ id: "job-code-7", state: "working" }] });
    const card = await theCard();
    await user.click(within(card).getByRole("button", { name: "Open in Code" }));
    await waitFor(() =>
      expect(
        screen
          .getAllByRole("button", { name: "Code" })
          .some((button) => button.getAttribute("aria-pressed") === "true"),
      ).toBe(true),
    );
    expect(await screen.findByRole("heading", { name: TITLE })).toBeInTheDocument();
  });
});
