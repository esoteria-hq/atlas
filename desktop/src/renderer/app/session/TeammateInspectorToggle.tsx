// Unboxed Teammate header button (avatar + name + subtle chevron) that toggles the right pane.
import { useStore } from "@nanostores/react";
import type { TeammateView } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";
import { SCREEN_ITEM, TEAMMATE_DETAILS_ITEM, useSidePane } from "../../store/side-pane";
import { BrowserStatusDot } from "../screen";
import { TeammateAvatar } from "../teammates/TeammateAvatar";

export function TeammateHeaderToggle({
  teammate,
  sessionId,
  working,
  browsingNow,
}: {
  teammate: TeammateView;
  sessionId: string | null;
  working: boolean;
  browsingNow: boolean;
}) {
  const sidePane = useSidePane();
  const pane = useStore(sidePane.$pane);
  const here = sidePane.of(pane, sessionId);
  const paneShowing = here.showing !== null;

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
    sidePane.open(sessionId, TEAMMATE_DETAILS_ITEM);
  };

  const description = teammate.description.trim();

  return (
    <button
      type="button"
      data-raw="row"
      data-teammate-header=""
      data-teammate-inspector-toggle=""
      aria-label="Toggle teammate details"
      aria-expanded={paneShowing}
      title={paneShowing ? "Hide panel" : `Show ${teammate.name}'s details, files, and browser`}
      onClick={toggle}
      className="group/tm flex min-w-0 flex-1 items-center gap-3 text-left outline-none focus-visible:ring-2 focus-visible:ring-grow-line"
    >
      <TeammateAvatar
        name={teammate.name}
        color={teammate.avatar_color}
        size={description ? "xl" : "lg"}
        working={Boolean(teammate.working) || working}
      />
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="inline-flex min-w-0 items-center gap-1">
          <h1
            tabIndex={-1}
            className="m-0 min-h-[1.2em] min-w-0 truncate font-display text-[22px] leading-[1.2] text-ink outline-none max-[900px]:text-[20px]"
          >
            {teammate.name}
          </h1>
          <span
            data-teammate-chevron=""
            aria-hidden="true"
            className={cn(
              "inline-flex flex-none items-center transition-all duration-150",
              paneShowing
                ? "rotate-180 text-ink-2 opacity-90 group-hover/tm:text-ink"
                : "text-ink-3 opacity-60 group-hover/tm:translate-x-0.5 group-hover/tm:text-ink group-hover/tm:opacity-100",
            )}
          >
            <Icon name="chev" size="s" />
          </span>
          {browsingNow && <BrowserStatusDot kind="browsing" />}
        </span>
        {description && <span className="truncate text-meta text-ink-3">{description}</span>}
      </span>
    </button>
  );
}
