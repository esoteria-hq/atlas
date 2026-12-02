// The Secret request card (GLOSSARY: Secret), Grok Bot's secret-request: Atlas asks the user for an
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
  CardProblem,
} from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import { useCardRequest } from "./use-card-request";

/** What the card says of where the value goes, as Grok Bot's says it. */
export const STORED_SECURELY = "Stored securely, never shown to Atlas.";

/** What a settled card says in place of its box. */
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

/** One Secret request: its masked box while it waits, else how it ended. */
export function SecretRequestCard({ request }: { request: SecretRequest }) {
  const engine = useEngine();
  const kept = useKeepAskedCard("secret_request");
  const { busy, problem, request: send } = useCardRequest();
  const [value, setValue] = useState("");
  const submit = () => {
    const sent = value;
    // Emptied as it goes: nothing the user pasted stays on the page once sent.
    setValue("");
    return send(async () => {
      kept(
        (
          await engine
            .once("secret_request.submit", { request_id: request.id, value: sent })
            .then(answerOf)
        ).request,
      );
    }, "Atlas couldn't save it.");
  };
  const dismiss = () =>
    send(async () => {
      setValue("");
      kept(
        (await engine.once("secret_request.dismiss", { request_id: request.id }).then(answerOf))
          .request,
      );
    }, "Atlas couldn't take that.");
  return (
    <CardFrame label={request.label} compact>
      <div className="flex flex-col gap-3">
        <CardHead icon="lock" kind="Secret" meta={request.name} />
        <CardHeading>{request.label}</CardHeading>
        {request.state === "waiting" ? (
          <form
            className="flex flex-col gap-3"
            autoComplete="off"
            onSubmit={(event) => {
              event.preventDefault();
              if (value && !busy) void submit();
            }}
          >
            {request.description && (
              <p className="m-0 text-meta text-ink-2">{request.description}</p>
            )}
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
            <p className="m-0 text-meta text-ink-3">{STORED_SECURELY}</p>
            <CardFoot>
              <Button type="button" size="sm" variant="decline" disabled={busy} onClick={dismiss}>
                Dismiss
              </Button>
              <Button type="submit" size="sm" variant="primary" disabled={busy || !value}>
                Submit
              </Button>
            </CardFoot>
          </form>
        ) : (
          <p className="m-0 text-body text-ink-2">{settledWords(request)}</p>
        )}
        {problem && <CardProblem>{problem}</CardProblem>}
      </div>
    </CardFrame>
  );
}
