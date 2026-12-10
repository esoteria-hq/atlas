// A sign-in through the user's own app with the provider, on an Atlas with no app of Esoteria's
// there.
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { reason } from "../../api";
import {
  type Connector,
  CONNECTORS_KEY,
  type KeyField,
  type OwnClientApp,
} from "../../api/connectors";
import { useConnectorsApi } from "../../api/engine-connectors";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { possessive } from "../../lib/words";
import { TypedField } from "./TypedField";

const CLIENT_ID: KeyField = { id: "client_id", label: "Client ID" };
const CLIENT_SECRET: KeyField = { id: "client_secret", label: "Client secret", secret: true };

function isNonLocalHttp(address: string): boolean {
  try {
    const parsed = new URL(address);
    if (parsed.protocol !== "http:") return false;
    return !["localhost", "127.0.0.1", "::1"].includes(parsed.hostname.toLowerCase());
  } catch {
    return false;
  }
}

function ReturnAddressWarning({ address }: { address: string }) {
  if (!isNonLocalHttp(address)) return null;
  return (
    <p role="note" className="m-0 rounded-[10px] bg-paper-3 px-3 py-2 text-faint text-ink-2">
      Most providers reject non-localhost <code>http://</code> return addresses. Serve Atlas over{" "}
      <code>https://</code> (for example behind Caddy or Tailscale HTTPS) or use{" "}
      <code>http://localhost</code>.
    </p>
  );
}

export function OwnAppSetup({
  c,
  app,
  folded = false,
}: {
  c: Connector;
  app: OwnClientApp;
  folded?: boolean;
}) {
  const connectorsApi = useConnectorsApi();
  const queries = useQueryClient();
  const [clientId, setClientId] = useState("");
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const ready = !!clientId.trim() && !!secret.trim();
  async function save(event: FormEvent) {
    event.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    setRefusal(null);
    const saved = await attempt(connectorsApi.saveOwnApp(c.id, clientId.trim(), secret.trim()));
    setBusy(false);
    if (!saved.ok) {
      setRefusal(reason(saved.error));
      return;
    }
    await queries.invalidateQueries({ queryKey: CONNECTORS_KEY });
  }
  return (
    <div className="flex flex-col gap-3">
      <p className="m-0 text-body">
        {app.builtIn
          ? `To sign in through an app of your own instead of Atlas's, make it once in your ${c.name} account, then paste its client ID and secret here.`
          : folded
            ? `To sign in to ${c.name} instead of pasting a key, make an app of your own once in your ${c.name} account, then paste its client ID and secret here.`
            : `This Atlas signs in to ${c.name} through an app of your own, made in your ${c.name} account. Make it once, then paste its client ID and secret here.`}
      </p>
      <ol
        aria-label={`Making your ${c.name} app`}
        className="m-0 flex list-decimal flex-col gap-1.5 pl-5 text-meta"
      >
        {app.steps.map((step) => (
          <li key={step}>{step}</li>
        ))}
      </ol>
      <div className="flex">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => window.atlas.links.open(app.console)}
        >
          <Icon name="out" size="xs" />
          Open {possessive(c.name)} page
        </Button>
      </div>
      <Copyable label="Return address" value={app.returnAddress} />
      <ReturnAddressWarning address={app.returnAddress} />
      {app.scopes.length > 0 && <Copyable label="Scopes" value={app.scopes.join(" ")} />}
      {app.optionalScopes.length > 0 && (
        <Copyable label="Optional scopes" value={app.optionalScopes.join(" ")} />
      )}
      <form
        autoComplete="off"
        onSubmit={(event) => void save(event)}
        className="flex flex-col gap-2.5"
      >
        <TypedField field={CLIENT_ID} value={clientId} onChange={setClientId} />
        <TypedField field={CLIENT_SECRET} value={secret} onChange={setSecret} />
        {refusal && (
          <p role="alert" className="m-0 text-meta">
            {refusal}
          </p>
        )}
        <div className="flex">
          <Button
            keepWidth
            type="submit"
            variant="primary"
            disabled={!ready || busy}
            aria-busy={busy || undefined}
            aria-label={`Save your ${c.name} app`}
          >
            {busy ? "Saving" : "Save"}
            <Icon name="check" size="s" />
          </Button>
        </div>
      </form>
    </div>
  );
}

/** The own app's steps, folded: for a user Google's cap on an unverified app turns away. */
export function OwnAppInstead({ c, app }: { c: Connector; app: OwnClientApp }) {
  return (
    <details className="text-meta text-ink-2">
      <summary className="cursor-pointer">Use your own {c.name} app instead</summary>
      <div className="pt-3">
        <OwnAppSetup c={c} app={app} folded />
      </div>
    </details>
  );
}

export function OwnAppSaved({ c, app }: { c: Connector; app: OwnClientApp }) {
  const connectorsApi = useConnectorsApi();
  const queries = useQueryClient();
  const [busy, setBusy] = useState(false);
  const change = async () => {
    setBusy(true);
    const removed = await attempt(connectorsApi.removeOwnApp(c.id));
    setBusy(false);
    if (!removed.ok) {
      toast(`Atlas couldn't change your ${c.name} app. ${reason(removed.error)}`);
      return;
    }
    await queries.invalidateQueries({ queryKey: CONNECTORS_KEY });
  };
  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex items-center gap-2 text-meta text-ink-2">
        <Icon name="key" size="xs" />
        <p className="m-0 min-w-0 flex-1">
          Signs in through your app{" "}
          <code aria-label={`Your ${c.name} app's client ID`} className="font-mono text-faint">
            {app.clientId}
          </code>
        </p>
        {c.status === "off" && (
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            aria-busy={busy || undefined}
            aria-label={`Change your ${c.name} app`}
            onClick={() => void change()}
          >
            Change
          </Button>
        )}
      </div>
      <Copyable label="Return address" value={app.returnAddress} />
      <ReturnAddressWarning address={app.returnAddress} />
    </div>
  );
}

function Copyable({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex flex-col gap-1">
      <p className="m-0 label text-ink-3">{label}</p>
      <div className="flex items-center gap-2 rounded-inset bg-paper-2 p-2 pl-3 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
        <code
          aria-label={label}
          className="min-w-0 flex-1 font-mono text-faint break-all text-ink-2"
        >
          {value}
        </code>
        <Button
          variant="ghost"
          size="sm"
          aria-label={`Copy the ${label.toLowerCase()}`}
          onClick={() => {
            void navigator.clipboard?.writeText(value);
            setCopied(true);
          }}
        >
          <Icon name="copy" size="xs" />
          {copied ? "Copied" : "Copy"}
        </Button>
      </div>
    </div>
  );
}
