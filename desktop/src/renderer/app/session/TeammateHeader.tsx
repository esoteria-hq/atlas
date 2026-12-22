// A teammate's name over their chat: pressing it opens who they are, in a window of its own. Their
// files and browser are the top bar's panel key, as in any chat.
import { useState } from "react";
import type { TeammateView } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Modal } from "../../components/modal";
import { TeammateAvatar } from "../teammates/TeammateAvatar";
import { TeammateDetailsView } from "../teammates/TeammateDetailsView";

export function TeammateHeader({
  teammate,
  working,
}: {
  teammate: TeammateView;
  working: boolean;
}) {
  const [open, setOpen] = useState(false);
  const description = teammate.description.trim();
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
            <Icon
              name="chev"
              size="s"
              className="flex-none text-ink-3 transition-colors duration-150 group-hover/tm:text-ink"
            />
          </span>
          {description && <span className="truncate text-meta text-ink-3">{description}</span>}
        </span>
      </button>
      {open && (
        <Modal title={`About ${teammate.name}`} onClose={() => setOpen(false)}>
          <TeammateDetailsView teammate={teammate} />
        </Modal>
      )}
    </>
  );
}
