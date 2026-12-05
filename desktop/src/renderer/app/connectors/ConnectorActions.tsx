// A connected account's actions on its Manage page, its tool
// list: every row with its on/off toggle and its level (Always allow, Auto-review, Needs
// approval), every action on Auto-review at first, and Drafts off on a row that makes drafts
// (Gmail's and Outlook's Send email, Slack's Send messages). A row that only reads has its toggle
// alone: it never waits for review; so does one that always asks (a purchase, a money app's
// changes), whose card the floor keeps at every level. Each change is saved by the user's click
// (`api/permission-levels.ts`); a custom MCP tool switched on names the revision the page showed.
import { type ReactNode, useState } from "react";
import type {
  ConnectorActionView,
  PermissionLevelChoice,
  PermissionLevelSetParams,
  PermissionLevelsView,
} from "../../../contract/generated";
import { failureWords } from "../../api";
import { usePermissionLevelChange, usePermissionLevels } from "../../api/permission-levels";
import { toast } from "../../components/toast";
import { PANEL_BOX, PanelGroup } from "./connector-parts";
import { Switch } from "../../components/ui/switch";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";

const LEVELS: readonly (readonly [level: PermissionLevelChoice, label: string])[] = [
  ["always_allow", "Always allow"],
  ["auto_review", "Auto-review"],
  ["needs_approval", "Needs approval"],
];

const NOT_SAVED = "Atlas could not save that. Nothing changed.";
// More rows than this get a filter.
const FILTER_FROM = 12;

const isLevel = (value: string): value is PermissionLevelChoice =>
  LEVELS.some(([level]) => level === value);

function withoutALevel(action: ConnectorActionView): string {
  if (action.always_asks) return "Always asks you";
  return action.effect === "drafts" ? "Only private drafts" : "Only reads";
}

export function ConnectorActions({
  connectionId,
  action,
}: {
  connectionId: string;
  /** A key of the group's own, beside its heading (a custom connector's Refresh tools); with one,
   * the group shows whatever its actions' read says: loading, failed or empty. */
  action?: ReactNode;
}) {
  const read = usePermissionLevels(connectionId);
  const [filter, setFilter] = useState("");
  if (!read.data) {
    if (!action) return null;
    return (
      <PanelGroup label="What Atlas can do" action={action}>
        {read.isError && <p className="m-0 text-meta text-ink-3">Atlas couldn't read its tools.</p>}
      </PanelGroup>
    );
  }
  if (read.data.actions.length === 0 && !action) return null;
  const view = read.data;
  if (view.actions.length === 0) {
    return (
      <PanelGroup label="What Atlas can do" action={action}>
        <p className="m-0 text-meta text-ink-3">It offers Atlas no tools yet.</p>
      </PanelGroup>
    );
  }
  const wanted = filter.trim().toLowerCase();
  const shown = wanted
    ? view.actions.filter((a) => `${a.label} ${a.about}`.toLowerCase().includes(wanted))
    : view.actions;
  return (
    <PanelGroup label="What Atlas can do" aside="and when it asks you first" action={action}>
      {view.actions.length > FILTER_FROM && (
        <input
          type="search"
          aria-label="Find an action"
          placeholder="Find an action"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          className="rounded-[6px] bg-paper-3 px-3 py-2 text-meta text-ink outline-none placeholder:text-ink-3 focus-visible:outline-2 focus-visible:outline-ink"
        />
      )}
      <ul aria-label="Actions" className={PANEL_BOX}>
        {shown.map((action) => (
          <ActionRow key={action.id} view={view} action={action} />
        ))}
      </ul>
      <p className="m-0 text-faint text-ink-3">
        Switch off what Atlas shouldn't do here. Auto-review lets a check look at each change first.
        Always allow skips it, except a send in a routine, a Wake-up or a chat where Atlas has read
        what others wrote, such as an email, a web page or a Slack message. Needs approval always
        brings it to you on a card. Payments, deletes, access changes and sends to many people
        always come to you.
      </p>
    </PanelGroup>
  );
}

function ActionRow({ view, action }: { view: PermissionLevelsView; action: ConnectorActionView }) {
  const change = usePermissionLevelChange();
  const offline = useOffline();
  const [saving, setSaving] = useState(false);
  const save = async (changed: Omit<PermissionLevelSetParams, "connection_id" | "action">) => {
    setSaving(true);
    const saved = await attempt(
      change({ connection_id: view.connection_id, action: action.id, ...changed }),
    );
    if (!saved.ok) toast(failureWords(saved.error, NOT_SAVED));
    setSaving(false);
  };
  const busy = offline || saving;
  return (
    <li
      aria-label={action.label}
      className="flex min-h-[52px] flex-col justify-center gap-1.5 px-4 py-2.5"
    >
      <div className="flex items-center gap-3">
        <div className="min-w-0 flex-1">
          <span className="block text-body text-ink">{action.label}</span>
          {action.about && action.about !== action.label && (
            <span className="block truncate text-faint text-ink-3">{action.about}</span>
          )}
        </div>
        {action.leveled ? (
          <select
            aria-label={`${action.label}: level`}
            value={action.level}
            disabled={busy || !action.enabled}
            onChange={(e) => {
              if (isLevel(e.target.value)) void save({ level: e.target.value });
            }}
            className="h-[30px] rounded-[6px] border-0 bg-paper px-2.5 text-meta text-ink disabled:text-ink-3"
          >
            {LEVELS.map(([level, label]) => (
              <option key={level} value={level}>
                {label}
              </option>
            ))}
          </select>
        ) : (
          <span className="text-meta text-ink-3">{withoutALevel(action)}</span>
        )}
        <Switch
          on={action.enabled}
          label={action.label}
          disabled={busy}
          onFlip={() =>
            void save({
              enabled: !action.enabled,
              ...(view.revision != null && { expected_revision: view.revision }),
            })
          }
        />
      </div>
      {action.makes_drafts && action.enabled && (
        <label className="flex items-center gap-2 text-faint text-ink-2">
          <input
            type="checkbox"
            checked={action.drafts_off}
            disabled={busy}
            onChange={(e) => void save({ drafts_off: e.target.checked })}
          />
          Drafts off: send without showing you a draft first. Auto Review still checks each send; on
          Always allow, only one in a routine, a Wake-up or a chat where Atlas has read what others
          wrote.
        </label>
      )}
    </li>
  );
}
