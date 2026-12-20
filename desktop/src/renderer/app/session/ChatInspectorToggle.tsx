// Top-right window bar box toggle for a Normal Chat that opens or closes Files and Browser.
import { useStore } from "@nanostores/react";
import { useSessionFiles } from "../../api/session-files";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";
import { CHAT_FILES_ITEM, SCREEN_ITEM, useSidePane } from "../../store/side-pane";
import { BrowserStatusDot } from "../screen";

export function ChatInspectorToggle({
  sessionId,
  browsingNow,
}: {
  sessionId: string | null;
  browsingNow: boolean;
}) {
  const sidePane = useSidePane();
  const pane = useStore(sidePane.$pane);
  const here = sidePane.of(pane, sessionId);
  const paneShowing = here.showing !== null;
  const sessionFiles = useSessionFiles(sessionId).data;
  const fileCount = (sessionFiles ?? []).filter((file) => !file.plan).length;

  const toggle = () => {
    if (paneShowing) {
      sidePane.close(sessionId);
      return;
    }
    if (browsingNow) {
      sidePane.open(sessionId, SCREEN_ITEM);
      return;
    }
    const last = here.lastShowing ?? here.opened.at(-1);
    if (last) {
      sidePane.open(sessionId, last);
      return;
    }
    sidePane.open(sessionId, CHAT_FILES_ITEM);
  };

  return (
    <button
      type="button"
      data-raw="tile"
      data-chat-inspector-toggle=""
      aria-label="Toggle chat panel"
      aria-expanded={paneShowing}
      title={paneShowing ? "Hide panel" : "Show files and browser"}
      onClick={toggle}
      className={cn(
        "no-drag inline-flex h-7 min-w-7 flex-none items-center justify-center gap-1 rounded-[6px] px-1.5 text-meta transition-colors outline-none hover:bg-paper-3 hover:text-ink focus-visible:ring-2 focus-visible:ring-grow-line",
        paneShowing || browsingNow ? "text-ink" : "text-ink-3",
        paneShowing && "bg-paper-3 shadow-[inset_0_0_0_1px_var(--color-hair-2)]",
      )}
    >
      <Icon name="panelRight" size="s" />
      {fileCount > 0 && (
        <span data-file-count="" className="text-[11px] leading-none font-medium tabular-nums">
          {fileCount}
        </span>
      )}
      {browsingNow && <BrowserStatusDot kind="browsing" />}
    </button>
  );
}
