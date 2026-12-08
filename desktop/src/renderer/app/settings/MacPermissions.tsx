// Settings › Privacy › On this Mac: the Glances switch, saying what it reads and what it never
// reads, plus temporary pause, custom app/site blocklist and Clear Glances history.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";
import type { GrantState } from "../../../preload/bridge";
import { useSources } from "../../api/sources";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import { attempt } from "../../lib/attempt";
import { onWindows } from "../../lib/platform";
import { useOffline } from "../../store/reach";
import { Confirm, Group, OffNote, Row, ROWS, useKeptSwitch } from "./settings-parts";

const GLANCES_READS =
  "Reads the words in the window you're using as you move between apps and pages, so Atlas remembers what you saw. Never a picture, a password, a private window, or bank, payroll, health and sign-in pages.";

const WAITING_FOR_ACCESSIBILITY =
  "Glances is waiting for Accessibility. Turn Atlas on there in System Settings and it starts.";

const PRIVACY_KEY = ["mac", "glances-privacy"] as const;

function parseBlockedEntry(raw: string): { kind: "app" | "host"; value: string } | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (/^https?:\/\//i.test(trimmed)) {
    try {
      const host = new URL(trimmed).hostname.toLowerCase().replace(/\.+$/, "");
      return host ? { kind: "host", value: host } : null;
    } catch {
      return null;
    }
  }
  const lower = trimmed.toLowerCase().replace(/\/+$/, "");
  if (lower.includes(".") && !lower.includes(" ")) {
    const host = lower.split("/")[0]?.replace(/^\.+|\.+$/g, "") ?? "";
    return host ? { kind: "host", value: host } : null;
  }
  return { kind: "app", value: lower };
}

function formatPausedUntil(epochMs: number): string {
  return new Date(epochMs).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
}

export function MacPermissions() {
  const glances = useKeptSwitch("mac-glances", {
    read: () => window.atlas.mac.glances(),
    set: (on) => window.atlas.mac.switchGlances(on),
  });
  const accessibility = useAccessibility();
  const privacy = useGlancePrivacy(glances !== null);
  if (!glances) return null;
  const waiting = glances.on && (accessibility === "denied" || accessibility === "prompt");
  const here = onWindows() ? "On this PC" : "On this Mac";
  return (
    <Group title={here}>
      <ul className={ROWS} aria-label={here}>
        <Row
          anchor="glances"
          title="Glances"
          sub={
            <>
              {GLANCES_READS}
              {waiting && (
                <span role="status" className="mt-1.5 flex flex-wrap items-center gap-2 text-ink-2">
                  {WAITING_FOR_ACCESSIBILITY}
                  <Button
                    size="sm"
                    variant="quiet"
                    aria-label="Open System Settings for Accessibility"
                    onClick={() => void window.atlas.grants.openSettings("accessibility")}
                  >
                    Open System Settings
                  </Button>
                </span>
              )}
              <GlanceControls glancesOn={glances.on} privacy={privacy} />
            </>
          }
        >
          <Switch on={glances.on} label="Glances" disabled={glances.saving} onFlip={glances.flip} />
        </Row>
      </ul>
    </Group>
  );
}

function GlanceControls({
  glancesOn,
  privacy,
}: {
  glancesOn: boolean;
  privacy: ReturnType<typeof useGlancePrivacy>;
}) {
  const sources = useSources();
  const offline = useOffline();
  const [entry, setEntry] = useState("");
  const [askingClear, setAskingClear] = useState(false);
  const [clearing, setClearing] = useState(false);
  const pausedUntil = privacy.state.pausedUntil;

  const addBlocked = async (event: FormEvent) => {
    event.preventDefault();
    const parsed = parseBlockedEntry(entry);
    if (!parsed) return;
    const apps =
      parsed.kind === "app"
        ? [...new Set([...privacy.state.apps, parsed.value])]
        : privacy.state.apps;
    const hosts =
      parsed.kind === "host"
        ? [...new Set([...privacy.state.hosts, parsed.value])]
        : privacy.state.hosts;
    await privacy.saveBlocked(apps, hosts);
    setEntry("");
  };

  const removeBlocked = (kind: "app" | "host", value: string) => {
    const apps =
      kind === "app" ? privacy.state.apps.filter((a) => a !== value) : privacy.state.apps;
    const hosts =
      kind === "host" ? privacy.state.hosts.filter((h) => h !== value) : privacy.state.hosts;
    void privacy.saveBlocked(apps, hosts);
  };

  const clearHistory = async () => {
    setClearing(true);
    const done = await attempt(sources.clearGlances());
    setClearing(false);
    if (!done.ok) {
      toast("Atlas couldn't clear Glances history right now. Try again in a moment.");
      return;
    }
    setAskingClear(false);
    toast("Cleared Glances history.");
  };

  return (
    <div className="mt-3 flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        {pausedUntil ? (
          <>
            <span className="text-faint text-ink-2">
              Paused until {formatPausedUntil(pausedUntil)}
            </span>
            <Button
              size="sm"
              variant="quiet"
              disabled={privacy.saving}
              onClick={() => void privacy.pause(null)}
            >
              Resume Glances
            </Button>
          </>
        ) : (
          <Button
            size="sm"
            variant="quiet"
            disabled={!glancesOn || privacy.saving}
            onClick={() => void privacy.pause(60)}
          >
            Pause for 1 hour
          </Button>
        )}
        <Button
          size="sm"
          variant="quiet"
          disabled={offline || clearing}
          onClick={() => setAskingClear(true)}
        >
          Clear Glances history
        </Button>
      </div>

      <div className="flex flex-col gap-2">
        <span className="text-faint text-ink-2">Never read these apps or sites</span>
        {(privacy.state.apps.length > 0 || privacy.state.hosts.length > 0) && (
          <div className="flex flex-wrap gap-1.5" aria-label="Blocked apps and sites">
            {privacy.state.apps.map((app) => (
              <span
                key={`app:${app}`}
                className="inline-flex items-center gap-1 rounded-[6px] bg-paper-3 px-2 py-0.5 text-faint text-ink-2"
              >
                {app}
                <button
                  type="button"
                  aria-label={`Remove ${app}`}
                  className="text-ink-3 hover:text-ink"
                  onClick={() => removeBlocked("app", app)}
                >
                  <Icon name="x" size="xs" />
                </button>
              </span>
            ))}
            {privacy.state.hosts.map((host) => (
              <span
                key={`host:${host}`}
                className="inline-flex items-center gap-1 rounded-[6px] bg-paper-3 px-2 py-0.5 text-faint text-ink-2"
              >
                {host}
                <button
                  type="button"
                  aria-label={`Remove ${host}`}
                  className="text-ink-3 hover:text-ink"
                  onClick={() => removeBlocked("host", host)}
                >
                  <Icon name="x" size="xs" />
                </button>
              </span>
            ))}
          </div>
        )}
        <form onSubmit={(event) => void addBlocked(event)} className="flex flex-wrap gap-2">
          <input
            value={entry}
            onChange={(event) => setEntry(event.target.value)}
            placeholder="App name or domain (e.g. Signal, docs.internal)"
            aria-label="Block app or site"
            className="min-w-[200px] flex-1 rounded-[10px] bg-paper-2 px-2.5 py-1 text-faint text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none placeholder:text-ink-3"
          />
          <Button
            size="sm"
            variant="quiet"
            type="submit"
            disabled={!entry.trim() || privacy.saving}
          >
            Block
          </Button>
        </form>
      </div>

      {askingClear && (
        <Confirm
          title="Clear Glances history?"
          keep="Keep Glances"
          go="Clear Glances"
          going="Clearing"
          busy={clearing}
          offline={offline}
          onKeep={() => setAskingClear(false)}
          onGo={() => void clearHistory()}
        >
          <p className="m-0 text-body">
            Atlas deletes every Glance it saved and empties any waiting on this computer. Your
            chats, memory and Rolodex stay untouched.
          </p>
          {offline && <OffNote waits="Clearing Glances waits" />}
        </Confirm>
      )}
    </div>
  );
}

function useGlancePrivacy(enabled: boolean) {
  const queries = useQueryClient();
  const [saving, setSaving] = useState(false);
  const { data } = useQuery({
    queryKey: PRIVACY_KEY,
    enabled,
    queryFn: () => window.atlas.mac.glancePrivacy(),
  });
  const state = data ?? { apps: [], hosts: [], pausedUntil: null };
  const saveBlocked = async (apps: string[], hosts: string[]) => {
    setSaving(true);
    const done = await attempt(window.atlas.mac.setGlanceBlocked(apps, hosts));
    if (done.ok) queries.setQueryData(PRIVACY_KEY, done.value);
    setSaving(false);
  };
  const pause = async (minutes: number | null) => {
    setSaving(true);
    const done = await attempt(window.atlas.mac.pauseGlances(minutes));
    if (done.ok) queries.setQueryData(PRIVACY_KEY, done.value);
    setSaving(false);
  };
  return { state, saving, saveBlocked, pause };
}

function useAccessibility(): GrantState | null {
  const { data, refetch } = useQuery({
    queryKey: ["grants", "accessibility"],
    queryFn: async () => (await window.atlas.grants.read(["accessibility"])).accessibility,
  });
  // Coming back from another app leaves the page visible throughout, which is all Query hears.
  useEffect(() => {
    const again = () => void refetch();
    window.addEventListener("focus", again);
    return () => window.removeEventListener("focus", again);
  }, [refetch]);
  return data ?? null;
}
