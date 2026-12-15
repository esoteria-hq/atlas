// Repository access is selected by the user through typed Server methods.
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { EngineClient } from "../../api";
import { CONNECTORS_KEY } from "../../api/connectors";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";

export function GitHubRepositories({
  engine,
  connectionId,
  defaultOpen = false,
}: {
  engine: EngineClient;
  connectionId: string;
  defaultOpen?: boolean;
}) {
  const queries = useQueryClient();
  const [open, setOpen] = useState(defaultOpen);
  const [chosen, setChosen] = useState<number[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const key = ["github.repositories", connectionId];
  const listing = useQuery({
    queryKey: key,
    enabled: open,
    queryFn: () => engine.request("github.repositories", { connection_id: connectionId }),
  });
  const selected = chosen ?? listing.data?.selected_ids ?? [];
  async function save() {
    setSaving(true);
    setProblem(null);
    const saved = await attempt(
      engine
        .once("github.select", {
          connection_id: connectionId,
          repository_ids: selected,
        })
        .then(() =>
          Promise.all([
            queries.invalidateQueries({ queryKey: key }),
            queries.invalidateQueries({ queryKey: CONNECTORS_KEY }),
          ]),
        ),
    );
    if (saved.ok) setChosen(null);
    else
      setProblem(
        saved.error instanceof Error
          ? saved.error.message
          : "Repository access could not be saved.",
      );
    setSaving(false);
  }
  return (
    <section aria-label="GitHub repositories">
      <details open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
        <summary>Repositories</summary>
        <p>
          Choose the existing repositories Atlas may use. Install Atlas's GitHub App for selected
          repositories on GitHub, then reload if a repository is missing.
        </p>
        {listing.data?.repositories.map((repo) => (
          <label key={repo.id} className="block">
            <input
              type="checkbox"
              checked={selected.includes(repo.id)}
              onChange={(event) =>
                setChosen(
                  event.target.checked
                    ? [...selected, repo.id]
                    : selected.filter((id) => id !== repo.id),
                )
              }
            />{" "}
            {repo.full_name}
          </label>
        ))}
        <Button size="sm" disabled={saving || !listing.data} onClick={() => void save()}>
          Save repository access
        </Button>
        <Button size="sm" variant="ghost" onClick={() => void listing.refetch()}>
          Reload repositories
        </Button>
        {(problem || listing.error) && (
          <p role="alert">{problem ?? "GitHub repositories could not be loaded."}</p>
        )}
      </details>
    </section>
  );
}
