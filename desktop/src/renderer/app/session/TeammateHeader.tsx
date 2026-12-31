// A teammate's name over their chat: pressing it opens who they are, in a window of its own. Their
// files and browser are the top bar's panel key, as in any chat.
import { useState } from "react";
import type { TeammateView } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Modal } from "../../components/modal";
import { WorkingDots } from "../../components/working-dots";
import { TeammateAvatar } from "../teammates/TeammateAvatar";
import { TeammateDetailsView } from "../teammates/TeammateDetailsView";
import { headerOutcomePillLabel } from "../teammates/outcome-format";

export function TeammateHeader({
  teammate,
  working,
}: {
  teammate: TeammateView;
  working: boolean;
}) {
  const [open, setOpen] = useState(false);
  const description = teammate.description.trim();
  const codingCount = teammate.coding_count ?? 0;
  const activeOutcome = teammate.active_outcome ?? null;
  const outcomePillLabel = activeOutcome ? headerOutcomePillLabel(activeOutcome) : null;
  return (
    <>
      <button
        type="button"
        data-raw="row"
        data-teammate-header=""
        aria-label={`About ${teammate.name}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen(true)}
        className="group/tm flex min-w-0 flex-1 items-center gap-3 text-left outline-none focus-visible:ring-2 focus-visible:ring-ink"
      >
        <TeammateAvatar
          color={teammate.avatar_color}
          size={description ? "xl" : "lg"}
          working={Boolean(teammate.working) || codingCount > 0 || working}
        />
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="inline-flex min-w-0 items-center gap-1">
            <h1
              tabIndex={-1}
              className="m-0 min-h-[1.2em] min-w-0 truncate font-display text-[22px] leading-[1.2] text-ink outline-none max-[900px]:text-[20px]"
            >
              {teammate.name}
            </h1>
            <Icon
              name="chev"
              size="s"
              className="flex-none text-ink-3 transition-colors duration-150 group-hover/tm:text-ink"
            />
            {codingCount > 0 && (
              <span
                data-teammate-coding-status=""
                data-working=""
                className="ml-1.5 inline-flex flex-none items-center gap-1.5 rounded-full bg-work-soft px-2 py-0.5 text-faint font-medium text-work"
              >
                <WorkingDots />
                <span>{codingCount > 1 ? `Coding · ${codingCount}` : "Coding"}</span>
              </span>
            )}
            {activeOutcome && outcomePillLabel && (
              <span
                data-teammate-outcome-status=""
                title={`${activeOutcome.title || activeOutcome.metric_name}: ${outcomePillLabel}`}
                className="ml-1.5 inline-flex max-w-[14rem] flex-none items-center gap-1 truncate rounded-full bg-paper-3 px-2 py-0.5 text-faint font-medium text-ink-2 tabular-nums"
              >
                <Icon name="target" size="xs" className="flex-none text-ink-2" />
                <span className="truncate">{outcomePillLabel}</span>
              </span>
            )}
          </span>
          {description && <span className="truncate text-meta text-ink-3">{description}</span>}
        </span>
      </button>
      {open && (
        <Modal title={`About ${teammate.name}`} onClose={() => setOpen(false)}>
          <TeammateDetailsView teammate={teammate} onClose={() => setOpen(false)} />
        </Modal>
      )}
    </>
  );
}
