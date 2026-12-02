// The one-time provider setup returned by connection.add_key. It stays in this drawer's state;
// connection.list and the saved page copy never hold a webhook verification token.
import { useState } from "react";
import type { MessagingSetupView } from "../../../contract/generated";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";

export function MessagingSetup({
  setup,
  onDone,
}: {
  setup: MessagingSetupView;
  onDone: () => void;
}) {
  return (
    <div className="flex flex-col gap-3">
      <p className="m-0 text-meta text-ink-2">{setup.instructions}</p>
      {setup.callback_url && <SetupValue label="Callback URL" value={setup.callback_url} />}
      {setup.verification_token && (
        <SetupValue label="Verification token" value={setup.verification_token} secret />
      )}
      <div className="flex">
        <Button type="button" variant="primary" onClick={onDone}>
          Done
        </Button>
      </div>
    </div>
  );
}

/** Whether `value` reached the clipboard. */
const toClipboard = async (value: string) => !!(await window.atlas.clipboard?.writeText(value));

function SetupValue({
  label,
  value,
  secret = false,
}: {
  label: string;
  value: string;
  secret?: boolean;
}) {
  const [error, setError] = useState<string | null>(null);
  const [shown, setShown] = useState(false);
  const name = label.charAt(0).toLowerCase() + label.slice(1);
  async function copy() {
    const copied = await attempt(toClipboard(value));
    if (copied.ok && copied.value) {
      setError(null);
      toast(`${label} copied.`);
    } else setError(`Couldn't copy the ${name}. Select it and copy it yourself.`);
  }
  return (
    <div className="flex flex-col gap-1">
      {secret ? (
        // A secret is not on the page until the user shows it: a password field still hands its
        // value to the accessibility tree (live 2026-11-03 it read out the whole token).
        <div className="flex flex-col gap-1 text-meta">
          {label}
          <output
            aria-label={label}
            className="min-w-0 rounded-inset bg-paper-2 px-3 py-2 text-ink [overflow-wrap:anywhere] shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
          >
            {shown ? value : "Hidden"}
          </output>
        </div>
      ) : (
        <label className="flex flex-col gap-1 text-meta">
          {label}
          <input
            aria-label={label}
            type="text"
            value={value}
            readOnly
            autoComplete="off"
            spellCheck={false}
            className="min-w-0 rounded-inset bg-paper-2 px-3 py-2 text-ink outline-none shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
          />
        </label>
      )}
      <div className="flex gap-2">
        {secret && (
          <Button type="button" variant="ghost" size="sm" onClick={() => setShown(!shown)}>
            {shown ? `Hide ${name}` : `Show ${name}`}
          </Button>
        )}
        <Button type="button" variant="ghost" size="sm" onClick={() => void copy()}>
          Copy {name}
        </Button>
      </div>
      {error && (
        <p role="alert" className="m-0 text-meta">
          {error}
        </p>
      )}
    </div>
  );
}
