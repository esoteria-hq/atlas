// A connector's linked skills: previewed before connecting and toggled live once connected.
import { useState } from "react";
import type { SkillView } from "../../../contract/generated";
import { failureWords } from "../../api";
import { useSkillActions, useSkillRead, useSkills } from "../../api/skills";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { toast } from "../../components/toast";
import { Switch } from "../../components/ui/switch";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { PANEL_BOX, PanelGroup } from "./connector-parts";

const INITIAL_SHOWN = 5;

export function ConnectorSkills({
  connectorId,
  connected,
}: {
  connectorId: string;
  connected: boolean;
}) {
  const read = useSkills();
  const [expanded, setExpanded] = useState(false);
  const [inspecting, setInspecting] = useState<string | null>(null);

  const skills = (read.data ?? []).filter((skill) => skill.connector === connectorId);
  if (skills.length === 0) return null;

  const shown = expanded ? skills : skills.slice(0, INITIAL_SHOWN);
  const hidden = skills.length - shown.length;

  return (
    <PanelGroup
      label={`Skills · ${skills.length}`}
      aside={connected ? "Active" : "Activates on connect"}
    >
      <ul aria-label="Skills" className={PANEL_BOX}>
        {shown.map((skill) => (
          <SkillRow
            key={skill.id}
            skill={skill}
            connected={connected}
            open={inspecting === skill.id}
            onToggleOpen={() => setInspecting(inspecting === skill.id ? null : skill.id)}
          />
        ))}
        {skills.length > INITIAL_SHOWN && (
          <li>
            <button
              type="button"
              data-raw="row"
              onClick={() => setExpanded(!expanded)}
              className="flex w-full cursor-pointer items-center justify-end gap-1 px-4 py-2.5 text-faint font-medium text-ink-3 hover:bg-paper hover:text-ink"
            >
              {expanded ? "Show less" : `${hidden} more`}
              <Icon name={expanded ? "chevu" : "down"} size="xs" />
            </button>
          </li>
        )}
      </ul>
    </PanelGroup>
  );
}

function SkillRow({
  skill,
  connected,
  open,
  onToggleOpen,
}: {
  skill: SkillView;
  connected: boolean;
  open: boolean;
  onToggleOpen: () => void;
}) {
  const actions = useSkillActions();
  const offline = useOffline();
  const [saving, setSaving] = useState(false);

  const flip = async () => {
    setSaving(true);
    const done = await attempt(actions.setEnabled(skill.id, !skill.enabled));
    if (!done.ok) toast(failureWords(done.error, "Atlas could not save that. Nothing changed."));
    setSaving(false);
  };

  return (
    <li className="flex flex-col">
      <div className="flex items-center gap-3 px-4 py-2.5">
        <button
          type="button"
          data-raw="row"
          aria-expanded={open}
          onClick={onToggleOpen}
          className="flex min-w-0 flex-1 cursor-pointer items-center gap-2.5 text-left"
        >
          <span
            aria-hidden="true"
            className="grid size-6 flex-none place-items-center rounded-[6px] bg-paper text-ink-2"
          >
            <Icon name="book" size="xs" />
          </span>
          <span className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="truncate text-body font-medium text-ink">
              {skillTitle(skill.name)}
            </span>
            {skill.description && (
              <span className="truncate text-faint text-ink-3">{skill.description}</span>
            )}
          </span>
        </button>
        {connected && (
          <Switch
            on={skill.enabled}
            label={skillTitle(skill.name)}
            disabled={offline || saving}
            onFlip={() => void flip()}
          />
        )}
      </div>
      {open && <SkillPreview id={skill.id} />}
    </li>
  );
}

/** A skill's name as words: "google-docs" is "Google Docs". */
function skillTitle(name: string): string {
  return name
    .split(/[-_\s]+/)
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

function SkillPreview({ id }: { id: string }) {
  const read = useSkillRead(id);
  return (
    <div className="border-t border-hair-2 bg-paper px-4 py-3 text-meta text-ink-2">
      {read.isPending ? (
        <p className="m-0 text-faint text-ink-3">Loading instructions…</p>
      ) : read.isError || !read.data ? (
        <p className="m-0 text-faint text-ink-3">Could not load this skill.</p>
      ) : (
        <div className="max-h-56 overflow-auto">
          <Markdown text={read.data.content} />
        </div>
      )}
    </div>
  );
}
