// The user's selected hosted MCP tool contracts, with descriptions supplied by the server.
import type { McpToolView } from "../../../contract/generated";

export function ToolChoices({
  tools,
  selected,
  onChange,
}: {
  tools: McpToolView[];
  selected: string[];
  onChange: (selected: string[]) => void;
}) {
  return (
    <fieldset className="space-y-3">
      <legend className="mb-3 font-medium">Tools</legend>
      {!tools.length && <p>No tools available from this server.</p>}
      {tools.map((t) => (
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
          <span className="mt-1 block text-sm text-ink-2">{t.description}</span>
        </label>
      ))}
      <p className="text-sm text-ink-2">
        Enabling a tool makes it available. Atlas still checks your request before using it.
      </p>
    </fieldset>
  );
}
