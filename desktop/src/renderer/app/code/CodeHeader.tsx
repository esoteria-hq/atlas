// The slim head of a coding session: its title, repo and branch, how it stands, the Diff toggle,
// Open in Editor, and a quiet ⋯ menu for hand-off, Save as skill, Open folder and Stop.
import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";
import type { CodingJobCard, CodingJobWorkResult } from "../../../contract/generated";
import { AlreadyDone } from "../../api";
import { codingHarnessesQuery } from "../../api/coding-harnesses";
import { UNDER_WAY, useCodingDirectActions } from "../../api/coding-jobs";
import { useEngine } from "../../api/engine-context";
import { buildSkillMarkdown, encodeSkillBase64, useSkillActions } from "../../api/skills";
import { type CardState, CardStatePill } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { Textarea } from "../../components/ui/textarea";
import { attempt } from "../../lib/attempt";
import { PILL } from "../cards/CodingJobCard";

/** How the session stands, as its pill says it: a permission ask waits on the user first. */
function standingOf(card: CodingJobCard, asks: boolean): CardState {
  if (asks) return { tone: "handed", word: "Needs approval" };
  return PILL[card.state];
}

function slugOf(title: string): string {
  const slug = title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 48);
  return slug || "coding-workflow";
}

function skillBodyOf(read: CodingJobWorkResult): string {
  if (read.summary?.trim()) return read.summary.trim();
  const said = [...read.entries]
    .reverse()
    .find((entry) => entry.role === "assistant" && entry.text.trim());
  return said?.text.trim() ?? "";
}

export function CodeHeader({
  read,
  diffOpen,
  onToggleDiff,
  onHandedOff,
  onCard,
}: {
  read: CodingJobWorkResult;
  diffOpen: boolean;
  onToggleDiff: () => void;
  /** The job continues as a new one on another harness. */
  onHandedOff: (card: CodingJobCard) => void;
  /** The job's card as an action's answer carried it. */
  onCard: (card: CodingJobCard) => void;
}) {
  const { card } = read;
  const engine = useEngine();
  const { handoff, gitAction } = useCodingDirectActions();
  const harnessesRead = useQuery(codingHarnessesQuery(engine));
  const [handOffShown, setHandOffShown] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [skillOpen, setSkillOpen] = useState(false);
  const going = UNDER_WAY.has(card.state);
  const standing = standingOf(card, Boolean(read.pending_permission));
  const changes = card.changes && card.changes.files > 0 ? card.changes : null;
  const harnesses = (harnessesRead.data?.harnesses ?? []).filter(
    (harness) => harness.name !== card.agent && harness.id !== card.agent,
  );

  const act = async <T,>(what: string, run: () => Promise<T>, fail: string): Promise<T | null> => {
    if (busy) return null;
    setBusy(what);
    const res = await attempt(run());
    setBusy(null);
    if (!res.ok) {
      toast(res.error instanceof Error ? res.error.message : fail);
      return null;
    }
    return res.value;
  };

  const openEditor = async () => {
    const res = await act(
      "editor",
      () => gitAction({ job_id: card.id, action: "open_editor" }),
      "Atlas couldn't open the editor.",
    );
    if (!res || res instanceof AlreadyDone) return;
    if (!res.ok) toast(res.detail || "Atlas couldn't open the editor.");
  };

  const openFolder = async () => {
    const res = await act(
      "folder",
      () => engine.request("coding_job.open_folder", { job_id: card.id }),
      "Atlas couldn't open that job's folder.",
    );
    if (res && !res.opened) toast("Atlas couldn't open that job's folder.");
  };

  const stop = async () => {
    const res = await act(
      "stop",
      () => engine.once("coding_job.stop", { job_id: card.id }),
      "Atlas couldn't stop that job.",
    );
    if (!res || res instanceof AlreadyDone) return;
    onCard(res.card);
    toast("Stopped the session.");
  };

  const handOffTo = async (agent: string, name: string) => {
    const res = await act(
      "handoff",
      () => handoff({ job_id: card.id, target_agent: agent }),
      "Atlas couldn't hand off that job.",
    );
    if (!res || res instanceof AlreadyDone) return;
    toast(`Handed off to ${name}.`);
    onHandedOff(res.card);
  };

  return (
    <div className="flex flex-none flex-col border-b border-hair-2 bg-paper-2">
      <header className="flex min-w-0 items-center gap-3 px-5 py-2.5">
        <div className="flex min-w-0 flex-1 items-center gap-2.5">
          <h1 className="m-0 min-w-0 truncate font-display text-title font-medium text-ink">
            {card.title}
          </h1>
          <span className="max-w-[200px] flex-none truncate rounded-full border border-hair-2 bg-paper px-2 py-px font-mono text-label text-ink-3">
            {card.project}
          </span>
          {card.branch && (
            <span className="max-w-[200px] flex-none truncate rounded-full border border-hair-2 bg-paper px-2 py-px font-mono text-label text-ink-3">
              {card.branch}
            </span>
          )}
          <span role="status" className="flex flex-none">
            <CardStatePill state={standing} />
          </span>
        </div>
        <div className="flex flex-none items-center gap-1">
          <Button
            type="button"
            size="sm"
            variant={diffOpen ? "primary" : "quiet"}
            aria-pressed={diffOpen}
            onClick={onToggleDiff}
          >
            Diff
            {changes && (
              <span className="font-mono tabular-nums">
                {" "}
                +{changes.added} −{changes.removed}
              </span>
            )}
          </Button>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={busy !== null}
            onClick={() => void openEditor()}
          >
            {busy === "editor" ? "Opening…" : "Open in Editor"}
          </Button>
          <DropdownMenu onOpenChange={(open) => !open && setHandOffShown(false)}>
            <DropdownMenuTrigger asChild>
              <Button
                type="button"
                size="icon-sm"
                variant="ghost"
                aria-label="More session actions"
                title="More"
                disabled={busy !== null}
              >
                <Icon name="more" size="xs" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-[240px]">
              <DropdownMenuItem
                mark="term"
                disabled={harnesses.length === 0}
                onSelect={(event) => {
                  event.preventDefault();
                  setHandOffShown((was) => !was);
                }}
              >
                <span className="min-w-0 flex-1 truncate">Hand off to another harness</span>
              </DropdownMenuItem>
              {handOffShown &&
                harnesses.map((harness) => (
                  <DropdownMenuItem
                    key={harness.id}
                    className="pl-9"
                    onSelect={() => void handOffTo(harness.id, harness.name)}
                  >
                    <span className="min-w-0 flex-1 truncate">{harness.name}</span>
                  </DropdownMenuItem>
                ))}
              <DropdownMenuItem mark="book" onSelect={() => setSkillOpen(true)}>
                Save as skill
              </DropdownMenuItem>
              {card.where === "mac" && (
                <DropdownMenuItem mark="folder" onSelect={() => void openFolder()}>
                  Open folder
                </DropdownMenuItem>
              )}
              {going && (
                <>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem mark="stop" onSelect={() => void stop()}>
                    Stop
                  </DropdownMenuItem>
                </>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </header>
      {skillOpen && <SaveSkill read={read} onDone={() => setSkillOpen(false)} />}
    </div>
  );
}

function SaveSkill({ read, onDone }: { read: CodingJobWorkResult; onDone: () => void }) {
  const skills = useSkillActions();
  const [name, setName] = useState(() => slugOf(read.card.title));
  const [description, setDescription] = useState(read.card.title);
  const [body, setBody] = useState(() => skillBodyOf(read));
  const [saving, setSaving] = useState(false);
  const nameId = useId();
  const descId = useId();
  const bodyId = useId();

  const save = async (event: FormEvent) => {
    event.preventDefault();
    const cleanName = name.trim();
    const cleanDesc = description.trim();
    if (!cleanName || !cleanDesc || saving) return;
    setSaving(true);
    const markdown = buildSkillMarkdown(cleanName, cleanDesc, body);
    const res = await attempt(
      skills.importSkill({ files: { "SKILL.md": encodeSkillBase64(markdown) } }),
    );
    setSaving(false);
    if (!res.ok) {
      toast(res.error instanceof Error ? res.error.message : "Atlas couldn't save that skill.");
      return;
    }
    toast(`Saved /${cleanName} skill.`);
    onDone();
  };

  return (
    <form
      aria-label="Save as skill"
      onSubmit={(event) => void save(event)}
      className="mx-5 mb-3 flex flex-col gap-2.5 rounded-paper border border-hair bg-paper p-3.5 shadow-(--shadow-sheet)"
    >
      <span className="flex items-center gap-1.5 text-meta font-medium text-ink">
        <Icon name="book" size="xs" className="text-ink-3" />
        Save this workflow as a skill
      </span>
      <div className="grid grid-cols-2 gap-2.5">
        <div className="flex flex-col gap-1 text-faint text-ink-3">
          <label htmlFor={nameId}>Skill name</label>
          <input
            id={nameId}
            type="text"
            value={name}
            disabled={saving}
            onChange={(event) => setName(event.target.value)}
            className="rounded-inset border border-hair bg-paper-2 px-2.5 py-1.5 font-mono text-meta text-ink outline-none focus:border-ink"
          />
        </div>
        <div className="flex flex-col gap-1 text-faint text-ink-3">
          <label htmlFor={descId}>Description</label>
          <input
            id={descId}
            type="text"
            value={description}
            disabled={saving}
            onChange={(event) => setDescription(event.target.value)}
            className="rounded-inset border border-hair bg-paper-2 px-2.5 py-1.5 text-meta text-ink outline-none focus:border-ink"
          />
        </div>
      </div>
      <div className="flex flex-col gap-1 text-faint text-ink-3">
        <label htmlFor={bodyId}>Instructions</label>
        <Textarea
          id={bodyId}
          rows={4}
          size="lines"
          value={body}
          disabled={saving}
          onChange={(event) => setBody(event.target.value)}
        />
      </div>
      <div className="flex items-center justify-end gap-1.5">
        <Button type="button" size="sm" variant="ghost" disabled={saving} onClick={onDone}>
          Cancel
        </Button>
        <Button
          type="submit"
          size="sm"
          variant="primary"
          disabled={saving || !name.trim() || !description.trim()}
        >
          {saving ? "Saving…" : "Save skill"}
        </Button>
      </div>
    </form>
  );
}
