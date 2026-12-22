// Searchable model selector with live display names, recommended tags, and optional Refresh.
import { useState } from "react";
import type { ModelChoiceView } from "../../../contract/generated";
import { choiceLabel, CUSTOM_VALUE, matchesModelQuery, MODEL_INPUT } from "./model-fields";
import { Select } from "../../components/ui/select";

const SEARCH_THRESHOLD = 6;

export function ModelPicker({
  label,
  filterLabel,
  refreshLabel,
  choices,
  value,
  onChange,
  defaultOption,
  disabled = false,
  refreshing = false,
  refreshDisabled = false,
  onRefresh,
  listedNote = null,
}: {
  label: string;
  filterLabel: string;
  refreshLabel?: string;
  choices: readonly ModelChoiceView[];
  value: string;
  onChange: (value: string) => void;
  defaultOption?: string;
  disabled?: boolean;
  refreshing?: boolean;
  refreshDisabled?: boolean;
  onRefresh?: () => void;
  listedNote?: string | null;
}) {
  const [filter, setFilter] = useState("");
  const matched = filter.trim()
    ? choices.filter((choice) => matchesModelQuery(choice, filter))
    : choices;
  const kept =
    value && value !== CUSTOM_VALUE && !matched.some((choice) => choice.name === value)
      ? choices.find((choice) => choice.name === value)
      : undefined;
  const shown = kept ? [kept, ...matched] : matched;

  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex flex-col gap-1">
        <span className="flex items-center justify-between gap-2 text-faint font-medium text-ink-3">
          <span>
            Model
            {listedNote ? <span className="font-normal text-ink-3"> · {listedNote}</span> : null}
          </span>
          {onRefresh && (
            <button
              data-raw="word"
              type="button"
              aria-label={refreshLabel ?? `Refresh ${label}`}
              disabled={disabled || refreshing || refreshDisabled}
              onClick={onRefresh}
              className="cursor-pointer border-0 bg-transparent p-0 text-faint font-normal text-ink-3 underline hover:text-ink disabled:cursor-default disabled:opacity-50"
            >
              {refreshing ? "Refreshing…" : "Refresh"}
            </button>
          )}
        </span>
        <Select
          className="w-full"
          size="sm"
          aria-label={label}
          value={value}
          disabled={disabled}
          onChange={(event) => onChange(event.target.value)}
        >
          {defaultOption && <option value="">{defaultOption}</option>}
          {shown.map((choice) => (
            <option key={choice.name} value={choice.name}>
              {choiceLabel(choice)}
            </option>
          ))}
          <option value={CUSTOM_VALUE}>Custom model ID…</option>
        </Select>
      </div>
      {choices.length > SEARCH_THRESHOLD && (
        <input
          aria-label={filterLabel}
          className={MODEL_INPUT}
          type="search"
          spellCheck={false}
          value={filter}
          disabled={disabled}
          placeholder={`Filter ${choices.length} models…`}
          onChange={(event) => {
            const next = event.target.value;
            setFilter(next);
            const q = next.trim();
            if (q && value !== CUSTOM_VALUE) {
              const current = choices.find((choice) => choice.name === value);
              if (!current || !matchesModelQuery(current, q)) {
                const first = choices.find((choice) => matchesModelQuery(choice, q));
                if (first) onChange(first.name);
              }
            }
          }}
        />
      )}
    </div>
  );
}
