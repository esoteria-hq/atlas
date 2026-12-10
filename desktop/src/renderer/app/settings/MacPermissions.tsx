// Settings › Privacy › On this Mac: the Glances switch, saying what it reads and what it never
// reads, plus temporary pause, custom app/site blocklist and Clear Glances history.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";
import type { GrantState } from "../../../preload/bridge";
import { useAccountApi } from "../../api/engine-account";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import { attempt } from "../../lib/attempt";
import { onWindows } from "../../lib/platform";
import { useOffline } from "../../store/reach";
import { Confirm, Group, OffNote, Row, ROWS, useKeptSwitch } from "./settings-parts";

const WAITING_FOR_ACCESSIBILITY = "Waiting for Accessibility in System Settings.";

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
  const account = useAccountApi();
  const offline = useOffline();
  const [entry, setEntry] = useState("");
  const [askingClear, setAskingClear] = useState(false);
  const [clearing, setClearing] = useState(false);
  if (!glances) return null;

  const waiting = glances.on && (accessibility === "denied" || accessibility === "prompt");
  const here = onWindows() ? "this PC" : "this Mac";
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
    const done = await attempt(account.clearGlances());
    setClearing(false);
    if (!done.ok) {
      toast("Atlas couldn't clear Glances history right now. Try again in a moment.");
      return;
    }
    setAskingClear(false);
    toast("Cleared Glances history.");
  };

  return (
    <Group title="Glances">
      <ul className={ROWS} aria-label="Glances">
        <Row
          anchor="glances"
          title={`Glances on ${here}`}
          sub={
            waiting ? (
              <span role="status" className="inline-flex flex-wrap items-center gap-2 text-ink-2">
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
            ) : !glances.on ? (
              "Off"
            ) : pausedUntil ? (
              `Paused until ${formatPausedUntil(pausedUntil)}`
            ) : (
              "Active"
            )
          }
        >
          {pausedUntil ? (
            <Button
              size="sm"
              variant="quiet"
              disabled={privacy.saving}
              onClick={() => void privacy.pause(null)}
            >
              Resume Glances
            </Button>
          ) : (
            glances.on && (
              <Button
                size="sm"
                variant="quiet"
                disabled={privacy.saving}
                onClick={() => void privacy.pause(60)}
              >
                Pause for 1 hour
              </Button>
            )
          )}
          <Button
            size="sm"
            variant="ghost"
            disabled={offline || clearing}
            onClick={() => setAskingClear(true)}
          >
            Clear Glances history
          </Button>
          <Switch on={glances.on} label="Glances" disabled={glances.saving} onFlip={glances.flip} />
        </Row>
        <li className="flex flex-col gap-2 px-5 py-3">
          <span className="text-faint font-medium text-ink-3">Never read</span>
          <div className="flex flex-wrap items-center gap-1.5" aria-label="Blocked apps and sites">
            {privacy.state.apps.map((app) => (
              <span
                key={`app:${app}`}
                className="inline-flex items-center gap-1 rounded-full bg-paper px-2.5 py-0.5 text-faint text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair)]"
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
                className="inline-flex items-center gap-1 rounded-full bg-paper px-2.5 py-0.5 text-faint text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair)]"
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
            <form
              onSubmit={(event) => void addBlocked(event)}
              className="inline-flex items-center gap-1.5"
            >
              <input
                value={entry}
                onChange={(event) => setEntry(event.target.value)}
                placeholder="App or domain…"
                aria-label="Block app or site"
                className="w-[150px] rounded-paper bg-paper px-2.5 py-1 text-faint text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none placeholder:text-ink-3 focus-visible:outline-2 focus-visible:outline-ink"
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
        </li>
      </ul>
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
    </Group>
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
