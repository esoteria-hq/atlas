// One thing the user types or pastes in a connector's drawer, its help under it: a key, what a
// connector asks beside it or before its sign-in, or their own app's client ID and secret. A
// secret is masked as it is typed.
import type { KeyField } from "../../api/connectors";
import { Icon } from "../../components/icon";

export function TypedField({
  field: f,
  value,
  onChange,
}: {
  field: KeyField;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <div className="flex flex-col gap-1">
      <span className="flex items-center gap-2 rounded-inset bg-paper-2 px-3 shadow-[inset_0_0_0_1px_var(--color-hair-2)] field-raise">
        <Icon name={f.secret ? "shield" : "info"} size="s" className="text-ink-3" />
        {f.kind === "choice" ? (
          <select
            aria-label={f.label}
            value={value}
            onChange={(event) => onChange(event.target.value)}
            className="min-w-0 flex-1 bg-transparent py-2 text-body text-ink outline-none"
          >
            <option value="" disabled>
              Choose {f.label.toLowerCase()}
            </option>
            {f.choices.map((choice) => (
              <option key={choice.value} value={choice.value}>
                {choice.label}
              </option>
            ))}
          </select>
        ) : (
          <input
            type={f.secret ? "password" : "text"}
            spellCheck={false}
            aria-label={f.label}
            placeholder={f.placeholder ? `${f.label} (${f.placeholder})` : f.label}
            value={value}
            onChange={(event) => onChange(event.target.value)}
            className="min-w-0 flex-1 bg-transparent py-2 text-body text-ink outline-none placeholder:text-ink-3"
          />
        )}
      </span>
      {f.help && <p className="m-0 text-faint text-ink-3">{f.help}</p>}
    </div>
  );
}
