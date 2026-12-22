// Credentials live only while the key window is open.
import { type FormEvent, useState } from "react";
import type { MessagingSetupView } from "../../../contract/generated";
import type { AskGuess, Connector, PastedKeys } from "../../api/connectors";
import { useConnectorsApi } from "../../api/engine-connectors";
import { attempt } from "../../lib/attempt";

export type LandedKey = {
  id: string;
  said: string;
} & (
  | { kind: "asks"; guesses: Record<string, AskGuess> }
  | { kind: "messaging"; setup: MessagingSetupView }
);

export function usePastedKeys(
  c: Connector,
  how: PastedKeys,
  onDone: (said: string) => void,
  onStepLeft?: () => void,
) {
  const connectorsApi = useConnectorsApi();
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(how.fields.flatMap((f) => (!f.secret && f.value ? [[f.id, f.value]] : []))),
  );
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [landed, setLanded] = useState<LandedKey | null>(null);
  const ready = how.fields.every((f) => f.value === "" || Boolean((values[f.id] ?? "").trim()));
  async function connect(event: FormEvent) {
    event.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    setRefusal(null);
    const checked = await attempt(
      connectorsApi.connectWithKey(
        c.id,
        Object.fromEntries(
          how.fields.flatMap((f) => {
            const trimmed = (values[f.id] ?? "").trim();
            return f.value === "" && !trimmed ? [] : [[f.id, trimmed]];
          }),
        ),
      ),
    );
    if (!checked.ok) {
      setRefusal("Atlas couldn't check that key just now. Nothing was stored.");
      setBusy(false);
      return;
    }
    const answer = checked.value;
    if ("refused" in answer) {
      setRefusal(answer.refused);
      setBusy(false);
      return;
    }
    const connected = answer.account
      ? `${c.name} connected as ${answer.account}.`
      : `${c.name} connected.`;
    const said = answer.notice ? `${connected} ${answer.notice}` : connected;
    setValues({});
    if (answer.setup || how.asks?.length) onStepLeft?.();
    if (answer.setup)
      setLanded({ kind: "messaging", id: answer.connected, said, setup: answer.setup });
    else if (how.asks?.length)
      setLanded({ kind: "asks", id: answer.connected, said, guesses: answer.guesses ?? {} });
    else onDone(said);
    setBusy(false);
  }
  return { values, setValues, busy, refusal, landed, ready, connect };
}
