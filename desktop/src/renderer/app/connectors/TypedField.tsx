// One thing the user types or pastes in a connector's window, its help under it; a secret is
// masked.
import type { KeyField } from "../../api/connectors";
import { Icon } from "../../components/icon";
import { Select } from "../../components/ui/select";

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
          <Select
            className="flex-1"
            look="bare"
            aria-label={f.label}
            value={value}
            onChange={(event) => onChange(event.target.value)}
          >
            <option value="" disabled>
              Choose {f.label.toLowerCase()}
            </option>
            {f.choices.map((choice) => (
              <option key={choice.value} value={choice.value}>
                {choice.label}
              </option>
            ))}
          </Select>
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
