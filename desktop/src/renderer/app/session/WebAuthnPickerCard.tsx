// WebAuthn hardware security-key multi-account picker with bounded no-key timeout.
import { useState } from "react";
import type { WebAuthnChallenge } from "../../../contract/generated";
import { answerOf } from "../../api";
import { useEngine } from "../../api/engine-context";
import { Plate } from "../../components/plate";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { attempt as tryCall } from "../../lib/attempt";
import { useCountdown } from "../../lib/timers";
import { cn } from "../../lib/utils";

type PickerPhase = "picking" | "waiting" | "timed_out" | "selected" | "cancelled";

export function WebAuthnPickerCard({
  challenge,
  sessionId,
  onResolved,
}: {
  challenge: WebAuthnChallenge;
  sessionId: string | null;
  onResolved?: (status: "selected" | "no_key_timeout" | "cancelled") => void;
}) {
  const engine = useEngine();
  const hasAccounts = challenge.accounts.length > 0;
  const [phase, setPhase] = useState<PickerPhase>(hasAccounts ? "picking" : "waiting");
  const [selectedId, setSelectedId] = useState<string>(challenge.accounts[0]?.credential_id ?? "");
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const totalSeconds = Math.max(1, Math.ceil((challenge.timeout_ms ?? 20_000) / 1000));

  const reportSelection = async (
    status: "selected" | "no_key_timeout" | "cancelled",
    credentialId?: string,
  ) => {
    setBusy(true);
    if (sessionId) {
      const done = await tryCall(
        engine
          .once("screen.webauthn_select", {
            session_id: sessionId,
            challenge_id: challenge.challenge_id,
            credential_id: credentialId ?? null,
            status,
          })
          .then(answerOf),
      );
      if (!done.ok) {
        setStatusMessage("Couldn't send security key status. Try again.");
        setBusy(false);
        return;
      }
      setStatusMessage(
        "message" in done.value ? done.value.message : "Security key selection updated.",
      );
    } else {
      setStatusMessage(
        status === "no_key_timeout"
          ? "No security key detected. Try again or sign in another way."
          : status === "selected"
            ? "Security key account selected."
            : "Security key sign-in cancelled.",
      );
    }
    setPhase(status === "no_key_timeout" ? "timed_out" : status);
    onResolved?.(status);
    setBusy(false);
  };

  const secondsLeft = useCountdown(phase === "waiting", totalSeconds, attempt, () => {
    void reportSelection("no_key_timeout");
  });

  const startKeyWait = () => {
    setAttempt((n) => n + 1);
    setStatusMessage(null);
    setPhase("waiting");
  };

  return (
    <div
      className="flex flex-col gap-2.5 rounded-[10px] bg-paper p-3"
      aria-label={`Security key sign-in for ${challenge.rp_id}`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="flex min-w-0 items-center gap-2.5 text-row font-medium text-ink">
          <Plate icon="key" />
          Choose a passkey for {challenge.rp_name ?? challenge.rp_id}
        </span>
        <Chip tone={phase === "timed_out" ? "work" : phase === "selected" ? "ok" : "plain"}>
          {phase === "waiting"
            ? `${secondsLeft}s left`
            : phase === "timed_out"
              ? "No key detected"
              : phase === "selected"
                ? "Selected"
                : `${challenge.accounts.length} account${challenge.accounts.length === 1 ? "" : "s"}`}
        </Chip>
      </div>

      {phase === "picking" && hasAccounts && (
        <>
          <div
            className="flex flex-col gap-1.5"
            role="radiogroup"
            aria-label="Security key accounts"
          >
            {challenge.accounts.map((account) => {
              const active = selectedId === account.credential_id;
              return (
                <button
                  key={account.credential_id}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  onClick={() => setSelectedId(account.credential_id)}
                  className={cn(
                    "flex w-full items-center justify-between gap-2 rounded-[10px] bg-paper-2 px-3 py-2 text-left transition-shadow duration-150",
                    active
                      ? "text-ink shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
                      : "text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair)] hover:shadow-[inset_0_0_0_1px_var(--color-ink-4)]",
                  )}
                >
                  <div className="flex min-w-0 flex-col">
                    <span className="truncate text-row font-medium text-ink">
                      {account.user_name}
                    </span>
                    {account.display_name && (
                      <span className="truncate text-faint text-ink-3">{account.display_name}</span>
                    )}
                  </div>
                  {account.authenticator_label && <Chip>{account.authenticator_label}</Chip>}
                </button>
              );
            })}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Button variant="ghost" size="sm" disabled={busy} onClick={startKeyWait}>
              Use a security key
            </Button>
            <Button
              size="sm"
              variant="primary"
              disabled={busy || !selectedId}
              onClick={() => void reportSelection("selected", selectedId)}
            >
              Continue with selected passkey
            </Button>
          </div>
        </>
      )}

      {phase === "waiting" && (
        <div className="flex flex-col gap-2">
          <p className="m-0 text-meta text-ink-2">Plug in or touch your security key.</p>
          <div className="flex justify-end gap-2">
            <Button
              variant="ghost"
              size="sm"
              disabled={busy}
              onClick={() => void reportSelection("cancelled")}
            >
              Cancel
            </Button>
            {hasAccounts && (
              <Button variant="quiet" size="sm" onClick={() => setPhase("picking")}>
                Pick saved account
              </Button>
            )}
          </div>
        </div>
      )}

      {phase === "timed_out" && (
        <div className="flex flex-col gap-2">
          <p role="status" className="m-0 text-faint text-ink-2">
            {statusMessage ??
              "No security key detected. Plug in your key and try again, or sign in another way."}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button variant="quiet" size="sm" onClick={startKeyWait}>
              Try again
            </Button>
            {hasAccounts && (
              <Button variant="ghost" size="sm" onClick={() => setPhase("picking")}>
                Choose account
              </Button>
            )}
          </div>
        </div>
      )}

      {(phase === "selected" || phase === "cancelled") && statusMessage && (
        <p role="status" className="m-0 text-faint text-ink-2">
          {statusMessage}
        </p>
      )}
    </div>
  );
}
