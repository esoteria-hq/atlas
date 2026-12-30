// Calm monochrome Watch CI toggle for the Atlas Code PR panel header.
import { useQueryClient } from "@tanstack/react-query";
import type { CodePrStatusResult } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { startWatchingPr, stopWatchingPr, useWatchedPrState } from "../../store/code-pr-watcher";

/** Toggle background CI, review, and merge watching for an active pull request. */
export function CodePrWatcherToggle({
  sessionId,
  prStatus,
}: {
  sessionId: string;
  prStatus: CodePrStatusResult;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const watchState = useWatchedPrState(sessionId);

  const pr = prStatus.status === "ok" ? (prStatus.pr ?? null) : null;
  if (!pr || (pr.state !== "open" && pr.state !== "draft")) return null;

  const watching = watchState.watching;
  const toggle = () => {
    if (watching) {
      stopWatchingPr(engine, sessionId);
      return;
    }
    startWatchingPr(engine, sessionId, {
      initialStatus: prStatus,
      onStatusUpdate: (next, transitioned) => {
        queries.setQueryData(["code_pr.status", sessionId, "summary"], next);
        if (transitioned) {
          void queries.invalidateQueries({ queryKey: ["code_pr.status", sessionId] });
        }
      },
    });
  };

  return (
    <Button
      type="button"
      size="sm"
      variant={watching ? "quiet" : "ghost"}
      aria-pressed={watching}
      data-code-pr-watch-toggle=""
      title={
        watching
          ? watchState.statusLine || "Stop watching CI and PR updates"
          : "Watch CI checks, reviews, and merge status in the background"
      }
      onClick={toggle}
    >
      {watching ? (
        <span
          aria-hidden="true"
          data-pr-watching-dot=""
          className="h-1.5 w-1.5 rounded-full bg-ink"
        />
      ) : (
        <Icon name="watch" size="xs" />
      )}
      <span>{watching ? "Watching CI" : "Watch CI"}</span>
    </Button>
  );
}
