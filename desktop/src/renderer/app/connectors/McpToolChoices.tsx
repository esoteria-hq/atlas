// The user's selected custom MCP tool contracts, with descriptions supplied by the server.
import { useState } from "react";
import type { McpToolView } from "../../../contract/generated";

const FILTER_FROM = 12;

export function ToolChoices({
  tools,
  selected,
  onChange,
}: {
  tools: McpToolView[];
  selected: string[];
  onChange: (selected: string[]) => void;
}) {
  const [filter, setFilter] = useState("");
  const wanted = filter.trim().toLowerCase();
  const shown = wanted
    ? tools.filter((t) => `${t.name} ${t.description}`.toLowerCase().includes(wanted))
    : tools;
  return (
    <fieldset className="space-y-3">
      <legend className="mb-3 font-medium">Tools</legend>
      {tools.length > FILTER_FROM && (
        <input
          type="search"
          aria-label="Find a tool"
          placeholder="Find a tool"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          className="w-full rounded-[6px] bg-paper-3 px-3 py-2 text-meta text-ink outline-none placeholder:text-ink-3 focus-visible:outline-2 focus-visible:outline-ink"
        />
      )}
      {!tools.length && <p>No tools available from this server.</p>}
      {shown.map((t) => (
        <label key={t.name} className="block rounded-lg border border-hair-2 p-3">
          <input
            type="checkbox"
            checked={selected.includes(t.name)}
            onChange={(e) =>
              onChange(
                e.target.checked ? [...selected, t.name] : selected.filter((n) => n !== t.name),
              )
            }
          />{" "}
          {t.name}
          <span title={t.description} className="mt-1 line-clamp-2 block text-sm text-ink-2">
            {t.description}
          </span>
        </label>
      ))}
      <p className="text-sm text-ink-2">
        Enabling a tool makes it available. Atlas still checks your request before using it.
      </p>
    </fieldset>
  );
}
