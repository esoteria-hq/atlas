// The Claude or ChatGPT account a plan runs on
// (docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md): the plan and the email its
// program (Claude Code, Codex) says it is signed in to, never a token. And An account for Atlas
// alone: Use a different account runs the program's own sign-in into a folder of Atlas's (main's
// `signInPlan` with "atlas"), so the program in the user's terminal stays signed in as it was, then
// runs the chats on that account. Offered only when the engine runs on this computer, where main
// can start the sign-in.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type {
  ModelKeyProgramsView,
  ModelKeyView,
  PlanAccountView,
  SignInFolder,
  SubscriptionName,
  SubscriptionProgramView,
} from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { programsQuery } from "../../api/model-key";
import { useEngineHere } from "../../api/self-hosted";
import { selfHosting } from "../../api/self-hosting";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useTimer } from "../../lib/timers";
import { useOffline } from "../../store/reach";
import { Row } from "./settings-parts";

/** Each plan and the program Atlas reaches it through. */
export const PLAN_PROGRAM: Record<SubscriptionName, { plan: string; program: string }> = {
  claude: { plan: "Claude", program: "Claude Code" },
  chatgpt: { plan: "ChatGPT", program: "Codex" },
};

/** "Claude Max 20x on dana@example.com", as the program names the plan and the account; "your
 * Claude plan on …" for a plan it doesn't name. Null when it names no account: signed out, or
 * signed in with a pasted token, which says nothing of whose it is. */
export function accountWords(
  name: SubscriptionName,
  account: PlanAccountView | null | undefined,
): string | null {
  if (!account?.email) return null;
  return `${account.plan ?? `your ${PLAN_PROGRAM[name].plan} plan`} on ${account.email}`;
}

/** `words` starting a sentence. */
export const capital = (words: string): string => words.charAt(0).toUpperCase() + words.slice(1);

/** The account the chosen subscription runs on: the one kept for Atlas alone, or the program's
 * own. */
export function chosenAccount(
  shown: ModelKeyView,
  programs: ModelKeyProgramsView | undefined,
): string | null {
  const chosen = shown.subscription;
  if (!chosen) return null;
  const program = programs?.[chosen.name];
  return accountWords(chosen.name, chosen.sign_in === "atlas" ? program?.atlas : program?.account);
}

/** Whether An account for Atlas alone can be offered: the engine runs on this computer, where main
 * can start the program's sign-in. */
export function useForAtlas(): boolean {
  const here = useEngineHere();
  return here === true && Boolean(window.atlas.selfHosting);
}

export function UpdatePlanRow({
  name,
  programData,
  busy,
  onUpdated,
}: {
  name: SubscriptionName;
  programData: SubscriptionProgramView | undefined;
  busy: boolean;
  onUpdated: () => Promise<void>;
}) {
  const canUpdateHere = useForAtlas();
  const offline = useOffline();
  const [updating, setUpdating] = useState(false);
  const [failed, setFailed] = useState(false);
  const [copied, setCopied] = useState(false);
  const copyTimer = useTimer();
  const latest = programData?.latest_version;
  const command = programData?.update;
  if (!latest || !command) return null;
  const { program } = PLAN_PROGRAM[name];
  const installed = programData?.version;
  const showCopy = !canUpdateHere || failed;

  const copyCommand = async () => {
    const done = await attempt(navigator.clipboard.writeText(command));
    if (!done.ok) {
      toast("Couldn't copy to clipboard.");
      return;
    }
    setCopied(true);
    toast(`Copied ${program} update command.`);
    copyTimer.start(1800, () => setCopied(false));
  };

  const runUpdate = async () => {
    setUpdating(true);
    setFailed(false);
    const done = await attempt(selfHosting().updatePlan(name));
    if (!done.ok || done.value !== "done") {
      setUpdating(false);
      setFailed(true);
      toast(`Couldn't update ${program} automatically. Copy the command below instead.`);
      return;
    }
    await onUpdated();
    setUpdating(false);
    toast(`Updated ${program} to ${latest}.`);
  };

  return (
    <Row
      title={`${program} ${latest} is available`}
      sub={
        updating ? (
          `Updating ${program} and refreshing models…`
        ) : showCopy ? (
          <span className="flex flex-col gap-1.5">
            <span>
              {failed
                ? `Automatic update didn't finish. Run this command in your terminal, then click Refresh.`
                : `${installed ? `Installed: ${installed}. ` : ""}Run on your Atlas computer to unlock newer models, then click Refresh.`}
            </span>
            <code className="inline-block max-w-full overflow-x-auto whitespace-nowrap rounded-md border border-hair bg-paper px-2 py-0.5 font-mono text-[11px] text-ink-2">
              {command}
            </code>
          </span>
        ) : (
          `${installed ? `Installed: ${installed}. ` : ""}Newer models may require updating ${program}.`
        )
      }
    >
      {showCopy ? (
        <Button
          type="button"
          size="sm"
          variant="quiet"
          disabled={busy}
          onClick={() => void copyCommand()}
        >
          {copied ? "Copied" : "Copy command"}
        </Button>
      ) : (
        <Button
          type="button"
          size="sm"
          variant="quiet"
          disabled={busy || updating || offline}
          onClick={() => void runUpdate()}
        >
          {updating ? "Updating…" : `Update ${program}`}
        </Button>
      )}
    </Row>
  );
}

/** An account for Atlas alone: the one it is, Use it when the chats run elsewhere, and Use a
 * different account, which signs the program in to another in Atlas's own folder. The user
 * finishes in the browser; Stop ends the sign-in and keeps the chats where they were. */
export function ForAtlasRow({
  name,
  shown,
  busy,
  onUse,
  onProblem,
}: {
  name: SubscriptionName;
  shown: ModelKeyView;
  busy: boolean;
  onUse: (signIn: SignInFolder) => Promise<void>;
  onProblem: (words: string | null) => void;
}) {
  const engine = useEngine();
  const offered = useForAtlas();
  const offline = useOffline();
  const programs = useQuery(programsQuery(engine)).data;
  const [signing, setSigning] = useState(false);
  if (!offered) return null;
  const { plan, program } = PLAN_PROGRAM[name];
  const words = accountWords(name, programs?.[name].atlas);
  const chosen = shown.subscription?.name === name && shown.subscription.sign_in === "atlas";
  const stays = `${program} in your terminal stays signed in as it is.`;
  const signIn = async () => {
    setSigning(true);
    onProblem(null);
    const signed = await attempt(selfHosting().signInPlan(name, "atlas"));
    setSigning(false);
    if (signed.ok && signed.value === "cancelled") return;
    if (!signed.ok || signed.value !== "done")
      return onProblem("The sign-in didn't finish. Try Use a different account again.");
    await onUse("atlas");
  };
  return (
    <Row
      title="An account for Atlas alone"
      sub={
        signing
          ? "Finish in the browser window that opened."
          : words
            ? `${capital(words)}. ${stays}`
            : `Sign in to another ${plan} account just for Atlas. ${stays}`
      }
    >
      {signing ? (
        <>
          <Button
            type="button"
            size="sm"
            variant="quiet"
            onClick={() => void selfHosting().openPlanSignIn(name)}
          >
            Open again
          </Button>
          <Button
            type="button"
            size="sm"
            variant="quiet"
            onClick={() => void selfHosting().cancelPlanSignIn(name)}
          >
            Stop
          </Button>
        </>
      ) : (
        <>
          {words && !chosen && (
            <Button
              type="button"
              size="sm"
              variant="primary"
              disabled={busy || offline}
              onClick={() => void onUse("atlas")}
            >
              Use it
            </Button>
          )}
          <Button
            type="button"
            size="sm"
            variant="quiet"
            disabled={busy || offline}
            onClick={() => void signIn()}
          >
            Use a different account
          </Button>
        </>
      )}
    </Row>
  );
}
