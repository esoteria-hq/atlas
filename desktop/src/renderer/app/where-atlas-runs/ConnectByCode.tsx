// The connect code's box, in Settings › Where Atlas runs and Welcome's Connect to Atlas on another
// computer (docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md):
// Paste the connect code and Connect. Main checks the Atlas the code names before anything
// changes; once it takes it, Atlas opens again on that computer's Atlas. A code that changes
// nothing says why in plain words.
import { type FormEvent, useState } from "react";
import type { ConnectRefusal } from "../../../shared/where-atlas-runs";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { computerWord } from "../../lib/platform";
import { cn } from "../../lib/utils";

const FIELD =
  "min-w-0 flex-1 rounded-[10px] bg-paper-3 px-3 py-2 text-meta text-ink outline-none placeholder:text-ink-3 focus-visible:outline-2 focus-visible:outline-ink disabled:opacity-60";

/** Why a code changed nothing, in the user's words; `at` is the address the code named. */
const REFUSED: Record<ConnectRefusal, (at: string) => string> = {
  "not-a-code": () =>
    "That isn't a connect code. On the computer Atlas runs on, run atlas connect and paste the whole code it prints.",
  unreachable: (at) =>
    `Atlas didn't answer at ${at}. Check that computer is on with Atlas running, and that this ${computerWord()} can reach it on your network or Tailscale.`,
  refused: () =>
    "That Atlas didn't take this code. Run atlas connect there again and paste the new code.",
  "not-atlas": (at) =>
    `Something answered at ${at}, but it isn't Atlas. Check the address you gave atlas connect.`,
  "app-too-old": () => "That Atlas needs a newer Atlas app. Update this app, then connect again.",
};

type Step =
  | { readonly at: "typing" }
  | { readonly at: "checking" }
  | { readonly at: "refused"; readonly says: string }
  | { readonly at: "stuck" };

export function ConnectByCode({
  className,
  takesFocus,
}: {
  className?: string;
  /** The field takes focus as it shows: the takeover's one field. */
  takesFocus?: boolean;
}) {
  const [code, setCode] = useState("");
  const [step, setStep] = useState<Step>({ at: "typing" });
  const checking = step.at === "checking";

  const connect = async (event: FormEvent) => {
    event.preventDefault();
    const bridge = window.atlas.whereAtlasRuns;
    if (!bridge) return;
    setStep({ at: "checking" });
    const connected = await attempt(bridge.connect(code));
    if (!connected.ok) {
      setStep({ at: "refused", says: "Atlas couldn't check that code. Nothing changed." });
      return;
    }
    const outcome = connected.value;
    if (!outcome.ok) {
      setStep({
        at: "refused",
        says: `${REFUSED[outcome.why](outcome.address ?? "")} Nothing changed.`,
      });
      return;
    }
    const reopened = await attempt(window.atlas.signIn.reopen());
    if (!reopened.ok) setStep({ at: "stuck" });
  };

  return (
    <form
      aria-label="Connect to another computer"
      className={cn("flex flex-col gap-2", className)}
      onSubmit={(event) => void connect(event)}
    >
      <div className="flex flex-wrap items-center gap-2">
        <input
          aria-label="Paste the connect code"
          placeholder="Paste the connect code"
          className={FIELD}
          type="password"
          autoComplete="off"
          spellCheck={false}
          autoFocus={takesFocus}
          value={code}
          disabled={checking}
          onChange={(event) => {
            setCode(event.target.value);
            if (step.at === "refused") setStep({ at: "typing" });
          }}
        />
        <Button type="submit" variant="primary" disabled={checking || !code.trim()}>
          {checking ? "Connecting…" : "Connect"}
        </Button>
      </div>
      {step.at === "refused" && (
        <p role="alert" className="m-0 px-1 text-meta text-ink-2">
          {step.says}
        </p>
      )}
      {step.at === "stuck" && (
        <p role="alert" className="m-0 px-1 text-meta text-ink-2">
          Atlas is connected there but couldn&apos;t open again by itself. Quit Atlas and open it
          again.
        </p>
      )}
    </form>
  );
}
