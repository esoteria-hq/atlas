// Custom webhook setup keeps signing secrets transient and delivery verification separate from enabling.
import { answerOf } from "../../api";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type {
  WebhookBindingView,
  WebhookField,
  WebhookSetupResult,
} from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { ROUTINES_KEY } from "../../api/routines";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { attempt } from "../../lib/attempt";

const FIELD_KINDS = [
  "string",
  "number",
  "boolean",
] as const satisfies readonly WebhookField["kind"][];

const kindOf = (chosen: string, had: WebhookField["kind"]): WebhookField["kind"] =>
  FIELD_KINDS.find((kind) => kind === chosen) ?? had;

export function WebhookSetup({ routineId, enabled }: { routineId: string; enabled: boolean }) {
  const engine = useEngine();
  const queries = useQueryClient();
  const [fields, setFields] = useState<WebhookField[]>([
    { name: "subject", kind: "string", required: true },
  ]);
  const [secret, setSecret] = useState<WebhookSetupResult | null>(null);
  const [revealed, setRevealed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const bindings = useQuery({
    queryKey: ["webhooks", routineId],
    queryFn: () => engine.request("webhook.list", { routine_id: routineId }),
  });
  const connection = useQuery({
    queryKey: ["connection-server"],
    queryFn: async () => (await window.atlas.connection())?.serverUrl ?? "",
  });
  const server = connection.data ?? "";
  const serverUnread = connection.isError;
  async function act(operation: () => Promise<WebhookSetupResult | null>) {
    setBusy(true);
    setProblem(null);
    setRevealed(false);
    const done = await attempt(
      operation().then(async (result) => {
        if (result) setSecret(result);
        await bindings.refetch();
        await queries.invalidateQueries({ queryKey: ROUTINES_KEY });
      }),
    );
    if (!done.ok)
      setProblem(done.error instanceof Error ? done.error.message : "Webhook setup failed.");
    setBusy(false);
  }
  return (
    <section aria-label="Webhook setup" className="grid gap-3 text-meta">
      <h3 className="label m-0">Webhook setup</h3>
      <p className="m-0">
        Declare the fields the other app sends. Atlas accepts signed deliveries only. Verify a
        delivery before enabling this workflow.
        {!bindings.data?.webhooks.some((each) => each.callback_url) &&
          " Configure a public address or webhook relay in Settings to receive deliveries from the internet."}
      </p>
      {bindings.isError && <p role="alert">Webhook setup could not be loaded.</p>}
      {!bindings.data?.webhooks.length && !enabled && (
        <>
          <WebhookFields fields={fields} onChange={setFields} />
          <Button
            variant="quiet"
            disabled={busy || !fields.length || fields.some((field) => !field.name.trim())}
            onClick={() =>
              void act(() =>
                engine.once("webhook.create", { routine_id: routineId, fields }).then(answerOf),
              )
            }
          >
            Create signed webhook
          </Button>
        </>
      )}
      {secret && (
        <WebhookSecret
          secret={secret.secret}
          revealed={revealed}
          onReveal={() => setRevealed(!revealed)}
        />
      )}
      {bindings.data?.webhooks.map((binding) => (
        <WebhookBinding
          key={binding.route}
          binding={binding}
          server={server}
          enabled={enabled}
          busy={busy}
          routineId={routineId}
          act={act}
        />
      ))}
      {serverUnread && (
        <p role="alert">
          Atlas couldn't read its server address, so the callback URL shows only its path.
        </p>
      )}
      {problem && <p role="alert">{problem}</p>}
    </section>
  );
}

function WebhookFields({
  fields,
  onChange,
}: {
  fields: WebhookField[];
  onChange: (fields: WebhookField[]) => void;
}) {
  return (
    <div className="grid gap-2">
      {fields.map((field, index) => (
        <div key={index} className="flex gap-2">
          <input
            aria-label={`Event field ${index + 1}`}
            maxLength={64}
            value={field.name}
            onChange={(event) =>
              onChange(
                fields.map((value, i) =>
                  i === index ? { ...value, name: event.target.value } : value,
                ),
              )
            }
            className="min-w-0 flex-1 rounded-paper bg-paper-3 p-2"
          />
          <Select
            className="flex-none"
            size="sm"
            aria-label={`Field type ${index + 1}`}
            value={field.kind}
            onChange={(event) =>
              onChange(
                fields.map((value, i) =>
                  i === index ? { ...value, kind: kindOf(event.target.value, value.kind) } : value,
                ),
              )
            }
          >
            <option value="string">Text</option>
            <option value="number">Number</option>
            <option value="boolean">Yes or no</option>
          </Select>
          <Button variant="quiet" onClick={() => onChange(fields.filter((_, i) => i !== index))}>
            Remove field
          </Button>
        </div>
      ))}
      <Button
        variant="quiet"
        disabled={fields.length >= 16}
        onClick={() => onChange([...fields, { name: "", kind: "string", required: true }])}
      >
        Add event field
      </Button>
    </div>
  );
}

function WebhookSecret({
  secret,
  revealed,
  onReveal,
}: {
  secret: string;
  revealed: boolean;
  onReveal: () => void;
}) {
  return (
    <div className="grid gap-2">
      <label htmlFor="webhook-signing-secret">
        Signing secret. Copy it now; it is shown only here
      </label>
      <input
        id="webhook-signing-secret"
        type={revealed ? "text" : "password"}
        value={secret}
        readOnly
        autoComplete="off"
        className="rounded-paper bg-paper-3 p-2"
      />
      <Button variant="quiet" onClick={onReveal}>
        {revealed ? "Hide signing secret" : "Show signing secret"}
      </Button>
    </div>
  );
}

function WebhookBinding({
  binding,
  server,
  enabled,
  busy,
  routineId,
  act,
}: {
  binding: WebhookBindingView;
  server: string;
  enabled: boolean;
  busy: boolean;
  routineId: string;
  act: (operation: () => Promise<WebhookSetupResult | null>) => Promise<void>;
}) {
  const engine = useEngine();
  return (
    <div className="grid gap-2">
      <label htmlFor={`callback-${binding.route}`}>Callback URL</label>
      <input
        id={`callback-${binding.route}`}
        readOnly
        value={binding.callback_url ?? (server ? new URL(binding.path, server).href : binding.path)}
        className="rounded-paper bg-paper-3 p-2"
      />
      <p className="m-0">
        {binding.verified
          ? "A signed test delivery was verified."
          : "Waiting for a valid signed test delivery."}
      </p>
      <p className="m-0">
        Fields:{" "}
        {binding.fields
          .map((field) => `${field.name} (${field.kind}${field.required ? ", required" : ""})`)
          .join(", ")}
      </p>
      <Button
        variant="quiet"
        disabled={busy}
        onClick={() =>
          void act(async () => {
            await engine.request("webhook.history", { route: binding.route });
            return null;
          })
        }
      >
        Check test delivery
      </Button>
      <Button
        variant="quiet"
        disabled={busy}
        onClick={() =>
          void act(() => engine.once("webhook.rotate", { route: binding.route }).then(answerOf))
        }
      >
        Rotate signing secret
      </Button>
      {!enabled && (
        <Button
          variant="primary"
          disabled={busy || !binding.verified}
          onClick={() =>
            void act(async () => {
              await engine.once("routine.set", { routine_id: routineId, enabled: true });
              return null;
            })
          }
        >
          Enable verified workflow
        </Button>
      )}
    </div>
  );
}
