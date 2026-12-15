// In-chat 1Password Brokered login card: displays Goal, Reason, 1-5 requested logins with
// neutral field badges, a live 10-minute countdown pill, a masked inline handoff step,
// [data-working] Plum filling indicator, Ink-on-Chalk settled receipt, and recovery paths.
import { useId, useState } from "react";
import { useKeepAskedCard } from "../../api/asked-cards";
import { useEngine } from "../../api/engine-context";
import {
  approveOnePasswordLogin,
  declineOnePasswordLogin,
  type OnePasswordLoginCardView,
  type OnePasswordLoginPart,
  type OnePasswordRequestedLogin,
  retryOnePasswordFill,
} from "../../api/onepassword";
import {
  CardFrame,
  CardHead,
  CardHeading,
  CardProblem,
  CardSub,
  type SettledLine,
} from "../../components/card-frame";
import { CardStatePill } from "../../components/card-state";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { useCardRequest } from "./use-card-request";

const MS_EPOCH_THRESHOLD = 1_000_000_000_000;
const DEFAULT_PARTS: OnePasswordLoginPart[] = ["username", "password"];
const MAX_SHOWN_LOGINS = 5;

const PART_LABELS: { [P in OnePasswordLoginPart]: string } = {
  username: "Username",
  password: "Password",
  totp: "One-time code",
};

function toEpochMs(timestamp: number): number {
  return timestamp >= MS_EPOCH_THRESHOLD ? timestamp : timestamp * 1_000;
}

function formatCountdown(remainingMs: number): string {
  const totalSeconds = Math.max(0, Math.ceil(remainingMs / 1_000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `Expires in ${minutes}m ${String(seconds).padStart(2, "0")}s`;
}

function effectiveParts(login: OnePasswordRequestedLogin): OnePasswordLoginPart[] {
  return login.parts.length > 0 ? login.parts : DEFAULT_PARTS;
}

function fieldKey(origin: string, part: OnePasswordLoginPart): string {
  return `${origin}::${part}`;
}

function isPairingError(errorCode: string | null): boolean {
  return (
    errorCode !== null &&
    (errorCode.startsWith("pairing") ||
      errorCode === "not_connected" ||
      errorCode === "disconnected")
  );
}

function settledLineOf(card: OnePasswordLoginCardView): SettledLine | undefined {
  switch (card.status) {
    case "filled":
      return {
        icon: "lock",
        source: "1Password",
        outcome: "Filled via 1Password",
        tone: "success",
      };
    case "declined":
      return {
        icon: "lock",
        source: "1Password",
        outcome: card.error_code === "fallback_to_form" ? "Using login form instead" : "Declined",
        tone: "quiet",
      };
    case "ended":
      return {
        icon: "lock",
        source: "1Password",
        outcome: "Ended",
        tone: "stopped",
      };
    case "pending":
    case "approved":
    case "filling":
    case "failed":
    case "expired":
      return undefined;
  }
}

export function OnePasswordLoginCard({ card }: { card: OnePasswordLoginCardView }) {
  const now = useNow(1_000);
  const expiresAtMs = toEpochMs(card.expires_at);
  const remainingMs = expiresAtMs - now;
  const expired =
    card.status === "expired" ||
    card.error_code === "approval_expired" ||
    (card.status === "pending" && remainingMs <= 0);
  const settled = settledLineOf(card);
  const shownLogins = card.logins.slice(0, MAX_SHOWN_LOGINS);

  const tag =
    card.status === "pending" && !expired ? (
      <Chip tone="plain">{formatCountdown(remainingMs)}</Chip>
    ) : card.status === "approved" || card.status === "filling" ? (
      <span className="inline-flex items-center gap-1.5" data-working="">
        {card.status === "approved" && remainingMs > 0 && (
          <Chip tone="plain">{formatCountdown(remainingMs)}</Chip>
        )}
        <CardStatePill
          state={{
            tone: "working",
            word: card.status === "filling" ? "Filling in browser" : "Approved",
          }}
        />
      </span>
    ) : expired ? (
      <CardStatePill state={{ tone: "stopped", word: "Expired" }} />
    ) : card.status === "failed" ? (
      <CardStatePill
        state={{
          tone: "failure",
          word:
            card.error_code === "extension_sleeping"
              ? "Extension sleeping"
              : isPairingError(card.error_code ?? null)
                ? "Needs reconnection"
                : "Fill failed",
        }}
      />
    ) : undefined;

  return (
    <CardFrame label={card.goal} compact settled={settled}>
      <CardHead icon="lock" source="1Password" kind="Brokered login" tag={tag} />
      <div className="flex flex-col gap-1">
        <CardHeading>{card.goal}</CardHeading>
        {card.reason && <CardSub>{card.reason}</CardSub>}
      </div>

      {shownLogins.length > 0 && (
        <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
          {shownLogins.map((login) => (
            <li
              key={login.origin}
              className="flex flex-wrap items-center justify-between gap-2 rounded-[6px] border border-hair bg-paper px-2.5 py-2"
            >
              <div className="min-w-0">
                <p className="m-0 text-meta font-medium text-ink">{login.label}</p>
                {login.site !== login.label && (
                  <p className="m-0 text-faint text-ink-3">{login.site}</p>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-1">
                {effectiveParts(login).map((part) => (
                  <Chip key={part} tone="plain">
                    {PART_LABELS[part]}
                  </Chip>
                ))}
              </div>
            </li>
          ))}
        </ul>
      )}

      <p className="m-0 text-faint text-ink-3">
        Filled directly into the browser. Atlas never saves or sees these passwords.
      </p>

      <OnePasswordCardBody card={card} logins={shownLogins} expired={expired} />
    </CardFrame>
  );
}

function OnePasswordCardBody({
  card,
  logins,
  expired,
}: {
  card: OnePasswordLoginCardView;
  logins: OnePasswordRequestedLogin[];
  expired: boolean;
}) {
  const engine = useEngine();
  const navigator = useNavigator();
  const keepCard = useKeepAskedCard("onepassword_login");
  const { busy, problem, request } = useCardRequest();
  const [handoffOpen, setHandoffOpen] = useState(false);
  const [drafts, setDrafts] = useState<{ [key: string]: string }>({});
  const formId = useId();

  const handleDecline = (fallbackToForm: boolean) => {
    setDrafts({});
    setHandoffOpen(false);
    void request(async () => {
      const updated = await declineOnePasswordLogin(engine, card.id, fallbackToForm);
      if (updated) keepCard(updated);
    }, "Couldn't update that 1Password request.");
  };

  const handleRetry = () => {
    void request(async () => {
      const updated = await retryOnePasswordFill(engine, card.id);
      if (updated) keepCard(updated);
    }, "Couldn't retry filling with 1Password.");
  };

  const handleApproveSubmit = () => {
    const credentials = logins.map((login) => {
      const parts = effectiveParts(login);
      const username = drafts[fieldKey(login.origin, "username")]?.trim() ?? "";
      const password = drafts[fieldKey(login.origin, "password")] ?? "";
      const totp = drafts[fieldKey(login.origin, "totp")]?.trim() ?? "";
      return {
        origin: login.origin,
        ...(parts.includes("username") ? { username: username || null } : {}),
        ...(parts.includes("password") ? { password: password || null } : {}),
        ...(parts.includes("totp") ? { totp: totp || null } : {}),
      };
    });
    // Wipe secrets immediately before waiting on the engine response.
    setDrafts({});
    setHandoffOpen(false);
    void request(async () => {
      const updated = await approveOnePasswordLogin(engine, card.id, credentials);
      if (updated) keepCard(updated);
    }, "Couldn't approve the 1Password login.");
  };

  if (expired) {
    return (
      <div className="flex flex-col gap-2">
        <p className="m-0 text-meta text-ink-2">
          10-minute approval expired. Ask Atlas to request access again.
        </p>
        {problem && <CardProblem>{problem}</CardProblem>}
      </div>
    );
  }

  if (card.status === "approved" || card.status === "filling") {
    return (
      <div className="flex items-center gap-2 text-meta text-ink-2" data-working="">
        <span>
          {card.status === "filling"
            ? "1Password is filling your approved logins directly into the browser."
            : "Approved. Waiting for 1Password to fill the requested logins."}
        </span>
      </div>
    );
  }

  if (card.status === "failed") {
    const sleeping = card.error_code === "extension_sleeping";
    const pairing = isPairingError(card.error_code ?? null);
    return (
      <div className="flex flex-col gap-2.5">
        {card.error_message && <p className="m-0 text-meta text-ink-2">{card.error_message}</p>}
        <p className="m-0 text-faint text-ink-3">
          {sleeping
            ? "Click the 1Password extension in your browser to wake it, then try again."
            : pairing
              ? "Open Settings › Connectors › 1Password to reconnect, then try again."
              : "You can retry 1Password fill or switch to the regular browser login form."}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="primary" size="sm" disabled={busy} onClick={handleRetry}>
            {sleeping ? "Wake extension & retry" : "Retry fill"}
          </Button>
          {pairing && (
            <Button
              variant="quiet"
              size="sm"
              disabled={busy}
              onClick={() => navigator.go("connectors")}
            >
              Open Connectors
            </Button>
          )}
          <Button variant="quiet" size="sm" disabled={busy} onClick={() => handleDecline(true)}>
            Use login form instead
          </Button>
        </div>
        {problem && <CardProblem>{problem}</CardProblem>}
      </div>
    );
  }

  if (card.status !== "pending") {
    return (
      <div className="flex flex-col gap-1">
        <p className="m-0 text-meta text-ink-2">
          {card.status === "filled"
            ? "Filled via 1Password"
            : card.status === "declined"
              ? card.error_code === "fallback_to_form"
                ? "Switched to the browser login form."
                : "Declined 1Password access."
              : "1Password request ended."}
        </p>
        {problem && <CardProblem>{problem}</CardProblem>}
      </div>
    );
  }

  if (handoffOpen) {
    return (
      <form
        className="flex flex-col gap-2.5 rounded-[10px] border border-edge bg-paper p-3"
        autoComplete="off"
        onSubmit={(event) => {
          event.preventDefault();
          if (!busy) handleApproveSubmit();
        }}
      >
        <p className="m-0 text-meta text-ink-2">
          Confirm in your 1Password app or extension, or enter handoff values to send directly to
          the browser.
        </p>
        {logins.map((login) => (
          <div key={login.origin} className="flex flex-col gap-2">
            {logins.length > 1 && (
              <p className="m-0 text-faint font-medium text-ink-2">{login.label}</p>
            )}
            {effectiveParts(login).map((part) => {
              const key = fieldKey(login.origin, part);
              const inputId = `${formId}-${key}`;
              const labelText = `${login.label} ${PART_LABELS[part]}`;
              return (
                <div key={key} className="flex flex-col gap-1">
                  <label htmlFor={inputId} className="text-faint font-medium text-ink-2">
                    {labelText}
                  </label>
                  <input
                    id={inputId}
                    type="password"
                    data-private=""
                    autoComplete="off"
                    spellCheck={false}
                    placeholder={PART_LABELS[part]}
                    value={drafts[key] ?? ""}
                    disabled={busy}
                    onChange={(event) => {
                      const nextValue = event.target.value;
                      setDrafts((current) => ({ ...current, [key]: nextValue }));
                    }}
                    className="h-8 rounded-[6px] border border-edge bg-paper-2 px-2.5 text-body text-ink placeholder:text-ink-3 focus:outline-none focus:ring-1 focus:ring-ink"
                  />
                </div>
              );
            })}
          </div>
        ))}
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <Button type="submit" variant="primary" size="sm" disabled={busy}>
            Confirm & fill
          </Button>
          <Button
            type="button"
            variant="quiet"
            size="sm"
            disabled={busy}
            onClick={() => {
              setDrafts({});
              setHandoffOpen(false);
            }}
          >
            Cancel
          </Button>
        </div>
        {problem && <CardProblem>{problem}</CardProblem>}
      </form>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="primary" size="sm" disabled={busy} onClick={() => setHandoffOpen(true)}>
          Approve in 1Password
        </Button>
        <Button variant="quiet" size="sm" disabled={busy} onClick={() => handleDecline(true)}>
          Use login form instead
        </Button>
        <Button variant="quiet" size="sm" disabled={busy} onClick={() => handleDecline(false)}>
          Decline
        </Button>
      </div>
      {problem && <CardProblem>{problem}</CardProblem>}
    </div>
  );
}
