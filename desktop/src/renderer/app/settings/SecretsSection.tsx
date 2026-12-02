// Settings › Vault's Secrets (GLOSSARY: Secret): the API keys and tokens saved for the cloud
// computer's commands, which every command has as `$NAME`. Listed by name only (`secret.list`); the
// user adds one or replaces one by name with a masked box (`secret.save`), and deletes one
// (`secret.delete`), after which no command gets it. A value is never shown, here or anywhere.
// The Vault's last group: its Add by its heading, its secrets in its box, and the form under them.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { SECRETS_KEY, secretsQuery } from "../../api/vault-reads";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { BOX, Group, NOTE } from "./settings-parts";
const INPUT =
  "rounded-inset border border-hair bg-paper px-3 py-2 text-body text-ink outline-none focus-visible:ring-2 focus-visible:ring-ink/30";

export function SecretsSection() {
  const engine = useEngine();
  const offline = useOffline();
  const read = useQuery(secretsQuery(engine));
  const [adding, setAdding] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const count = read.data?.length ?? 0;
  return (
    <Group
      title="Secrets"
      sub="API keys your cloud computer's scripts use, as $NAME."
      action={
        adding === null && (
          <Button
            size="sm"
            aria-label="Add a secret"
            disabled={offline}
            onClick={() => setAdding("")}
          >
            Add
          </Button>
        )
      }
    >
      {read.isError ? (
        <p className={NOTE}>{reason(read.error)}</p>
      ) : (
        read.data && count === 0 && adding === null && <p className={NOTE}>None yet</p>
      )}
      {(count > 0 || adding !== null) && (
        <div className={BOX}>
          {count > 0 && (
            <ul
              aria-label="Secrets for commands"
              className="m-0 list-none p-0 [&>li+li]:border-t [&>li+li]:border-hair-2"
            >
              {read.data?.map(({ name }) => (
                <li key={name} className="flex items-center gap-3 px-5 py-3">
                  <code className="min-w-0 flex-1 truncate text-body">{name}</code>
                  {deleting === name ? (
                    <DeleteSecret name={name} onDone={() => setDeleting(null)} />
                  ) : (
                    <>
                      <Button
                        size="sm"
                        variant="quiet"
                        disabled={offline}
                        onClick={() => setAdding(name)}
                      >
                        Replace
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`Delete ${name}`}
                        disabled={offline}
                        onClick={() => setDeleting(name)}
                      >
                        Delete
                      </Button>
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}
          {adding !== null && (
            <div className="px-5 py-3">
              <SecretForm name={adding} onDone={() => setAdding(null)} />
            </div>
          )}
        </div>
      )}
    </Group>
  );
}

/** Add a secret, or replace the one named `name`: the name, and the value in a masked box. */
function SecretForm({ name, onDone }: { name: string; onDone: () => void }) {
  const engine = useEngine();
  const queries = useQueryClient();
  const [named, setNamed] = useState(name);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const save = async (event: FormEvent) => {
    event.preventDefault();
    const sent = value;
    // Emptied as it goes: nothing typed stays on the page once sent.
    setValue("");
    setBusy(true);
    setProblem(null);
    const saved = await attempt(
      engine.once("secret.save", { name: named.trim(), value: sent }).then(async () => {
        await queries.invalidateQueries({ queryKey: SECRETS_KEY });
        onDone();
      }),
    );
    if (!saved.ok) setProblem(reason(saved.error));
    setBusy(false);
  };
  return (
    <form
      aria-label={name ? `Replace ${name}` : "Add a secret"}
      className="flex flex-col gap-2"
      autoComplete="off"
      onSubmit={(event) => void save(event)}
    >
      <label className="flex flex-col gap-1 text-meta font-medium text-ink-2">
        Name
        <input
          className={INPUT}
          value={named}
          disabled={busy || !!name}
          placeholder="STRIPE_API_KEY"
          spellCheck={false}
          onChange={(event) => setNamed(event.target.value)}
        />
      </label>
      <label className="flex flex-col gap-1 text-meta font-medium text-ink-2">
        Value
        <input
          className={INPUT}
          type="password"
          autoComplete="off"
          spellCheck={false}
          value={value}
          disabled={busy}
          onChange={(event) => setValue(event.target.value)}
        />
      </label>
      {problem && <p className="m-0 text-meta text-ink-2">{problem}</p>}
      <div className="flex gap-2">
        <Button
          type="submit"
          size="sm"
          variant="primary"
          disabled={busy || !named.trim() || !value}
        >
          Save
        </Button>
        <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** Delete the secret `name` once the user confirms. */
function DeleteSecret({ name, onDone }: { name: string; onDone: () => void }) {
  const engine = useEngine();
  const queries = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const remove = async () => {
    setBusy(true);
    try {
      await engine.once("secret.delete", { name });
      await queries.invalidateQueries({ queryKey: SECRETS_KEY });
      onDone();
    } catch (error) {
      setProblem(reason(error));
      setBusy(false);
    }
  };
  return (
    <span className="flex items-center gap-2">
      {problem && <span className="text-meta text-ink-2">{problem}</span>}
      <Button size="sm" variant="deny" disabled={busy} onClick={() => void remove()}>
        Delete {name}
      </Button>
      <Button size="sm" variant="ghost" disabled={busy} onClick={onDone}>
        Keep it
      </Button>
    </span>
  );
}
