import { createContext, useId, useState } from "react";
import { Orb, VoidGround } from "./orb";
import { type Content, I, go } from "./parts";
import type { IconName } from "../../src/renderer/components/icon";
import "./capsule.css";

export function Bead() {
  return (
    <VoidGround.Provider value>
      <Orb size={26} />
    </VoidGround.Provider>
  );
}

export type Placement = "Above" | "Inside" | "Below";
export const Layout = createContext<Placement>("Above");
type PairProps = {
  status: string;
  children: Content;
  placement?: Placement;
  folded?: boolean;
  wave?: boolean;
  withOrb?: boolean;
  controls?: Content;
};

// The capsule controls the card immediately beside it. Folding hides the actions too.
export function Pair({
  status,
  children,
  placement = "Above",
  folded = false,
  wave,
  withOrb = false,
  controls,
}: PairProps) {
  const [open, setOpen] = useState(!folded);
  const id = useId();
  const bar = (
    <div className="capsule pairBar">
      <button aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
        {withOrb && <Bead />}
        <span>{status}</span>
        {wave && (
          <span className="sound" aria-hidden="true">
            {[5, 10, 16, 8, 12, 20, 13, 6, 12, 7, 4].map((h, i) => (
              <i key={i} style={{ height: h }} />
            ))}
          </span>
        )}
        <I n={open ? "chevu" : "down"} />
      </button>
      {controls}
    </div>
  );
  return (
    <section className={"pair " + placement} aria-label={status}>
      {placement !== "Below" && bar}
      <div id={id} hidden={!open} className="card pairedCard">
        {children}
      </div>
      {placement === "Below" && bar}
    </section>
  );
}

export function Source({ icon, name, end }: { icon: IconName; name: string; end?: Content }) {
  return (
    <div className="spread cardSource">
      <small className="flex">
        <I n={icon} />
        {name}
      </small>
      {end}
    </div>
  );
}

type ApprovalProps = {
  source: string;
  icon: IconName;
  heading: string;
  children: Content;
  id: string;
};
const cautions: Record<string, string> = {
  buy: "Confirm by touch",
  wallet: "Confirm by touch",
  lease: "Screen access",
  "mac-app": "App access",
  policy: "Paused by a rule",
  spend: "Check credit use",
  "app-cost": "Check credit use",
  "rule-change": "Future actions",
  launch: "Check recipients",
  "app-launch": "Check recipients",
  "finance-write": "Check invoice",
  "crm-update": "Compare changes",
  "save-skill": "Review skill",
  lesson: "Review reminder",
  "google-call": "Check sharing",
  "tool-request": "Check access",
  "microsoft-call": "Check access",
  "browser-send": "Check details",
  "tool-action": "Check visibility",
};
const checks: Record<string, string> = {
  post: "Everyone in the channel can read the message. Check the channel and edit the post before sending.",
  "note-add":
    "The text goes at the end of the selected note. Existing paragraphs will stay in place.",
  text: "Check the contact and device. This message will leave from Messages on your Mac.",
  lease:
    "Atlas will be able to see and use your Mac screen. You can stop control from the phone or by moving the mouse on the Mac.",
  "mac-app":
    "This lets Atlas use the named Mac app for this request. Future requests can ask again.",
  policy: "Your rule stopped this action. Allow once applies to this request only.",
  spend: "Adjust the number of people below. The estimate and remaining balance change together.",
  "app-cost":
    "The connected service bills credits. Check the upper limit before you run this action.",
  "rule-change":
    "This changes future approvals too. Check which app and recipients the rule covers.",
  launch: "The sequence can send follow-ups automatically. Check the schedule and daily limit.",
  "app-launch":
    "Starting outreach schedules messages for this audience. Confirm when messages stop.",
  "finance-write": "This edits an existing invoice. Verify the due date against the payment terms.",
  "crm-update": "Check both the seat count and annual amount. The deal stage stays the same.",
  "save-skill": "The saved steps become available for later briefs. No message goes out.",
  lesson: "Removing this reminder changes what Atlas brings you. Other reminders continue.",
  "google-call": "Check the email address. A viewer can read the shared file.",
  "tool-request": "The connected server will receive the query shown below.",
  "microsoft-call": "Check the parent folder. Existing members will inherit access.",
  "browser-send": "Review the site and attachment before submitting the form.",
  "tool-action": "People with access to the project can see the issue and may get a notification.",
};
export function Approval({ source, icon, heading, children, id }: ApprovalProps) {
  const [show, setShow] = useState(false);
  const details = useId();
  return (
    <div className="approval">
      <button
        className="capsule guidance"
        aria-expanded={show}
        aria-controls={details}
        onClick={() => setShow(!show)}
      >
        <Bead />
        {cautions[id] ?? "Ready for your yes"}
        <I n={show ? "chevu" : "info"} />
      </button>
      <div id={details} hidden={!show} className="note">
        {id === "buy" || id === "wallet"
          ? "This payment needs a tap. Check the total and payment method before confirming."
          : (checks[id] ?? "Check the details before continuing.")}
        <button
          className="row"
          onClick={() => go(id === "buy" || id === "wallet" ? "pay-choice" : "rules")}
        >
          <I n={id === "buy" || id === "wallet" ? "card" : "shield"} />
          <span className="grow">
            {id === "buy" || id === "wallet" ? "Payment method" : "Auto-review rules"}
          </span>
          <I n="chev" />
        </button>
      </div>
      <Source icon={icon} name={source} />
      <h1>{heading}</h1>
      {children}
    </div>
  );
}
