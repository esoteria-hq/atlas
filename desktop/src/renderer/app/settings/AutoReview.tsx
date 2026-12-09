// Settings → Auto-review → Your rules: the user's rules, each Allow or Ask first, added, edited and
// removed.
import { useStore } from "@nanostores/react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import type {
  AutoReviewRule,
  AutoReviewRuleKind,
  AutoReviewSettings,
} from "../../../contract/generated";
import { useAutoReview, useAutoReviewChange } from "../../api/auto-review";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { AutoReviewNumbers } from "./AutoReviewNumbers";
import { CARD, Group, NOTE, NotReady, notSaved, OffNote } from "./settings-parts";
import { focusFree } from "../shell/keep-place";

const KIND_NAMES: Readonly<Record<AutoReviewRuleKind, string>> = {
  allow_automatically: "Allow",
  ask_first: "Ask first",
};

const TAGS: Readonly<Record<AutoReviewRuleKind, string>> = {
  allow_automatically: "bg-done-soft text-done",
  ask_first: "bg-paper-3 text-ink",
};

const FIELD =
  "min-w-0 flex-1 rounded-[10px] bg-paper-3 px-3 py-2 text-meta text-ink outline-none placeholder:text-ink-3 focus-visible:outline-2 focus-visible:outline-ink";

export function AutoReviewSection() {
  const read = useAutoReview();
  const offline = useOffline();
  return (
    <Group title="Rules" anchor="rules">
      {read.data ? (
        <AutoReviewControls settings={read.data} offline={offline} />
      ) : (
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      )}
      <p className={NOTE}>
        <AutoReviewNumbers />
      </p>
      {offline && read.data && <OffNote waits="Changing your rules waits" />}
    </Group>
  );
}

function AutoReviewControls({
  settings,
  offline,
}: {
  settings: AutoReviewSettings;
  offline: boolean;
}) {
  const rules = [...settings.ask_first, ...settings.allow_automatically].sort(
    (a, b) => a.created_at - b.created_at,
  );
  return (
    <div className={cn(CARD, "overflow-hidden")}>
      <div className="border-b border-hair-2 bg-paper px-3 py-2.5">
        <NewRule offline={offline} />
      </div>
      <RulesTable rules={rules} offline={offline} />
    </div>
  );
}

function RulesTable({ rules, offline }: { rules: readonly AutoReviewRule[]; offline: boolean }) {
  const asked = useStore(useNavigator().$nav).id;
  const [editing, setEditing] = useState<string | null>(
    () =>
      (
        rules.find((rule) => rule.kind === "ask_first" && rule.text === asked) ??
        rules.find((rule) => rule.text === asked)
      )?.id ?? null,
  );
  if (rules.length === 0)
    return <p className="m-0 px-4 py-3 text-meta text-ink-3">No rules yet.</p>;
  return (
    <table aria-label="Your rules" className="w-full border-collapse text-meta">
      <thead className="sr-only">
        <tr>
          <th scope="col">List</th>
          <th scope="col">Rule</th>
          <th scope="col">
            <span className="sr-only">Actions</span>
          </th>
        </tr>
      </thead>
      <tbody className="[&>tr+tr]:border-t [&>tr+tr]:border-hair-2">
        {rules.map((rule) =>
          editing === rule.id ? (
            <EditedRule
              key={rule.id}
              rule={rule}
              offline={offline}
              focused={rule.text === asked}
              onDone={() => setEditing(null)}
            />
          ) : (
            <SavedRule
              key={rule.id}
              rule={rule}
              offline={offline}
              onEdit={() => setEditing(rule.id)}
            />
          ),
        )}
      </tbody>
    </table>
  );
}

function SavedRule({
  rule,
  offline,
  onEdit,
}: {
  rule: AutoReviewRule;
  offline: boolean;
  onEdit: () => void;
}) {
  const change = useAutoReviewChange();
  const [removing, setRemoving] = useState(false);
  const remove = async () => {
    setRemoving(true);
    try {
      await change("auto_review.remove_rule", { rule_id: rule.id });
      toast("Rule removed.");
    } catch (error) {
      toast(notSaved(error, { refusals: true }));
      setRemoving(false);
    }
  };
  return (
    <tr>
      <td className="w-0 pt-3.75 pr-1 pb-2.5 pl-4 align-top whitespace-nowrap">
        <span className={cn("rounded-full px-2 py-0.5 text-[0.72rem] font-bold", TAGS[rule.kind])}>
          {KIND_NAMES[rule.kind]}
        </span>
      </td>
      <td className="px-2 pt-3.75 pb-2.5 align-top text-ink [overflow-wrap:anywhere]">
        {rule.text}
      </td>
      <td className="w-0 py-2.5 pr-3 pl-2 align-top">
        <span className="flex justify-end gap-0.5">
          <Button size="sm" variant="ghost" disabled={offline || removing} onClick={onEdit}>
            Edit
          </Button>
          <Button
            size="sm"
            variant="ghost"
            disabled={offline || removing}
            onClick={() => void remove()}
          >
            Remove
          </Button>
        </span>
      </td>
    </tr>
  );
}

function EditedRule({
  rule,
  offline,
  focused,
  onDone,
}: {
  rule: AutoReviewRule;
  offline: boolean;
  focused: boolean;
  onDone: () => void;
}) {
  const change = useAutoReviewChange();
  const [text, setText] = useState(rule.text);
  const [kind, setKind] = useState(rule.kind);
  const [saving, setSaving] = useState(false);
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const words = field.current;
    if (!focused || !words) return;
    words.scrollIntoView?.({ block: "center" });
    if (focusFree(words.closest("main"))) words.focus();
  }, [focused]);
  const save = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    try {
      await change("auto_review.edit_rule", { rule_id: rule.id, text, kind });
      onDone();
    } catch (error) {
      toast(notSaved(error, { refusals: true }));
      setSaving(false);
    }
  };
  return (
    <tr>
      <td colSpan={3} className="px-4 py-2.5">
        <form onSubmit={(event) => void save(event)} className="flex flex-wrap items-center gap-2">
          <input
            ref={field}
            aria-label="Rule"
            value={text}
            maxLength={1000}
            onChange={(event) => setText(event.target.value)}
            className={FIELD}
          />
          <KindChoice kind={kind} onChoose={setKind} />
          <Button type="submit" size="sm" disabled={offline || saving || !text.trim()}>
            Save
          </Button>
          <Button size="sm" variant="ghost" onClick={onDone}>
            Cancel
          </Button>
        </form>
      </td>
    </tr>
  );
}

function NewRule({ offline }: { offline: boolean }) {
  const change = useAutoReviewChange();
  const [text, setText] = useState("");
  const [kind, setKind] = useState<AutoReviewRuleKind>("allow_automatically");
  const [adding, setAdding] = useState(false);
  const add = async (event: FormEvent) => {
    event.preventDefault();
    setAdding(true);
    const added = await attempt(change("auto_review.add_rule", { text, kind }));
    if (added.ok) {
      setText("");
      toast(`Added to your ${KIND_NAMES[kind]} rules.`);
    } else toast(notSaved(added.error, { refusals: true }));
    setAdding(false);
  };
  return (
    <form onSubmit={(event) => void add(event)} className="flex flex-wrap items-center gap-2.5">
      <input
        aria-label="New rule"
        placeholder="Add a rule (e.g. Allow updating deal stages in Linear)"
        value={text}
        maxLength={1000}
        readOnly={offline}
        onChange={(event) => setText(event.target.value)}
        className="min-w-0 flex-1 rounded-[10px] bg-paper-2 px-3 py-1.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none placeholder:text-ink-3 focus-visible:outline-2 focus-visible:outline-ink"
      />
      <KindChoice kind={kind} onChoose={setKind} />
      <Button
        type="submit"
        size="sm"
        variant="primary"
        disabled={offline || adding || !text.trim()}
      >
        Add
      </Button>
    </form>
  );
}

function KindChoice({
  kind,
  onChoose,
}: {
  kind: AutoReviewRuleKind;
  onChoose: (kind: AutoReviewRuleKind) => void;
}) {
  const kinds: readonly AutoReviewRuleKind[] = ["allow_automatically", "ask_first"];
  return (
    <span
      role="radiogroup"
      aria-label="List"
      className="flex gap-0.5 rounded-full bg-paper-3 p-0.5 text-faint"
    >
      {kinds.map((each) => (
        <button
          key={each}
          type="button"
          role="radio"
          aria-checked={kind === each}
          onClick={() => onChoose(each)}
          className={cn(
            "rounded-full px-2.5 py-1",
            kind === each ? "bg-paper-2 text-ink shadow-(--shadow-sheet)" : "text-ink-2",
          )}
        >
          {KIND_NAMES[each]}
        </button>
      ))}
    </span>
  );
}
