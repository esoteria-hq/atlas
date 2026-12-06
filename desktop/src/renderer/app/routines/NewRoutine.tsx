// Routine setup and edits: the user's sentence, Atlas's reading of it by the writing-routines skill,
// and Save, which saves it at once (`routine.save`; no proposal, no yes after the click). The words
// are kept until it saves.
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
  useRoutinesZone,
  watchingSaid,
} from "../../api/routines";
import { AskFrame } from "../../components/ask-frame";
import { Drawer } from "../../components/drawer";
import { Icon } from "../../components/icon";
import { Mark } from "../../components/mark";
import { useOutOfReach } from "../../store/reach";
import { Tabs } from "../../components/page";
import { Button } from "../../components/ui/button";
import { PromptField } from "../../components/ui/prompt-field";
import { attempt } from "../../lib/attempt";
import { LIST, Named, ROW } from "./RoutineRows";
import { cadenceOf, suggestionReading, suggestionSentence } from "./routine-words";
import { useRoutineReading } from "./use-routine-reading";
import { Facts } from "../person";

type Start = "say" | "templates";

type RoutineFormProps = {
  /** The routine Edit changes; none for a new one. */
  edit?: Routine;
  start?: Start;
  /** The words a new routine opens with: a template picked on the page. */
  seed?: SetupSeed;
  /** The suggestion to change before it is added: its words, schedule and name, read as Atlas
   * suggested them; saving adds it as changed. */
  suggestion?: RoutineSuggestion;
  /** The save; null once Atlas has it, else the words it answered with. */
  onSave: (routine: RoutineToSave) => Promise<string | null>;
  onClose: () => void;
};

export function NewRoutine(props: RoutineFormProps) {
  const profile = useQuery({ queryKey: ["routine-setup-profile"], queryFn: setupProfile });
  if (!profile.data)
    return (
      <Drawer title="Routine setup" onClose={props.onClose}>
        <p role={profile.isError ? "alert" : "status"}>
          {profile.isError ? "Routine setup could not be restored." : "Restoring routine setup…"}
        </p>
        {profile.isError && <Button onClick={() => void profile.refetch()}>Try again</Button>}
      </Drawer>
    );
  // A new form for each Profile and routine, so each starts from its own kept setup.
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
  onSave,
  onClose,
  profile,
}: RoutineFormProps & { profile: string }) {
  const out = useOutOfReach();
  const [tab, setTab] = useState<Start>(edit ? "say" : start);
  const sheet = useRoutineSheet(edit, onSave, onClose, profile, seed, suggestion);
  return (
    <Drawer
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
            // One way to templates (R49): a link to the app map's "templates" anchor opens this
            // tab from the page's say box.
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
        <Describe sheet={sheet} editing={!!edit} />
      )}
    </Drawer>
  );
}

/** The sentence, Atlas's reading of it, the name, and the save. */
function useRoutineSheet(
  edit: Routine | undefined,
  onSave: (routine: RoutineToSave) => Promise<string | null>,
  onClose: () => void,
  profile: string,
  seed?: SetupSeed,
  suggestion?: RoutineSuggestion,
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
  const typed = text.trim();
  // An edit is read as the change to the saved routine, against the instruction Atlas keeps.
  const read = useRoutineReading(typed, edit?.id, known);
  const reading = read.reading;
  const shownName = name ?? reading?.name ?? "";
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
    /** What Atlas answered when it didn't save. */
    refusal,
    ready: ready && !out,
    /** New words: Atlas reads them afresh, and names them again; a suggestion changed first
     * keeps its name, the user's to change. */
    say: (words: string) => {
      setText(words);
      if (!known) setName(null);
      setRefusal(null);
    },
    /** A template keeps its own name (the user's to change), the one Atlas's matching
     * suggestion goes by, so saving it hides that suggestion. */
    pick: (template: RoutineTemplate) => {
      setText(template.sentence);
      setName(template.name);
      setRefusal(null);
    },
    save: async () => {
      if (!ready || out || !reading || !reading.scheduleSaid) return;
      setBusy(true);
      setRefusal(null);
      const saved = await attempt(
        onSave({ ...toSave(edit, shownName, reading), suggestion: suggestion?.id }),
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

/** Describe it: one sentence, and what Atlas read it as. */
function Describe({
  sheet,
  editing,
}: {
  sheet: ReturnType<typeof useRoutineSheet>;
  editing: boolean;
}) {
  return (
    <>
      <p className="m-0 text-meta text-ink-2">
        {editing ? "Change what it does or when it runs." : "Say what Atlas should do, and when."}
      </p>
      <label className="label" htmlFor="routine-sentence">
        What should Atlas do, and when?
      </label>
      <AskFrame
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
          placeholder="Like “every Friday at 5, recap my pipeline” or “each morning, chase unpaid invoices”"
          onChange={(event) => sheet.say(event.target.value)}
          className="flex-1 self-center py-2 text-body"
        />
      </AskFrame>
      {sheet.typed && <Reading read={sheet.read} name={sheet.name} onName={sheet.setName} />}
      {sheet.refusal && (
        <output role="alert" className="text-meta text-deny">
          {sheet.refusal}
        </output>
      )}
    </>
  );
}

/** What Atlas read the sentence as: its name (the user's to change), when it runs (with the pages
 * it watches), what it does in the user's words and its end date, and what stands in Create's way.
 * The instruction Atlas writes for its runs is never shown. */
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
  const zone = useRoutinesZone();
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
            className="w-full rounded-inset bg-paper-2 px-3 py-2 text-body shadow-[inset_0_0_0_1px_var(--color-hair-2)] outline-none focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
          />
          <Facts
            facts={[
              {
                term: "Runs",
                value: reading.scheduleSaid ?? <span className="text-ink-3">Not said yet</span>,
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

/** The templates Atlas lists, each by its short description, or by what Atlas saw while it
 * suggests that routine; picking one fills its whole sentence for Atlas to read. */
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
            className={`${ROW} w-full text-left [@media(hover:hover)]:hover:bg-paper-3`}
          >
            <Mark icon="repeat" />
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

/** What Save sends: the routine as Atlas read it, under the name shown. */
function toSave(
  edit: Routine | undefined,
  name: string,
  reading: NonNullable<ReturnType<typeof useRoutineReading>["reading"]>,
): RoutineToSave {
  const trigger = reading.trigger;
  if (!trigger) throw new Error("Say when this routine should run.");
  return {
    id: edit?.id,
    revision: edit?.revision,
    on: edit?.on,
    name: name.trim(),
    task: reading.task,
    description: reading.description,
    trigger,
    endsAt: reading.endsAt ?? null,
    cadence: cadenceOf(reading.scheduleSaid ?? "Once"),
  };
}
