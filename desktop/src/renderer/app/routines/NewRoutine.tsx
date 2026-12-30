// Routine setup and edits: the user's sentence, Atlas's reading of it, and Save, which saves it at
// once.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { clearSetupDraft, type SetupSeed, useSetupDraft } from "../../store/routine-setup-drafts";
import {
  type Routine,
  type RoutineSuggestion,
  type RoutineTemplate,
  type RoutineToSave,
  endsSaid,
  filtersSaid,
  useRoutineTemplates,
  watchingSaid,
} from "../../api/routines";
import { useRepZone } from "../../api/settings";
import { AskFrame } from "../../components/ask-frame";
import { Modal } from "../../components/modal";
import { Icon } from "../../components/icon";
import { useOutOfReach } from "../../store/reach";
import { Tabs } from "../../components/page";
import { Button } from "../../components/ui/button";
import { PromptField } from "../../components/ui/prompt-field";
import { attempt } from "../../lib/attempt";
import { rhythmOf } from "./rhythm";
import { RhythmMark } from "./RhythmMark";
import { markOf } from "./RoutineStarts";
import { LIST, Named, ROW } from "./RoutineRows";
import { type PreflightReportView, RoutinePreflightBanner } from "./RoutineResilienceBanner";
import { cadenceOf, suggestionReading, suggestionSentence } from "./routine-words";
import { useRoutineReading } from "./use-routine-reading";
import { Facts } from "../person";
import { FIELD_LOOK } from "../../components/ui/field";

type Start = "say" | "templates";

type RoutineFormProps = {
  edit?: Routine | undefined;
  start?: Start | undefined;
  seed?: SetupSeed | undefined;
  suggestion?: RoutineSuggestion | undefined;
  preflight?: PreflightReportView | null | undefined;
  onCheckPreflight?: ((instruction: string) => Promise<PreflightReportView>) | undefined;
  onOpenConnectors?: (() => void) | undefined;
  onSave: (routine: RoutineToSave) => Promise<string | null>;
  onClose: () => void;
};

export function NewRoutine(props: RoutineFormProps) {
  const profile = useQuery({ queryKey: ["routine-setup-profile"], queryFn: setupProfile });
  if (!profile.data)
    return (
      <Modal title="Routine setup" onClose={props.onClose}>
        <p role={profile.isError ? "alert" : "status"}>
          {profile.isError ? "Routine setup could not be restored." : "Restoring routine setup…"}
        </p>
        {profile.isError && <Button onClick={() => void profile.refetch()}>Try again</Button>}
      </Modal>
    );
  const form = `${profile.data}:${props.edit?.id ?? props.suggestion?.id ?? "new"}`;
  return <RoutineForm key={form} {...props} profile={profile.data} />;
}

async function setupProfile() {
  const address = await window.atlas.connection();
  if (!address) throw new Error("Connect Atlas before creating a routine.");
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(address.serverUrl + "\n" + address.token),
  );
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function RoutineForm({
  edit,
  start = "say",
  seed,
  suggestion,
  preflight,
  onCheckPreflight,
  onOpenConnectors,
  onSave,
  onClose,
  profile,
}: RoutineFormProps & { profile: string }) {
  const out = useOutOfReach();
  const [tab, setTab] = useState<Start>(edit ? "say" : start);
  const sheet = useRoutineSheet(
    edit,
    onSave,
    onClose,
    profile,
    seed,
    suggestion,
    preflight,
    onCheckPreflight,
  );
  return (
    <Modal
      title={edit ? "Edit routine" : "New routine"}
      onClose={onClose}
      foot={
        tab === "say" && (
          <>
            <Button variant="quiet" onClick={onClose}>
              Cancel
            </Button>
            <Button
              keepWidth
              variant="primary"
              disabled={!sheet.ready}
              aria-busy={sheet.busy || undefined}
              title={
                out
                  ? "Atlas hasn't answered yet. Save it when it's back."
                  : !sheet.typed
                    ? "Say what it does and when it runs."
                    : (sheet.read.reading?.problem ?? undefined)
              }
              onClick={() => void sheet.save()}
            >
              <Icon name="check" size="s" />
              {sheet.busy ? "Saving…" : edit ? "Save changes" : "Create routine"}
            </Button>
          </>
        )
      }
    >
      {!edit && (
        <Tabs
          label="How to start"
          current={tab}
          onPick={setTab}
          tabs={[
            { key: "say", label: "Describe it" },
            { key: "templates", label: "Templates" },
          ]}
        />
      )}
      {tab === "templates" ? (
        <Templates
          onPick={(template) => {
            sheet.pick(template);
            setTab("say");
          }}
        />
      ) : (
        <Describe sheet={sheet} editing={!!edit} onOpenConnectors={onOpenConnectors} />
      )}
    </Modal>
  );
}

function useRoutineSheet(
  edit: Routine | undefined,
  onSave: (routine: RoutineToSave) => Promise<string | null>,
  onClose: () => void,
  profile: string,
  seed?: SetupSeed,
  suggestion?: RoutineSuggestion,
  initialPreflight?: PreflightReportView | null,
  onCheckPreflight?: (instruction: string) => Promise<PreflightReportView>,
) {
  const out = useOutOfReach();
  const [known] = useState(() => {
    const reading = suggestion && suggestionReading(suggestion);
    return suggestion && reading ? { sentence: suggestionSentence(suggestion), reading } : null;
  });
  const [opened] = useState<SetupSeed | undefined>(() =>
    known && suggestion
      ? { sentence: known.sentence, name: suggestion.name, slot: `suggestion:${suggestion.id}` }
      : seed,
  );
  const { text, setText, name, setName } = useSetupDraft(edit, profile, opened);
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [checkedPreflight, setCheckedPreflight] = useState<PreflightReportView | null>(null);
  const [checkingPreflight, setCheckingPreflight] = useState(false);
  const typed = text.trim();
  const read = useRoutineReading(typed, edit?.id, known);
  const reading = read.reading;
  const shownName = name ?? reading?.name ?? "";
  const preflight = checkedPreflight ?? initialPreflight ?? null;
  const ready =
    !!reading &&
    !!reading.trigger &&
    !!reading.scheduleSaid &&
    !reading.problem &&
    !!shownName.trim() &&
    !busy;
  return {
    text,
    typed,
    read,
    name: shownName,
    setName,
    busy,
    refusal,
    preflight,
    checkingPreflight,
    ready: ready && !out,
    checkSources: onCheckPreflight
      ? async () => {
          if (!typed || checkingPreflight) return;
          setCheckingPreflight(true);
          const checked = await attempt(onCheckPreflight(typed));
          if (checked.ok) setCheckedPreflight(checked.value);
          setCheckingPreflight(false);
        }
      : undefined,
    say: (words: string) => {
      setText(words);
      if (!known) setName(null);
      setRefusal(null);
      setCheckedPreflight(null);
    },
    pick: (template: RoutineTemplate) => {
      setText(template.sentence);
      setName(template.name);
      setRefusal(null);
      setCheckedPreflight(null);
    },
    save: async () => {
      if (!ready || out || !reading || !reading.scheduleSaid) return;
      setBusy(true);
      setRefusal(null);
      const saved = await attempt(
        onSave({
          ...toSave(edit, shownName, reading),
          ...(suggestion?.id !== undefined ? { suggestion: suggestion.id } : {}),
        }),
      );
      if (saved.ok && saved.value) setRefusal(saved.value);
      else if (saved.ok) {
        clearSetupDraft(profile, edit?.id ?? null, opened?.slot);
        onClose();
      }
      setBusy(false);
      if (!saved.ok) throw saved.error;
    },
  };
}

function Describe({
  sheet,
  editing,
  onOpenConnectors,
}: {
  sheet: ReturnType<typeof useRoutineSheet>;
  editing: boolean;
  onOpenConnectors?: (() => void) | undefined;
}) {
  return (
    <>
      {editing && <p className="m-0 text-meta text-ink-2">Change what it does or when it runs.</p>}
      <label className="label" htmlFor="routine-sentence">
        What should Atlas do, and when?
      </label>
      <AskFrame
        seat={false}
        onSubmit={(event) => {
          event.preventDefault();
          void sheet.save();
        }}
      >
        <PromptField
          id="routine-sentence"
          maxLength={6000}
          disabled={sheet.busy}
          value={sheet.text}
          placeholder="Like “every weekday at 9, summarize my open pull requests” or “each Friday at 5, recap what I still owe people”"
          onChange={(event) => sheet.say(event.target.value)}
          className="flex-1 self-center py-2 text-body"
        />
      </AskFrame>
      {sheet.typed && sheet.checkSources && (
        <div className="flex justify-end">
          <Button
            variant="ghost"
            size="sm"
            disabled={sheet.checkingPreflight}
            onClick={() => void sheet.checkSources?.()}
          >
            <Icon name="plug" size="s" />
            {sheet.checkingPreflight ? "Checking sources…" : "Check sources"}
          </Button>
        </div>
      )}
      {sheet.typed && <Reading read={sheet.read} name={sheet.name} onName={sheet.setName} />}
      <RoutinePreflightBanner report={sheet.preflight} onOpenConnectors={onOpenConnectors} />
      {sheet.refusal && (
        <output role="alert" className="text-meta text-deny">
          {sheet.refusal}
        </output>
      )}
    </>
  );
}

function Reading({
  read,
  name,
  onName,
}: {
  read: ReturnType<typeof useRoutineReading>;
  name: string;
  onName: (name: string) => void;
}) {
  const reading = read.reading;
  const zone = useRepZone();
  return (
    <>
      <span className="label">Atlas read it as</span>
      {read.loading && (
        <p role="status" className="m-0 text-faint text-ink-3">
          Reading it…
        </p>
      )}
      {read.error && (
        <p role="alert" className="m-0 flex items-center gap-2 text-meta">
          {read.error}
          <Button variant="ghost" size="sm" onClick={read.retry}>
            Try again
          </Button>
        </p>
      )}
      {reading && (
        <>
          <input
            aria-label="Routine name"
            maxLength={80}
            value={name}
            onChange={(event) => onName(event.target.value)}
            className={`${FIELD_LOOK} w-full px-3 py-[7px] text-body`}
          />
          <Facts
            facts={[
              {
                term: "Runs",
                value: (
                  <span className="flex items-center gap-3">
                    {reading.scheduleSaid ?? <span className="text-ink-3">Not said yet</span>}
                    <span className="-my-2">
                      <RhythmMark of={rhythmOf(reading.trigger)} />
                    </span>
                  </span>
                ),
              },
              ...filtersSaid(reading.trigger),
              ...(watchingSaid(reading.trigger)
                ? [
                    {
                      term: "Watches",
                      value: watchingSaid(reading.trigger).replace(/^watching /, ""),
                    },
                  ]
                : []),
              { term: "What it does", value: reading.description },
              ...(reading.trigger?.kind === "once"
                ? []
                : [{ term: "Ends", value: endsSaid(reading.endsAt, zone) ?? "When you stop it" }]),
            ]}
          />
          {reading.problem && (
            <p
              role="status"
              className="m-0 flex items-center gap-2 rounded-paper bg-paper-3 px-3.5 py-2.5 text-meta"
            >
              <Icon name="clock" size="s" />
              <b>{reading.problem}</b>
            </p>
          )}
        </>
      )}
    </>
  );
}

function Templates({ onPick }: { onPick: (template: RoutineTemplate) => void }) {
  const templates = useRoutineTemplates().data ?? [];
  return (
    <ul aria-label="Templates" className={LIST}>
      {templates.map((template) => (
        <li key={template.id}>
          <button
            data-raw="row"
            type="button"
            onClick={() => onPick(template)}
            className={`${ROW} group w-full text-left [@media(hover:hover)]:hover:bg-paper-3`}
          >
            <Icon name={markOf(template)} size="m" className="text-ink-2" />
            <Named name={template.name}>
              {template.suggestion?.evidence ?? template.description}
            </Named>
            <Icon name="right" size="s" />
          </button>
        </li>
      ))}
    </ul>
  );
}

function toSave(
  edit: Routine | undefined,
  name: string,
  reading: NonNullable<ReturnType<typeof useRoutineReading>["reading"]>,
): RoutineToSave {
  const trigger = reading.trigger;
  if (!trigger) throw new Error("Say when this routine should run.");
  return {
    ...(edit
      ? {
          editing: {
            id: edit.id,
            ...(edit.editing?.revision !== undefined ? { revision: edit.editing.revision } : {}),
            on: edit.on,
          },
        }
      : {}),
    name: name.trim(),
    task: reading.task,
    description: reading.description,
    trigger,
    endsAt: reading.endsAt ?? null,
    cadence: cadenceOf(reading.scheduleSaid ?? "Once"),
  };
}
