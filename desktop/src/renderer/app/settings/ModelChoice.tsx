// The Model row of Settings › Model's key form: the models the provider serves to the user's key
// that Atlas can run, newest first, Atlas's recommended one marked, read by the engine
// (`model_key.models`); Atlas's suggestions until there is a key or when the list can't be read;
// and Another model…, which opens a box to type any name. A model chosen before that the list
// doesn't name stays in the choice.
import type {
  ModelChoiceView,
  ModelListView,
  ModelProviderView,
} from "../../../contract/generated";
import { FIELD } from "./settings-parts";

/** The choice's value for Another model…: no model is named with a line break. */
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
  model,
  typing,
  disabled,
  onPick,
  onType,
}: {
  choices: ModelChoiceView[];
  model: string;
  /** Another model… is chosen: the box takes the name. */
  typing: boolean;
  disabled: boolean;
  onPick: (picked: { model: string; typing: boolean }) => void;
  onType: (model: string) => void;
}) {
  const kept =
    !typing && model && !choices.some((each) => each.name === model)
      ? [{ name: model, shown: null, recommended: false }]
      : [];
  return (
    <span className="flex flex-col items-end gap-2">
      <select
        aria-label="Model"
        className={FIELD}
        value={typing ? ANOTHER : model}
        disabled={disabled}
        onChange={(event) =>
          onPick(
            event.target.value === ANOTHER
              ? { model: "", typing: true }
              : { model: event.target.value, typing: false },
          )
        }
      >
        {[...kept, ...choices].map((each) => (
          <option key={each.name} value={each.name}>
            {`${each.shown ?? each.name}${each.recommended ? " (recommended)" : ""}`}
          </option>
        ))}
        <option value={ANOTHER}>Another model…</option>
      </select>
      {typing && (
        <input
          aria-label="Model name"
          className={FIELD}
          type="text"
          value={model}
          disabled={disabled}
          spellCheck={false}
          placeholder="As your provider names it"
          onChange={(event) => onType(event.target.value)}
        />
      )}
    </span>
  );
}
