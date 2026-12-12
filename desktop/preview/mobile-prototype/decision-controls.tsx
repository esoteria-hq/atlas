import { Button } from "../../src/renderer/components/ui/button";
import { atom } from "nanostores";
import { useStore } from "@nanostores/react";
import { useRef } from "react";
import { Bead, Pair, Source } from "./capsule";
import { type Content, reminder, I, actions, btn, go, info, label, list, row } from "./parts";
import type { IconName } from "../../src/renderer/components/icon";

type Decision = { id: string; source: string; heading: string; icon: IconName; action: string };
const example: Decision = {
  id: "crm-update",
  source: "HubSpot",
  heading: "Change the seat count",
  icon: "crm",
  action: "Update",
};
const lastDecision = atom(example);
const saved = atom<Record<string, ReturnType<typeof reminder.get>>>({});
export function RecentReminders() {
  const items = Object.values(useStore(saved));
  if (!items.length) return null;
  return (
    <>
      {label("Just set aside")}
      {list(
        ...items.map((item) => (
          <button
            className="row"
            onClick={() => {
              reminder.set(item);
              go("deferred");
            }}
          >
            <I n="clock" />
            <span className="grow">
              <b>{item.title}</b>
              <small>{item.when}</small>
            </span>
            <I n="chev" />
          </button>
        )),
      )}
    </>
  );
}

export function NotNow({ title, returnTo }: { title: string; returnTo: string }) {
  return (
    <Button
      variant="quiet"
      onClick={() => {
        reminder.set({ title, returnTo, when: "" });
        location.hash = "later";
      }}
    >
      Not now
    </Button>
  );
}
export function Reminder() {
  const item = useStore(reminder);
  function later(icon: IconName, name: string, when: string) {
    return (
      <button
        className="row"
        onClick={() => {
          reminder.set({ ...item, when });
          saved.set({ ...saved.get(), [item.returnTo]: reminder.get() });
          go("deferred");
        }}
      >
        <I n={icon} />
        <span className="grow">
          {name}
          <small>{when}</small>
        </span>
        <I n="chev" />
      </button>
    );
  }
  return (
    <>
      <Pair status="Set aside">
        <Source icon="clock" name="Waiting for your decision" />
        <h3>{item.title}</h3>
        <small>Atlas will wait until you come back to this card.</small>
      </Pair>
      {label("Remind me")}
      {list(
        later("clock", "Later today", "Today at 2:00 pm"),
        later("sun", "Tomorrow", "Wednesday at 9:00 am"),
        later("cal", "Next week", "Monday at 9:00 am"),
      )}
      {label("Or")}
      {list(later("inbox", "Keep in Set aside", "No reminder"))}
    </>
  );
}
export function ReturnToCard({ undo = false }: { undo?: boolean }) {
  const item = useStore(reminder);
  return actions(
    undo && btn("Set aside", "aside"),
    undo ? (
      <Button
        variant="primary"
        onClick={() => {
          saved.set(
            Object.fromEntries(Object.entries(saved.get()).filter(([id]) => id !== item.returnTo)),
          );
          go(item.returnTo);
        }}
      >
        <I n="undo" />
        Undo
      </Button>
    ) : (
      btn("Cancel", item.returnTo)
    ),
  );
}
export function Deferred() {
  const item = useStore(reminder);
  return (
    <>
      <Pair status="Set aside">
        <Source icon="inbox" name="Needs you" />
        <h3>{item.title}</h3>
        <div className="rule">
          {row("clock", item.when || "Today at 2:00 pm", "Change reminder", "later")}
        </div>
      </Pair>
      {label("What happens next")}
      <p>Atlas will leave this request on hold. Undo to bring the card back.</p>
    </>
  );
}

const credits = atom(20);
export function Count() {
  const count = useStore(credits);
  return (
    <>
      <div className="spread">
        <button
          className="icon"
          aria-label="Fewer"
          disabled={count === 1}
          onClick={() => credits.set(count - 1)}
        >
          <I n="minus" />
        </button>
        <h2 aria-live="polite">{count} of 20</h2>
        <button
          className="icon"
          aria-label="More"
          disabled={count === 20}
          onClick={() => credits.set(count + 1)}
        >
          <I n="plus" />
        </button>
      </div>
      <div className="card">
        {info(
          ["Cost", "About " + count + (count === 1 ? " credit" : " credits")],
          ["Balance", "36 credits"],
          ["After", "About " + (36 - count) + " credits"],
        )}
      </div>
    </>
  );
}
export function DecisionControls({
  item,
  secondary,
  next,
}: {
  item: Decision;
  secondary: Content;
  next: string | undefined;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const count = useStore(credits);
  const payment = item.id === "buy" || item.id === "wallet";
  const action =
    item.id === "spend" ? "Use " + count + (count === 1 ? " credit" : " credits") : item.action;
  function accept() {
    dialog.current?.close();
    lastDecision.set({ ...item, action });
    go(next ?? "decision-result");
  }
  return (
    <>
      {actions(
        <NotNow title={item.heading} returnTo={item.id} />,
        secondary,
        <Button
          variant="primary"
          onClick={() => (payment ? dialog.current?.showModal() : accept())}
        >
          {action === "Send" && <i className="dot" />}
          {action}
        </Button>,
      )}
      {payment && (
        <dialog className="payDialog" aria-label="Confirm payment" ref={dialog}>
          <div className="flex">
            <I n="lock" />
            Check payment
          </div>
          <h2>Meeting supplies</h2>
          {info(
            ["Method", item.id === "wallet" ? "Wallet" : "Card ending in 0421"],
            ["Total", "$86.00"],
          )}
          <small>Sample checkout. No money will move.</small>
          {actions(
            <Button variant="quiet" onClick={() => dialog.current?.close()}>
              Cancel
            </Button>,
            <Button variant="primary" onClick={accept}>
              Pay now
            </Button>,
          )}
        </dialog>
      )}
    </>
  );
}
export function DecisionResult() {
  const { id, source, heading, action, icon } = useStore(lastDecision);
  return (
    <>
      <Pair status="Approved">
        <Source icon={icon} name={source} />
        <h3>{heading}</h3>
        <div className="rule">{info(["Action", action], ["Time", "Today at 9:41 am"])}</div>
        <small>Preview only. No changes were made outside Atlas.</small>
      </Pair>
      {label("Review")}
      {list(
        row("eye", "Original request", source, id),
        row("layers", "Activity", "Today", "activity"),
      )}
    </>
  );
}
export function Cue({ text, target }: { text: string; target: string }) {
  return (
    <button className="capsule" onClick={() => go(target)}>
      <Bead />
      {text}
      <I n="chev" />
    </button>
  );
}
