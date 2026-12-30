// Floating macOS coaching pill anchored over System Settings Privacy & Security lists so the user
// can drag Atlas straight into the list instead of clicking + and browsing /Applications.
import "../main-window.css";
import appIcon from "../../assets/brand/app-icon.png";
import { Icon } from "../../components/icon";
import { useDragPreviewPng, usePermissionCoachView } from "../../api/permission-coach";
import { cn } from "../../lib/utils";

function GripDots() {
  return (
    <svg
      aria-hidden="true"
      width="10"
      height="14"
      viewBox="0 0 10 14"
      fill="currentColor"
      className="flex-none opacity-55"
    >
      <circle cx="2.5" cy="2.5" r="1.2" />
      <circle cx="7.5" cy="2.5" r="1.2" />
      <circle cx="2.5" cy="7" r="1.2" />
      <circle cx="7.5" cy="7" r="1.2" />
      <circle cx="2.5" cy="11.5" r="1.2" />
      <circle cx="7.5" cy="11.5" r="1.2" />
    </svg>
  );
}

export function PermissionCoach() {
  const view = usePermissionCoachView();
  const dragPng = useDragPreviewPng(appIcon);
  if (!view || !view.visible) return null;
  const step = view.steps[view.index];
  if (!step) return null;

  const flashing = view.justGranted === step.key;
  const api = window.atlas?.permissionCoach;

  return (
    <div className="flex h-dvh w-dvw items-center justify-center p-2 select-none">
      <div
        role="dialog"
        aria-label={`Allow ${step.title}`}
        className="relative flex w-full flex-col items-center gap-2.5 rounded-sheet bg-ink px-4 py-3 text-paper-2 shadow-(--shadow-pop)"
      >
        <button
          data-raw="chip"
          type="button"
          aria-label="Close permission guide"
          onClick={() => api?.act({ kind: "dismiss" })}
          className="absolute top-2.5 right-2.5 inline-flex size-6 cursor-pointer items-center justify-center rounded-full bg-paper-2/10 text-paper-2/70 transition-colors hover:bg-paper-2/20 hover:text-paper-2"
        >
          <Icon name="x" size="xs" />
        </button>

        <button
          data-raw="chip"
          type="button"
          draggable={view.canDrag && !flashing && !view.completed}
          aria-label={
            view.canDrag ? `Drag ${view.appName} into System Settings` : `${view.appName}`
          }
          onDragStart={(event) => {
            event.preventDefault();
            api?.startDrag(dragPng);
          }}
          onClick={() => api?.act({ kind: "open-pane" })}
          className={cn(
            "inline-flex items-center gap-2 rounded-paper bg-paper-2/12 px-3 py-1.5 text-meta font-medium text-paper-2 shadow-[inset_0_0_0_1px_rgba(255,255,255,0.14)] transition-colors",
            view.canDrag && !flashing && !view.completed
              ? "cursor-grab hover:bg-paper-2/18 active:cursor-grabbing"
              : "cursor-default",
          )}
        >
          <img src={appIcon} alt="" draggable={false} className="size-5 flex-none rounded-[6px]" />
          <span>{view.appName}</span>
          {view.canDrag && !flashing && !view.completed && <GripDots />}
        </button>

        <div className="flex w-full flex-col gap-0.5 text-center">
          {view.completed ? (
            <p className="m-0 inline-flex items-center justify-center gap-1.5 text-meta font-medium text-paper-2">
              <Icon name="check" size="xs" />
              All set! Returning to {view.appName}…
            </p>
          ) : flashing ? (
            <p className="m-0 inline-flex items-center justify-center gap-1.5 text-meta font-medium text-paper-2">
              <Icon name="check" size="xs" />
              {step.title} allowed
            </p>
          ) : (
            <>
              <p className="m-0 text-meta font-medium text-paper-2">
                {view.canDrag
                  ? `Drag ${view.appName} into the list above`
                  : `Switch ${view.appName} on in the list above`}
              </p>
              <p className="m-0 truncate text-faint text-paper-2/70">{step.why}</p>
            </>
          )}
        </div>

        {(step.reopens || view.steps.length > 1) && !view.completed && (
          <div className="flex w-full items-center justify-between gap-2 pt-0.5">
            {view.steps.length > 1 ? (
              <span
                aria-label={`Step ${view.index + 1} of ${view.steps.length}`}
                className="flex items-center gap-1.5"
              >
                {view.steps.map((item, at) => {
                  const done = view.granted.includes(item.key);
                  return (
                    <span
                      key={item.key}
                      aria-hidden="true"
                      className={cn(
                        "h-1.5 rounded-full transition-colors",
                        at === view.index ? "w-3.5" : "w-1.5",
                        done || at === view.index ? "bg-paper-2" : "bg-paper-2/30",
                      )}
                    />
                  );
                })}
              </span>
            ) : (
              <span />
            )}
            <div className="flex items-center gap-2">
              {step.reopens && (
                <button
                  data-raw="chip"
                  type="button"
                  onClick={() => api?.act({ kind: "reopen" })}
                  className="cursor-pointer rounded-paper bg-paper-2/15 px-2.5 py-0.5 text-faint font-medium text-paper-2 hover:bg-paper-2/25"
                >
                  Reopen {view.appName}
                </button>
              )}
              {view.steps.length > 1 && (
                <button
                  data-raw="word"
                  type="button"
                  onClick={() => api?.act({ kind: "next" })}
                  className="cursor-pointer border-0 bg-transparent p-0 text-faint text-paper-2/70 hover:text-paper-2"
                >
                  Skip
                </button>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
