// Shared model selector helpers and field classes for Settings › Models panes.
import type { ModelChoiceView } from "../../../contract/generated";

export const CUSTOM_VALUE = "__custom__";

export const MODEL_INPUT =
  "w-full min-w-0 rounded-paper bg-paper-2 px-2.5 py-1.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none placeholder:text-ink-3 focus-visible:shadow-[inset_0_0_0_1.5px_var(--color-ink)] disabled:opacity-60";

export const MODEL_SELECT =
  "w-full min-w-0 cursor-pointer rounded-paper bg-paper-2 px-2.5 py-1.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none focus-visible:shadow-[inset_0_0_0_1.5px_var(--color-ink)] disabled:opacity-60";

export function choiceLabel(
  choice: Pick<ModelChoiceView, "name" | "shown" | "recommended">,
): string {
  const shown = choice.shown?.trim();
  const base = !shown
    ? choice.name
    : shown.toLowerCase() === choice.name.toLowerCase()
      ? shown
      : `${shown} (${choice.name})`;
  return choice.recommended ? `${base} · recommended` : base;
}

export function matchesModelQuery(
  choice: Pick<ModelChoiceView, "name" | "shown">,
  query: string,
): boolean {
  const needle = query.trim().toLowerCase();
  if (!needle) return true;
  return (
    choice.name.toLowerCase().includes(needle) ||
    (choice.shown?.toLowerCase().includes(needle) ?? false)
  );
}

export function mergeModelChoices(
  live: readonly ModelChoiceView[] | undefined,
  fallbackNames: readonly string[],
  keepName?: string,
): ModelChoiceView[] {
  const byName = new Map<string, ModelChoiceView>();
  for (const choice of live ?? []) {
    if (!byName.has(choice.name)) byName.set(choice.name, choice);
  }
  for (const [index, name] of fallbackNames.entries()) {
    if (!name || byName.has(name)) continue;
    byName.set(name, {
      name,
      shown: null,
      recommended: (live?.length ?? 0) === 0 && index === 0,
      efforts: null,
    });
  }
  if (keepName && keepName !== CUSTOM_VALUE && !byName.has(keepName)) {
    return [
      { name: keepName, shown: null, recommended: false, efforts: null },
      ...Array.from(byName.values()),
    ];
  }
  return Array.from(byName.values());
}
