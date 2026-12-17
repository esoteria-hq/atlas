// Interactive coding job review: live coding_job.progress streaming, inline permission approval,
// file-filtered diff with line-level review comments, git/editor actions, harness handoff, and
// Hermes-style Save as skill.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { CodingJobCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const TITLE = "Harden OAuth callback";
const MESSAGE = "Started the OAuth hardening job.";

const jobCard = (sessionId: string, extra: Partial<CodingJobCard> = {}): CodingJobCard => ({
  id: "job-1",
  session_id: sessionId,
  title: TITLE,
  agent: "Pi",
  where: "mac",
  computer: "Mac",
  project: "esoteria/atlas",
  state: "working",
  branch: "fix/oauth",
  changes: { added: 4, removed: 2, files: 2 },
  started_at: 1_791_550_000,
  ...extra,
});

async function openJobPane(extra: Partial<CodingJobCard> = {}) {
  const engine = new FakeEngine();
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
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Harden OAuth callback{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    engine.codingJobs.launch(jobCard(run.sessionId, extra));
    run.send(MESSAGE, { codingJobs: ["job-1"] });
    run.complete(MESSAGE);
  });
  const card = await screen.findByRole("region", { name: TITLE });
  await user.click(within(card).getByRole("button", { name: "Open" }));
  const pane = await screen.findByRole("complementary", { name: "Coding job" });
  const work = await within(pane).findByRole("region", { name: `${TITLE}: its work` });
  return { engine, user, pane, work, sessionId: run.sessionId };
}

describe("interactive coding diff review, live progress, permissions, handoff, and save-as-skill", () => {
  it("streams coding_job.progress live and handles Allow once / Deny on inline permission cards", async () => {
    const { engine, user, work } = await openJobPane({ state: "working" });

    await engineDoes(() => {
      engine.codingJobs.progress(
        "job-1",
        [
          {
            role: "assistant",
            text: "Running the OAuth test suite before editing.",
            steps: [{ tool: "bash", status: "running", title: "pytest tests/test_oauth.py" }],
          },
        ],
        {
          request_id: "perm-1",
          tool: "bash",
          title: "Run pytest tests/test_oauth.py",
          command: "pytest tests/test_oauth.py",
        },
      );
    });

    await waitFor(() =>
      expect(work).toHaveTextContent("Running the OAuth test suite before editing."),
    );
    const permCard = await within(work).findByRole("region", { name: "Permission required" });
    expect(permCard).toHaveTextContent("Run pytest tests/test_oauth.py");
    expect(permCard).toHaveTextContent("pytest tests/test_oauth.py");

    await user.click(within(permCard).getByRole("button", { name: "Allow once" }));

    await waitFor(() =>
      expect(engine.codingJobs.permissionReplies).toEqual([
        { jobId: "job-1", requestId: "perm-1", decision: "allow_once" },
      ]),
    );
    await waitFor(() =>
      expect(within(work).queryByRole("region", { name: "Permission required" })).toBeNull(),
    );

    await engineDoes(() => {
      engine.codingJobs.progress(
        "job-1",
        [{ role: "assistant", text: "Needs network access.", steps: [] }],
        {
          request_id: "perm-2",
          tool: "bash",
          title: "Push branch to origin",
          command: "git push origin fix/oauth",
        },
      );
    });

    const secondPerm = await within(work).findByRole("region", { name: "Permission required" });
    await user.click(within(secondPerm).getByRole("button", { name: "Deny" }));
    await waitFor(() =>
      expect(engine.codingJobs.permissionReplies).toContainEqual({
        jobId: "job-1",
        requestId: "perm-2",
        decision: "deny",
      }),
    );
  });

  it("filters changed files, sends inline line-level review comments, and triggers Commit, Editor, and Push & PR", async () => {
    const { engine, user, work } = await openJobPane({ state: "done" });
    engine.codingJobs.diffs.set("job-1", {
      files: [
        { path: "src/oauth.ts", added: 3, removed: 1, binary: false },
        { path: "tests/oauth.test.ts", added: 1, removed: 1, binary: false },
      ],
      patch: [
        "diff --git a/src/oauth.ts b/src/oauth.ts",
        "@@ -10,2 +10,3 @@",
        " const state = readState();",
        "-if (!state) return;",
        "+if (!state || !verifyState(state)) throw new Error('Invalid state');",
        "diff --git a/tests/oauth.test.ts b/tests/oauth.test.ts",
        "@@ -1,2 +1,2 @@",
        "-expect(ok).toBe(true);",
        "+expect(verifyState('bad')).toBe(false);",
      ].join("\n"),
      truncated: false,
    });

    await user.click(within(work).getByRole("button", { name: "Changes (2)" }));
    const fileList = await within(work).findByRole("group", { name: "Changed files" });
    expect(within(work).getByText(/\+expect\(verifyState/)).toBeInTheDocument();

    await user.click(within(fileList).getByRole("button", { name: /src\/oauth\.ts/ }));
    expect(within(work).queryByText(/\+expect\(verifyState/)).toBeNull();
    expect(within(work).getByText(/\+if \(!state \|\| !verifyState/)).toBeInTheDocument();

    await user.click(within(work).getByRole("button", { name: "Comment on src/oauth.ts:11" }));
    expect(within(work).getByText("Comment on src/oauth.ts:11")).toBeInTheDocument();
    await user.type(
      within(work).getByLabelText("Review comment"),
      "Use a typed OAuthStateError instead of Error.",
    );
    await user.click(within(work).getByRole("button", { name: "Send to agent" }));

    await waitFor(() => expect(engine.codingJobs.replies).toHaveLength(1));
    expect(engine.codingJobs.replies[0]).toMatchObject({
      jobId: "job-1",
      mode: "steer",
    });
    expect(engine.codingJobs.replies[0]?.text).toContain("src/oauth.ts:11");
    expect(engine.codingJobs.replies[0]?.text).toContain(
      "Use a typed OAuthStateError instead of Error.",
    );

    await user.click(within(work).getByRole("button", { name: "Commit" }));
    await user.type(within(work).getByLabelText("Commit message"), "Harden OAuth state check");
    await user.click(within(work).getByRole("button", { name: "Commit changes" }));
    await waitFor(() =>
      expect(engine.codingJobs.gitActions).toContainEqual({
        jobId: "job-1",
        action: "commit",
        message: "Harden OAuth state check",
      }),
    );

    await user.click(within(work).getByRole("button", { name: "Open in Editor" }));
    await waitFor(() =>
      expect(engine.codingJobs.gitActions).toContainEqual({
        jobId: "job-1",
        action: "open_editor",
        message: undefined,
      }),
    );

    await user.click(within(work).getByRole("button", { name: "Push & PR" }));
    await waitFor(() =>
      expect(engine.codingJobs.gitActions).toContainEqual({
        jobId: "job-1",
        action: "push_pr",
        message: undefined,
      }),
    );
    const prLink = await within(work).findByRole("link", { name: "View PR" });
    expect(prLink).toHaveAttribute("href", "https://github.com/esoteria/atlas/pull/999");
  });

  it("hands off a job to another harness and saves a completed job as a personal skill", async () => {
    const { engine, user, work } = await openJobPane({ state: "done" });
    engine.codingJobs.work.set("job-1", {
      entries: [{ role: "assistant", text: "Verified OAuth state with HMAC.", steps: [] }],
      summary: "Verified OAuth state with HMAC and added regression tests.",
    });

    await user.click(within(work).getByRole("button", { name: "Save as skill" }));
    const skillForm = await within(work).findByRole("region", { name: "Save as skill" });
    expect(within(skillForm).getByLabelText("Skill name")).toHaveValue("harden-oauth-callback");
    expect(within(skillForm).getByLabelText("Skill description")).toHaveValue(TITLE);
    await user.click(within(skillForm).getByRole("button", { name: "Save skill" }));

    await waitFor(() =>
      expect(
        engine.skills.entries.some((skill) => skill.id === "personal:harden-oauth-callback"),
      ).toBe(true),
    );
    expect(within(work).queryByRole("region", { name: "Save as skill" })).toBeNull();

    const handoffBtn = await within(work).findByRole("button", { name: "Hand off" });
    await user.click(handoffBtn);
    await user.click(await screen.findByRole("menuitem", { name: "Hermes" }));

    await waitFor(() =>
      expect(engine.codingJobs.handoffs).toEqual([
        { jobId: "job-1", targetAgent: "acp:hermes", model: undefined },
      ]),
    );
  });
});
