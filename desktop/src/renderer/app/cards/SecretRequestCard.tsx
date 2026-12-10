// The Secret request card: Atlas asks the user for an
// API key or token a command on the cloud computer needs, and the user pastes it into a masked box.
// It is an asked card under the reply whose request_secret step asked (`AskedCards.tsx`). The
// value lives only in this card's own state while typed: Submit sends it on its own request
// (`secret_request.submit`), never in the chat's messages, and the box is emptied once sent; the
// engine saves it for every later command and Atlas learns only its name. Dismiss
// (`secret_request.dismiss`) is a no.
import { answerOf } from "../../api";
import { useState } from "react";
import type { SecretRequest } from "../../../contract/generated";
import { useKeepAskedCard } from "../../api/asked-cards";
import { useEngine } from "../../api/engine-context";
import {
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
  CardProblem,
  type SettledLine,
} from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useCardRequest } from "./use-card-request";

export const STORED_SECURELY = "Stored securely, never shown to Atlas.";

function settledWords(request: SecretRequest): string {
  switch (request.state) {
    case "waiting":
      return "";
    case "saved":
      return `Saved. Commands on your cloud computer use it as $${request.name}.`;
    case "declined":
      return "Dismissed.";
    case "ended":
      return "No longer needed.";
  }
}

function settledLine(request: SecretRequest): SettledLine | null {
  switch (request.state) {
    case "waiting":
      return null;
    case "saved":
      return {
        icon: "lock",
        source: request.label,
        outcome: "Saved",
        tone: "success",
        detail: `Commands on your cloud computer use it as $${request.name}.`,
      };
    case "declined":
      return { icon: "lock", source: request.label, outcome: "Dismissed", tone: "quiet" };
    case "ended":
      return { icon: "lock", source: request.label, outcome: "No longer needed", tone: "quiet" };
  }
}

export function SecretRequestCard({ request }: { request: SecretRequest }) {
  const engine = useEngine();
  const kept = useKeepAskedCard("secret_request");
  const { busy, problem, request: send } = useCardRequest();
  const [action, setAction] = useState<"save" | "dismiss" | null>(null);
  const [value, setValue] = useState("");
  const submit = () => {
    const sent = value;
    setValue("");
    setAction("save");
    return send(async () => {
      kept(
        (
          await engine
            .once("secret_request.submit", { request_id: request.id, value: sent })
            .then(answerOf)
        ).request,
      );
    }, "Atlas couldn't save it.").finally(() => setAction(null));
  };
  const dismiss = () => {
    if (busy) return;
    setValue("");
    setAction("dismiss");
    return send(async () => {
      kept(
        (await engine.once("secret_request.dismiss", { request_id: request.id }).then(answerOf))
          .request,
      );
    }, "Atlas couldn't take that.").finally(() => setAction(null));
  };
  return (
    <CardFrame label={request.label} compact settled={settledLine(request)}>
      <CardHead icon="lock" kind="Secret" meta={request.name} />
      <div className="flex flex-col gap-1">
        <CardHeading>{request.label}</CardHeading>
        {request.state === "waiting" && request.description && (
          <p className="m-0 text-meta text-ink-2">{request.description}</p>
        )}
      </div>
      {request.state === "waiting" ? (
        <form
          className="flex flex-col gap-2.5"
          autoComplete="off"
          onSubmit={(event) => {
            event.preventDefault();
            if (value && !busy) void submit();
          }}
        >
          <input
            aria-label={request.label}
            className="rounded-inset border border-hair bg-paper px-3 py-2 text-body text-ink outline-none focus-visible:ring-2 focus-visible:ring-ink/30"
            type="password"
            autoComplete="off"
            spellCheck={false}
            placeholder={`Paste your ${request.label}`}
            value={value}
            disabled={busy}
            onChange={(event) => setValue(event.target.value)}
          />
          {problem && <CardProblem>{problem}</CardProblem>}
          <CardFoot
            menu={
              <span className="flex items-center gap-1.5 text-meta text-ink-3">
                <Icon name="shield" size="s" className="flex-none" />
                {STORED_SECURELY}
              </span>
            }
          >
            <Button
              type="button"
              size="sm"
              variant="decline"
              disabled={busy}
              onClick={() => void dismiss()}
            >
              Dismiss
            </Button>
            <CardMainKey type="submit" disabled={busy || !value}>
              {busy && action === "save" ? "Saving…" : "Submit"}
            </CardMainKey>
          </CardFoot>
        </form>
      ) : (
        <p className="m-0 text-body text-ink-2">{settledWords(request)}</p>
      )}
    </CardFrame>
  );
}
