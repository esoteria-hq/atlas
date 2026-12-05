// Setting up your Claude or ChatGPT plan (docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md):
// a plan whose program isn't on this computer, or isn't signed in, before Atlas can use it. Atlas
// installs the program (Claude Code, Codex) at the version it pins, then starts the program's own
// sign-in, which opens the browser; Open again opens that page again. Use my … plan waits until
// the program says it is signed in. Atlas never sees the user's password: the program signs in.
import type { ReactNode } from "react";
import { selfHosting } from "../../api/self-hosting";
import { Icon } from "../../components/icon";
import { Orb } from "../../components/orb/Orb";
import { TakeoverFoot, TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { PlanName, PlanProgram } from "../../../shared/self-hosting";
import { Commands } from "../settings";

/** Where setting a plan up stands. */
export type Stage = "installing" | "install-failed" | "signing-in" | "sign-in-failed" | "ready";

/** Each plan in the user's words: the plan, the letter on its tile, its program, how Atlas
 * reaches the one through the other, and how its sign-in with no browser goes on another computer
 * (`PlanSetUpThere`): what the user does once it runs, and, for a sign-in that prints a token to
 * paste here, its box's placeholder. */
export const PLAN_WORDS: Record<
  PlanName,
  {
    plan: string;
    letter: string;
    program: string;
    reaches: string;
    signInThere: { then: string; token?: string };
  }
> = {
  claude: {
    plan: "Claude",
    letter: "C",
    program: "Claude Code",
    reaches: "Atlas reaches your Claude plan through Claude Code, Claude's own app.",
    signInThere: {
      then: "Then sign in with your Claude plan, and paste the token it prints here.",
      token: "Paste the token from claude setup-token",
    },
  },
  chatgpt: {
    plan: "ChatGPT",
    letter: "G",
    program: "Codex",
    reaches: "Atlas reaches your ChatGPT plan through Codex, ChatGPT's own app.",
    signInThere: {
      then: "Then open the page it shows, here or on any computer, and enter its code.",
    },
  },
};

export type RowAt = "done" | "now" | "later" | "failed";

export function PlanSetUp({
  name,
  stage,
  using,
  problem,
  onBack,
  onTryAgain,
  onUse,
}: {
  name: PlanName;
  stage: Stage;
  using: boolean;
  /** Why the engine didn't take the plan, in its words. */
  problem: string | null;
  onBack: () => void;
  /** Starts setting it up again from where it failed: the program missing, or signed out. */
  onTryAgain: (from: PlanProgram) => void;
  onUse: () => void;
}) {
  const words = PLAN_WORDS[name];
  const installAt: RowAt =
    stage === "installing" ? "now" : stage === "install-failed" ? "failed" : "done";
  const signInAt: RowAt =
    stage === "signing-in"
      ? "now"
      : stage === "sign-in-failed"
        ? "failed"
        : stage === "ready"
          ? "done"
          : "later";
  return (
    <TakeoverFrame
      center
      foot={
        <TakeoverFoot
          onBack={onBack}
          next={onUse}
          nextLabel={using ? `Checking ${words.program}…` : `Use my ${words.plan} plan`}
          canGoOn={stage === "ready" && !using}
        />
      }
    >
      <div className="flex flex-col items-center gap-2">
        <h1 className="m-0 font-display text-page font-normal">
          Setting up your {words.plan} plan
        </h1>
        <p className="m-0 max-w-[56ch] text-body text-ink-2">
          {words.reaches} Atlas never sees your password.
        </p>
      </div>
      <ol
        aria-label={`Setting up your ${words.plan} plan`}
        className="m-0 flex w-full max-w-[480px] list-none flex-col rounded-paper-2 bg-paper-2 p-0 text-left shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
      >
        <Step
          at={installAt}
          title={
            installAt === "now" ? `Installing ${words.program}…` : `${words.program} installed`
          }
          says={installAt === "failed" ? `Atlas couldn't install ${words.program}.` : undefined}
        >
          {installAt === "failed" && (
            <Button variant="quiet" size="sm" onClick={() => onTryAgain("missing")}>
              Try again
            </Button>
          )}
        </Step>
        <Step
          at={signInAt}
          title={
            signInAt === "done" ? `Signed in with ${words.plan}` : `Sign in with ${words.plan}`
          }
          says={
            signInAt === "now"
              ? "Finish in the browser window that opened."
              : signInAt === "failed"
                ? "The sign-in didn't finish."
                : undefined
          }
        >
          {signInAt === "now" && (
            <Button
              variant="quiet"
              size="sm"
              onClick={() => void selfHosting().openPlanSignIn(name)}
            >
              Open again
            </Button>
          )}
          {signInAt === "failed" && (
            <Button variant="quiet" size="sm" onClick={() => onTryAgain("signed-out")}>
              Try again
            </Button>
          )}
        </Step>
      </ol>
      {problem && (
        <p role="alert" className="m-0 max-w-[56ch] text-meta text-ink-2">
          <Commands words={problem} />
        </p>
      )}
    </TakeoverFrame>
  );
}

/** One step of setting a plan up, named by its title. */
export function Step({
  at,
  title,
  says,
  children,
}: {
  at: RowAt;
  title: string;
  says?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <li
      aria-label={title}
      aria-current={at === "now" ? "step" : undefined}
      className="flex items-center gap-3 border-b border-hair-2 px-[18px] py-4 last:border-b-0"
    >
      <span aria-hidden="true" className="grid size-[18px] flex-none place-items-center">
        {at === "done" && <Icon name="check" size="s" className="text-done" />}
        {at === "now" && <Orb size={18} state="working" />}
        {at === "failed" && <Icon name="alert" size="s" className="text-ink-2" />}
        {at === "later" && (
          <i className="block size-3 rounded-full shadow-[inset_0_0_0_1.5px_var(--color-hair)]" />
        )}
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span
          className={cn(
            "text-meta",
            at === "now" ? "font-bold text-ink" : at === "later" ? "text-ink-3" : "text-ink",
          )}
        >
          {title}
        </span>
        {says && <span className="text-meta text-ink-3">{says}</span>}
      </span>
      {children}
    </li>
  );
}
