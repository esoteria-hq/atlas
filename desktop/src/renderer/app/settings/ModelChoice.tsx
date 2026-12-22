// The Model row of Settings › Language's key form: the models the provider serves to the user's key
// that Atlas can run, newest first, Atlas's recommended one marked, read by the engine
// (`model_key.models`); Atlas's suggestions until there is a key or when the list can't be read;
// and Another model…, which opens a box to type any name. A model chosen before that the list
// doesn't name stays in the choice.
import { useState } from "react";
import type {
  ModelChoiceView,
  ModelListView,
  ModelProviderView,
} from "../../../contract/generated";
import { choiceLabel, matchesModelQuery } from "./model-fields";
import { FIELD } from "./settings-parts";
import { Select } from "../../components/ui/select";

/** The model the user chose: one the choice offers, or a name typed under Another model…. */
export type ChosenModel = { from: "choice" | "typed"; name: string };

/** Another model…'s option in the choice, apart from every model's: no model is named with a line
 * break. */
const ANOTHER = "\n";

/** The models offered: the provider's list once read, else Atlas's suggestions, the first the one
 * it recommends. */
export const choicesOf = (
  chosen: ModelProviderView,
  list: ModelListView | undefined,
): ModelChoiceView[] =>
  list?.models ??
  chosen.models.map((name, index) => ({ name, shown: null, recommended: index === 0 }));

/** What the user reads under Model: whether these are the provider's own list or Atlas's
 * suggestions, and why. */
export function modelWords({
  chosen,
  server,
  list,
  keyed,
}: {
  chosen: ModelProviderView;
  server: boolean;
  list: ModelListView | undefined;
  /** A key is typed, or one is saved for this provider. */
  keyed: boolean;
}): string {
  if (server)
    return list?.listed
      ? "The models your server has that can call tools. Atlas tries the one you pick before saving."
      : "One your server has that can call tools. Atlas tries it before saving.";
  if (list?.listed)
    return `The ones ${chosen.shown} serves your key that can call tools, newest first. Atlas tries the one you pick before saving.`;
  if (!keyed)
    return `Atlas's suggestions. Paste your key to see every model ${chosen.shown} offers you.`;
  if (!list) return `Getting ${chosen.shown}'s models for your key…`;
  return `Atlas couldn't get ${chosen.shown}'s list, so these are its suggestions. Atlas tries the one you pick before saving.`;
}

export function ModelChoice({
  choices,
  chosen,
  disabled,
  onChoose,
}: {
  choices: ModelChoiceView[];
  chosen: ChosenModel;
  disabled: boolean;
  onChoose: (chosen: ChosenModel) => void;
}) {
  const [filter, setFilter] = useState("");
  const typed = chosen.from === "typed";
  const matched = filter.trim()
    ? choices.filter((each) => matchesModelQuery(each, filter))
    : choices;
  const kept =
    !typed && chosen.name && !matched.some((each) => each.name === chosen.name)
      ? [
          choices.find((each) => each.name === chosen.name) ?? {
            name: chosen.name,
            shown: null,
            recommended: false,
          },
        ]
      : [];
  return (
    <span className="flex flex-col items-end gap-2">
      <Select
        className="w-[260px]"
        aria-label="Model"
        value={typed ? ANOTHER : chosen.name}
        disabled={disabled}
        onChange={(event) =>
          onChoose(
            event.target.value === ANOTHER
              ? { from: "typed", name: "" }
              : { from: "choice", name: event.target.value },
          )
        }
      >
        {[...kept, ...matched].map((each) => (
          <option key={each.name} value={each.name}>
            {choiceLabel(each)}
          </option>
        ))}
        <option value={ANOTHER}>Another model…</option>
      </Select>
      {choices.length > 6 && !typed && (
        <input
          aria-label="Filter models"
          className={FIELD}
          type="search"
          value={filter}
          disabled={disabled}
          spellCheck={false}
          placeholder={`Filter ${choices.length} models…`}
          onChange={(event) => {
            const next = event.target.value;
            setFilter(next);
            const q = next.trim();
            if (q) {
              const current = choices.find((each) => each.name === chosen.name);
              if (!current || !matchesModelQuery(current, q)) {
                const first = choices.find((each) => matchesModelQuery(each, q));
                if (first) onChoose({ from: "choice", name: first.name });
              }
            }
          }}
        />
      )}
      {typed && (
        <input
          aria-label="Model name"
          className={FIELD}
          type="text"
          value={chosen.name}
          disabled={disabled}
          spellCheck={false}
          placeholder="As your provider names it"
          onChange={(event) => onChoose({ from: "typed", name: event.target.value })}
        />
      )}
    </span>
  );
}
