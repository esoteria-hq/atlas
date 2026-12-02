// A CRM card's body: the record and the CRM it is in, each field from what the CRM holds now to
// the new value, and the note it adds; the new values and the note for the rep to edit, a deal's
// stage chosen among its own pipeline's. Which record and which fields change are changed by
// asking Atlas again.
import { useDraftFields } from "../../store/card-drafts";
import type { ReactNode } from "react";
import type { CrmChange, CrmEdits } from "../../../contract/generated";
import { Button } from "../../components/ui/button";
import { Textarea } from "../../components/ui/textarea";
import { FIELD, Field, Lines, QUIET } from "./card-parts";
import { CardMainKey } from "../../components/card-frame";

function RecordAndCrm({ change }: { change: CrmChange }) {
  return (
    <p className={QUIET}>
      In {change.crm}, {change.record}
    </p>
  );
}

/** Each field from what the CRM holds now to its new value, and the note it adds: the heading
 * already names the record and the CRM (the user, 2026-11-06: said once). */
export function CrmShown({ change }: { change: CrmChange }) {
  return (
    <div className="flex flex-col gap-1">
      <Lines
        // The fields changing stay in sight; the note folds.
        atFold={change.changes.map((each) => each.label)}
        lines={[
          ...change.changes.map((each): [string, ReactNode] => [
            each.label,
            <span key={each.field}>
              <span className="text-ink-3">{each.old || "empty"}</span> → {each.new}
            </span>,
          ]),
          ["Note", change.note],
        ]}
      />
    </div>
  );
}

/** The new values and the note as the rep edits them; Approve sends only the ones they changed. */
export function CrmEditor({
  change,
  disabled,
  yes,
  onYes,
  onCancel,
}: {
  change: CrmChange;
  disabled: boolean;
  yes: string;
  onYes: (edits: CrmEdits) => void;
  onCancel: () => void;
}) {
  const proposed = Object.fromEntries(change.changes.map((each) => [each.field, each.new]));
  const initial: Record<string, string> = { ...proposed, note: change.note ?? "" };
  const [draft, setDraft] = useDraftFields(initial);
  const changed = (): CrmEdits => {
    const edits: CrmEdits = {};
    for (const each of change.changes)
      if (draft[each.field] !== each.new) edits[each.field] = draft[each.field];
    if (change.note !== null && draft.note !== change.note) edits.note = draft.note;
    return edits;
  };
  return (
    <div className="flex flex-col gap-2">
      <RecordAndCrm change={change} />
      {change.changes.map((each) =>
        each.field === "stage" ? (
          <label key={each.field} className="grid grid-cols-[4rem_1fr] items-center gap-2">
            <span className="text-meta text-ink-3">{each.label}</span>
            <select
              aria-label={each.label}
              className={FIELD}
              value={draft.stage ?? ""}
              onChange={(event) => setDraft({ ...draft, stage: event.target.value })}
            >
              {change.stages.map((stage) => (
                <option key={stage}>{stage}</option>
              ))}
            </select>
          </label>
        ) : (
          <Field
            key={each.field}
            label={each.label}
            type={each.field === "close_date" ? "date" : "text"}
            value={draft[each.field] ?? ""}
            onChange={(value) => setDraft({ ...draft, [each.field]: value })}
          />
        ),
      )}
      {change.note !== null && (
        <Textarea
          aria-label="Note"
          rows={3}
          value={draft.note ?? ""}
          onChange={(event) => setDraft({ ...draft, note: event.target.value })}
        />
      )}
      <div className="flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <CardMainKey disabled={disabled} onClick={() => onYes(changed())}>
          {yes}
        </CardMainKey>
      </div>
    </div>
  );
}
