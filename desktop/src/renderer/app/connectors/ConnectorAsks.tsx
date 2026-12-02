// What a connector asks once its key is good (Instantly's "Does something already record your
// Instantly emails in your CRM?"): each question with its answers, picked beforehand where Atlas
// guessed (and why) or the rep answered before, kept as the connection's answers on Save. The key
// drawer asks it once the key is good; Manage asks it again to change an answer.
import { type FormEvent, useState } from "react";
import type { AskGuess, ConnectorAsk } from "../../api/connectors";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";

export function ConnectorAsks({
  asks,
  answers,
  guesses = {},
  onSave,
}: {
  asks: readonly ConnectorAsk[];
  /** The answers given before, by question id. */
  answers: Record<string, string>;
  /** Atlas's guesses, picked where nothing was answered yet, each saying why. */
  guesses?: Record<string, AskGuess>;
  /** Keeps the answers; rejects with words to show when Atlas couldn't. */
  onSave: (answers: Record<string, string>) => Promise<void>;
}) {
  const [picked, setPicked] = useState<Record<string, string>>(() => ({
    ...Object.fromEntries(Object.entries(guesses).map(([id, guess]) => [id, guess.value])),
    ...answers,
  }));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const changed = asks.some((ask) => picked[ask.id] && picked[ask.id] !== answers[ask.id]);
  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!changed || busy) return;
    setBusy(true);
    setProblem(null);
    const saved = await attempt(
      onSave(
        Object.fromEntries(
          asks.flatMap((ask) => {
            const value = picked[ask.id];
            return value ? [[ask.id, value]] : [];
          }),
        ),
      ),
    );
    if (!saved.ok)
      setProblem(
        saved.error instanceof Error ? saved.error.message : "Atlas couldn't save that just now.",
      );
    setBusy(false);
  };
  return (
    <form onSubmit={(event) => void save(event)} className="flex flex-col gap-3">
      {asks.map((ask) => (
        <div key={ask.id} className="flex flex-col gap-1.5">
          <p id={`ask-${ask.id}`} className="m-0 text-body font-medium">
            {ask.label}
          </p>
          <div role="radiogroup" aria-labelledby={`ask-${ask.id}`} className="flex gap-3">
            {ask.choices.map((choice) => (
              <label key={choice.value} className="flex items-center gap-1.5 text-body">
                <input
                  type="radio"
                  name={ask.id}
                  value={choice.value}
                  checked={picked[ask.id] === choice.value}
                  onChange={() => setPicked({ ...picked, [ask.id]: choice.value })}
                />
                {choice.label}
              </label>
            ))}
          </div>
          {guesses[ask.id] && !answers[ask.id] && (
            <p className="m-0 flex items-center gap-1.5 text-meta text-ink-2">
              <Icon name="spark" size="xs" /> {guesses[ask.id]?.because}
            </p>
          )}
          {ask.help && <p className="m-0 text-faint text-ink-3">{ask.help}</p>}
        </div>
      ))}
      {problem && (
        <p role="alert" className="m-0 text-meta">
          {problem}
        </p>
      )}
      <div className="flex">
        <Button
          keepWidth
          type="submit"
          variant="primary"
          disabled={!changed || busy}
          aria-busy={busy || undefined}
        >
          {busy ? "Saving" : "Save"}
          <Icon name="check" size="s" />
        </Button>
      </div>
    </form>
  );
}
