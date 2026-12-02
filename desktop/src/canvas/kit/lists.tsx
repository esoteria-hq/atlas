// Lists and facts: bullets, numbers, steps, a checklist of recorded status, rows, properties and
// pros and cons.
import type { ReactNode } from "react";
import { placed } from "./place";
import type { Tone } from "./text";

export type ListItem = string | { text: ReactNode; items?: ListItem[]; bullets?: boolean };
export type ListMarker = "pro" | "con";

function Items(props: { items: ListItem[]; ordered?: boolean; marker?: ListMarker }): ReactNode {
  const List = props.ordered ? "ol" : "ul";
  return (
    <List className="ac-list" data-marker={props.marker}>
      {props.items.map((item, index) =>
        typeof item === "string" ? (
          <li key={index}>{item}</li>
        ) : (
          <li key={index}>
            {item.text}
            {item.items && <Items items={item.items} ordered={!(item.bullets ?? !props.ordered)} />}
          </li>
        ),
      )}
    </List>
  );
}

export function BulletList(props: { items: ListItem[]; marker?: ListMarker }): ReactNode {
  return (
    <div {...placed(props)}>
      <Items items={props.items} marker={props.marker} />
    </div>
  );
}

export function NumberedList(props: { items: ListItem[] }): ReactNode {
  return (
    <div {...placed(props)}>
      <Items items={props.items} ordered />
    </div>
  );
}

export interface Step {
  title: ReactNode;
  detail?: ReactNode;
}

export function Steps(props: { steps: Step[] }): ReactNode {
  return (
    <ol className="ac-steps" {...placed(props)}>
      {props.steps.map((step, index) => (
        <li key={index}>
          <div className="ac-step-title">{step.title}</div>
          {step.detail && <div className="ac-detail">{step.detail}</div>}
        </li>
      ))}
    </ol>
  );
}

export interface ChecklistItem {
  text: string;
  done?: boolean;
  meta?: string;
}

/** Status as Atlas recorded it when it wrote the Canvas; the reader can't tick an item. */
export function Checklist(props: { items: ChecklistItem[] }): ReactNode {
  return (
    <ul className="ac-rows" {...placed(props)}>
      {props.items.map((item, index) => (
        <li key={index} className="ac-check">
          <span className="ac-box" data-done={item.done === true} aria-hidden>
            {item.done ? "✓" : ""}
          </span>
          <span className="ac-row-main">
            {item.text}
            <span className="sr-only">{item.done ? " (done)" : " (not done)"}</span>
          </span>
          {item.meta && <span className="ac-meta">{item.meta}</span>}
        </li>
      ))}
    </ul>
  );
}

export interface Row {
  lead?: string;
  title: string;
  detail?: string;
  meta?: string;
  status?: { label: string; tone?: Tone };
}

export function Rows(props: { rows: Row[] }): ReactNode {
  return (
    <ul className="ac-rows" {...placed(props)}>
      {props.rows.map((row, index) => (
        <li key={index} className="ac-row">
          {row.lead && <span className="ac-row-lead">{row.lead}</span>}
          <span className="ac-row-main">
            <div>{row.title}</div>
            {row.detail && <div className="ac-detail">{row.detail}</div>}
          </span>
          {row.status && (
            <span className="ac-status" data-tone={row.status.tone ?? "neutral"}>
              {row.status.label}
            </span>
          )}
          {row.meta && <span className="ac-meta">{row.meta}</span>}
        </li>
      ))}
    </ul>
  );
}

export interface PropertyItem {
  label: string;
  value: ReactNode;
}

export function Properties(props: { items: PropertyItem[] }): ReactNode {
  return (
    <dl className="ac-props" {...placed(props)}>
      {props.items.map((item, index) => [
        <dt key={`l${index}`}>{item.label}</dt>,
        <dd key={`v${index}`}>{item.value}</dd>,
      ])}
    </dl>
  );
}

export function ProsCons(props: {
  pros: ListItem[];
  cons: ListItem[];
  prosHeading?: string;
  consHeading?: string;
}): ReactNode {
  return (
    <div className="ac-proscons" {...placed(props)}>
      <div>
        <div className="ac-caption">{props.prosHeading ?? "Pros"}</div>
        <Items items={props.pros} marker="pro" />
      </div>
      <div>
        <div className="ac-caption">{props.consHeading ?? "Cons"}</div>
        <Items items={props.cons} marker="con" />
      </div>
    </div>
  );
}
