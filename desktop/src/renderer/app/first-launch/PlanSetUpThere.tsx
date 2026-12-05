// Setting up your Claude or ChatGPT plan on another computer
// (docs/adr/2026-12-05-a-plan-for-atlas-on-another-computer-is-set-up-there.md): the program runs
// where Atlas runs, so the app shows the commands to run there, from that engine, instead of
// installing anything here: install the program, then sign it in with no browser on that computer.
// Claude's sign-in gives a token to paste here; Codex's device sign-in shows a page and a code to
// enter from any computer. Each step is ticked once that engine says so, and Check again asks it
// once more.
import { useState } from "react";
import type { SubscriptionProgramView } from "../../../contract/generated";
import type { PlanName } from "../../../shared/self-hosting";
import { CopyKey } from "../../components/copy-key";
import { TakeoverFoot, TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { deviceWord } from "../../lib/platform";
import { Commands } from "../settings";
import { PLAN_WORDS, type RowAt, Step } from "./PlanSetUp";

const FIELD =
  "w-full rounded-[10px] bg-paper-3 px-3 py-2 text-meta text-ink outline-none placeholder:text-ink-3 focus-visible:outline-2 focus-visible:outline-ink disabled:opacity-60";

export function PlanSetUpThere({
  name,
  computer,
  program,
  checking,
  using,
  problem,
  onBack,
  onCheckAgain,
  onUse,
}: {
  name: PlanName;
  /** The computer Atlas runs on, by its name. */
  computer: string;
  /** The plan's program there, as its engine says; undefined until it answers. */
  program: SubscriptionProgramView | undefined;
  checking: boolean;
  using: boolean;
  /** Why the engine didn't take the plan, in its words. */
  problem: string | null;
  onBack: () => void;
  onCheckAgain: () => void;
  /** Runs Atlas on the plan, Claude's signed in with `token` when one is pasted. */
  onUse: (token?: string) => void;
}) {
  const words = PLAN_WORDS[name];
  const [token, setToken] = useState("");
  const state = program?.state;
  const pasted = name === "claude" && state === "signed-out" && token.trim() !== "";
  const installAt: RowAt = state === undefined ? "later" : state === "missing" ? "now" : "done";
  const signInAt: RowAt = state === "signed-in" ? "done" : state === "signed-out" ? "now" : "later";
  const there = (command: string) => (
    <>
      On {computer}, run:
      <Command text={command} />
    </>
  );
  return (
    <TakeoverFrame
      center
      foot={
        <TakeoverFoot
          onBack={onBack}
          next={() => onUse(pasted ? token.trim() : undefined)}
          nextLabel={using ? `Checking ${words.program}…` : `Use my ${words.plan} plan`}
          canGoOn={(state === "signed-in" || pasted) && !using}
        />
      }
    >
      <div className="flex flex-col items-center gap-2">
        <h1 className="m-0 font-display text-page font-normal">
          Setting up your {words.plan} plan on {computer}
        </h1>
        <p className="m-0 max-w-[56ch] text-body text-ink-2">
          {words.reaches} It runs where Atlas runs, so set it up on {computer}. Atlas never sees
          your password.
        </p>
      </div>
      <ol
        aria-label={`Setting up your ${words.plan} plan on ${computer}`}
        className="m-0 flex w-full max-w-[480px] list-none flex-col rounded-paper-2 bg-paper-2 p-0 text-left shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
      >
        <Step
          at={installAt}
          title={installAt === "done" ? `${words.program} installed` : `Install ${words.program}`}
          says={installAt === "now" && program ? there(program.install) : undefined}
        />
        <Step
          at={signInAt}
          title={
            signInAt === "done" ? `Signed in with ${words.plan}` : `Sign in with ${words.plan}`
          }
          says={
            signInAt === "now" && program ? (
              <>
                {there(program.sign_in)}
                {name === "claude"
                  ? "Then sign in with your Claude plan, and paste the token it prints here."
                  : `Then open the page it shows, on this ${deviceWord()} or any computer, and enter its code.`}
              </>
            ) : undefined
          }
        />
      </ol>
      {name === "claude" && state === "signed-out" && (
        <input
          aria-label="Sign-in token"
          className={`${FIELD} max-w-[480px]`}
          type="password"
          autoComplete="off"
          spellCheck={false}
          placeholder="Paste the token from claude setup-token"
          value={token}
          disabled={using}
          onChange={(event) => setToken(event.target.value)}
        />
      )}
      {state !== "signed-in" && (
        <Button variant="quiet" disabled={checking} onClick={onCheckAgain}>
          {checking ? "Checking…" : "Check again"}
        </Button>
      )}
      {problem && (
        <p role="alert" className="m-0 max-w-[56ch] text-meta text-ink-2">
          <Commands words={problem} />
        </p>
      )}
    </TakeoverFrame>
  );
}

/** A command to run on the other computer, with Copy beside it. */
function Command({ text }: { text: string }) {
  return (
    <span className="my-1 flex items-center gap-2 rounded-[10px] bg-paper-3 py-1 pr-1 pl-3">
      <code className="min-w-0 flex-1 font-mono break-all text-ink select-text">{text}</code>
      <CopyKey text={text} />
    </span>
  );
}
