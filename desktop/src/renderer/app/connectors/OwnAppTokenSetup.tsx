// A connection through the user's own app where the provider's sign-in can't come back to this
// Atlas
// (Slack's returns only to https).
import { type FormEvent, useState } from "react";
import { reason } from "../../api";
import type { Connector, KeyField, OwnTokenApp } from "../../api/connectors";
import { useConnectorsApi } from "../../api/engine-connectors";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { possessive } from "../../lib/words";
import { TypedField } from "./TypedField";

export function OwnAppTokenSetup({
  c,
  app,
  onDone,
}: {
  c: Connector;
  app: OwnTokenApp;
  onDone: (said: string) => void;
}) {
  const connectorsApi = useConnectorsApi();
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const field: KeyField = {
    id: "token",
    label: app.tokenName,
    placeholder: `starts ${app.tokenPrefix}`,
    secret: true,
  };
  async function connect(event: FormEvent) {
    event.preventDefault();
    if (!token.trim() || busy) return;
    setBusy(true);
    setRefusal(null);
    const connected = await attempt(connectorsApi.connectOwnApp(c.id, token.trim()));
    setBusy(false);
    if (!connected.ok) {
      setRefusal(reason(connected.error));
      return;
    }
    onDone(connected.value ? `Connected as ${connected.value}.` : "Connected.");
  }
  return (
    <div className="flex flex-col gap-3">
      <p className="m-0 text-body">
        {app.builtIn
          ? `An app of your own reads channel history faster: ${c.name} lets Atlas's app read 15 messages a minute. Make it once from the manifest below, then paste the ${app.tokenName} it shows here.`
          : `${possessive(c.name)} sign-in can't come back to an Atlas on your own computer, so Atlas connects through a ${c.name} app of your own, made from the manifest below. Make it once, then paste the ${app.tokenName} it shows here.`}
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
      <Manifest name={c.name} manifest={app.manifest} />
      <form
        autoComplete="off"
        onSubmit={(event) => void connect(event)}
        className="flex flex-col gap-2.5"
      >
        <TypedField field={field} value={token} onChange={setToken} />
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
            disabled={!token.trim() || busy}
            aria-busy={busy || undefined}
            aria-label={app.builtIn ? "Connect with your token" : `Connect ${c.name}`}
          >
            {busy ? "Checking" : "Connect"}
            <Icon name="check" size="s" />
          </Button>
        </div>
      </form>
    </div>
  );
}

export function OwnAppTokenInstead({
  c,
  app,
  onDone,
}: {
  c: Connector;
  app: OwnTokenApp;
  onDone: (said: string) => void;
}) {
  return (
    <details className="text-meta text-ink-2">
      <summary className="cursor-pointer">Use your own {c.name} app instead</summary>
      <div className="pt-3">
        <OwnAppTokenSetup c={c} app={app} onDone={onDone} />
      </div>
    </details>
  );
}

function Manifest({ name, manifest }: { name: string; manifest: string }) {
  const [copied, setCopied] = useState(false);
  const save = async () => {
    const saved = await window.atlas.files
      .saveToDownloads(`${name} app manifest.json`, new TextEncoder().encode(manifest))
      .catch(() => null);
    toast(saved ? "Saved the manifest to Downloads." : "Atlas couldn't save it to Downloads.");
  };
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center gap-2">
        <p className="m-0 label flex-1 text-ink-3">Manifest</p>
        <Button
          variant="ghost"
          size="sm"
          aria-label="Copy the manifest"
          onClick={() => {
            void navigator.clipboard?.writeText(manifest);
            setCopied(true);
          }}
        >
          <Icon name="copy" size="xs" />
          {copied ? "Copied" : "Copy"}
        </Button>
        <Button
          variant="ghost"
          size="sm"
          aria-label="Save the manifest to Downloads"
          onClick={() => void save()}
        >
          <Icon name="download" size="xs" />
          Download
        </Button>
      </div>
      <pre
        aria-label="Manifest"
        className="m-0 max-h-48 overflow-auto rounded-inset bg-paper-2 p-3 font-mono text-faint text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
      >
        {manifest}
      </pre>
    </div>
  );
}
