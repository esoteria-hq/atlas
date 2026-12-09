// A CRM card's body: each field from what the CRM holds now to its new value, and an optional note.
import type { ReactNode } from "react";
import type { CrmChange } from "../../../contract/generated";
import { Lines } from "./card-parts";

export function CrmShown({ change }: { change: CrmChange }) {
  return (
    <Lines
      atFold={change.changes.map((each) => each.label)}
      lines={[
        ...change.changes.map((each): [string, ReactNode] => [
          each.label,
          <span key={each.field}>
            <s className="text-ink-3">{each.old || "empty"}</s> →{" "}
            <span className="font-medium text-ink">{each.new}</span>
          </span>,
        ]),
        ["Note", change.note],
      ]}
    />
  );
}
