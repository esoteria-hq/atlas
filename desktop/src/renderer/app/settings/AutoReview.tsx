// Settings → Auto-review → Your rules:
// Auto Review is always on, with no switch; the user's rules, each tagged Allow or
// Ask first, which the user adds, edits and removes (`api/auto-review.ts`). A rule is saved only by
// the user's click here; the engine keeps it as saved from Settings. Under them one note: Ask
// first wins, and how Auto Review did over the last 30 days (`AutoReviewNumbers.tsx`). A card's
// Edit rule, and a Result's on Home, comes here naming its rule (the navigation's `id`), which
// opens to edit, focused and brought into view however long the list.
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

/** Each list's name, as its tag and its choice say it. */
const KIND_NAMES: Readonly<Record<AutoReviewRuleKind, string>> = {
  allow_automatically: "Allow",
  ask_first: "Ask first",
};

/** Each list's tag, in ink: a rule's kind is a label, not a failure, so its word carries it (the
 * warning colour is for something that did not go; Fable 2026-11-13). */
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
    <Group title="Your rules" anchor="rules">
      {read.data ? (
        <AutoReviewControls settings={read.data} offline={offline} />
      ) : (
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      )}
      <p className={NOTE}>
        <span>When an Allow and an Ask first rule both match, Atlas asks.</span>{" "}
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
    <>
      <RulesTable rules={rules} offline={offline} />
      <NewRule offline={offline} />
    </>
  );
}

function RulesTable({ rules, offline }: { rules: readonly AutoReviewRule[]; offline: boolean }) {
  // The rule an Edit rule came for, as saved: a paused card's Ask first rule, or the Allow rule
  // that let a Result on Home go.
  const asked = useStore(useNavigator().$nav).id;
  const [editing, setEditing] = useState<string | null>(
    () =>
      (
        rules.find((rule) => rule.kind === "ask_first" && rule.text === asked) ??
        rules.find((rule) => rule.text === asked)
      )?.id ?? null,
  );
  if (rules.length === 0) return <p className="m-0 text-meta text-ink-3">No rules yet.</p>;
  return (
    <table aria-label="Your rules" className={cn(CARD, "w-full border-collapse text-meta")}>
      <thead className="sr-only">
        <tr>
          <th scope="col">List</th>
          <th scope="col">Rule</th>
          {/* Only Edit and Remove below it, so its name is for a screen reader and not the screen. */}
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
      {/* A rule's words break anywhere when they must (a pasted link has no spaces), so the table
          keeps the page's width. Tag and buttons stay beside its first line: the words' 15px top
          centres a 20px line on the 30px buttons, as a one-line row was before. */}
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
  /** Opened by a card's Edit rule: its words take the focus. */
  focused: boolean;
  onDone: () => void;
}) {
  const change = useAutoReviewChange();
  const [text, setText] = useState(rule.text);
  const [kind, setKind] = useState(rule.kind);
  const [saving, setSaving] = useState(false);
  const field = useRef<HTMLInputElement>(null);
  // Opened by Edit rule, the rule shows where the user can see it, however long the list; the
  // page's own scroll keeps it there (SettingsPage). Its words take the focus by the page's rule
  // (`focusFree`), so a rule drawn when the settings' read lands late leaves focus the user moved
  // meanwhile where it is.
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
        placeholder="e.g. Allow updating deal stages in HubSpot"
        value={text}
        maxLength={1000}
        readOnly={offline}
        onChange={(event) => setText(event.target.value)}
        className={FIELD}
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

/** Which list a rule goes in: Allow or Ask first. */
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
