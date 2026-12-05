// Setting up a Claude or ChatGPT plan whose program is missing or signed out
// (docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md).
import type { ReactNode } from "react";
import { selfHosting } from "../../api/self-hosting";
import { Icon } from "../../components/icon";
import { Orb } from "../../components/orb/Orb";
import { TakeoverFoot, TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { PlanName, PlanProgram } from "../../../shared/self-hosting";
import { Commands } from "../settings";

export type Stage = "installing" | "install-failed" | "signing-in" | "sign-in-failed" | "ready";

export const PLAN_WORDS: Record<
  PlanName,
  { plan: string; letter: string; program: string; reaches: string }
> = {
  claude: {
    plan: "Claude",
    letter: "C",
    program: "Claude Code",
    reaches: "Atlas reaches your Claude plan through Claude Code, Claude's own app.",
  },
  chatgpt: {
    plan: "ChatGPT",
    letter: "G",
    program: "Codex",
    reaches: "Atlas reaches your ChatGPT plan through Codex, ChatGPT's own app.",
  },
};

type RowAt = "done" | "now" | "later" | "failed";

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
  problem: string | null;
  onBack: () => void;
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

function Step({
  at,
  title,
  says,
  children,
}: {
  at: RowAt;
  title: string;
  says?: string;
  children?: ReactNode;
}) {
  return (
    <li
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
