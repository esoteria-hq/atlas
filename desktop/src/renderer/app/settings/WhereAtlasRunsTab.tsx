// Settings › Where Atlas runs: the computer Atlas runs on, and connecting to another by its code
// (docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useBringing, useBringingChange } from "../../api/bringing";
import { atlasPlaceQuery } from "../../api/self-hosted";
import { selfHosting } from "../../api/self-hosting";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { computerWord } from "../../lib/platform";
import { useNavigator } from "../../store/nav";
import type { AtlasPlace, SavedComputer } from "../../../shared/where-atlas-runs";
import { ConnectByCode } from "../where-atlas-runs";
import { WebhooksGroup } from "./BringingRouting";
import { ConnectPhone } from "./ConnectPhone";
import { SettingsFrame } from "./SettingsFrame";
import {
  CARD,
  Group,
  NOTE,
  NotReady,
  notSaved,
  Row,
  ROWS,
  useOneChange,
  VALUE,
} from "./settings-parts";

/** The computer Atlas runs on, as its row names it. */
function runsOn(place: Exclude<AtlasPlace, { on: "nowhere" }>): string {
  switch (place.on) {
    case "this-computer":
      return `This ${computerWord()}`;
    case "another-computer":
      return place.computer ?? "Another computer";
    case "esoteria":
      return "Atlas Cloud";
    default: {
      const _exhaustive: never = place;
      return _exhaustive;
    }
  }
}

export function WhereAtlasRunsTab() {
  const read = useQuery(atlasPlaceQuery());
  const place = read.data;
  const computer = computerWord();
  return (
    <SettingsFrame tab="where">
      {!place ? (
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      ) : place.on === "nowhere" ? null : (
        <>
          <Group title="Atlas runs on">
            <ul className={ROWS}>
              <Row
                anchor="runs-on"
                title={runsOn(place)}
                sub={
                  place.on === "another-computer" && place.computer === null
                    ? `${place.address} · not answering right now`
                    : place.address
                }
              />
            </ul>
            <p className={NOTE}>Your chats, what Atlas knows and your connections live there.</p>
          </Group>
          <Group title="Connect a phone">
            {place.on === "esoteria" ? (
              <p className={NOTE}>
                Sign in to Atlas on your phone with the same Atlas Cloud account.
              </p>
            ) : window.atlas.phonePairing ? (
              <ConnectPhone bridge={window.atlas.phonePairing} address={place.address} />
            ) : null}
          </Group>
          {place.on !== "esoteria" && (
            <Group title="Connect to another computer">
              <div className={`${CARD} flex flex-col gap-3 px-5 py-4`} data-ui-anchor="connect">
                <p className="m-0 text-faint text-ink-3">
                  A Mac mini, Linux box or server on your network or Tailscale. On it, run atlas
                  connect and paste the code here.
                </p>
                <ConnectByCode />
              </div>
              <p className={NOTE}>Switching never moves or deletes anything on either computer.</p>
            </Group>
          )}
          {place.on !== "esoteria" && <AtlasCloudGroup />}
          {place.on !== "esoteria" && <SavedComputersGroup />}
          {place.on === "another-computer" && (
            <UseThisComputer computer={computer} setUpHere={place.thisComputerToo} />
          )}
          {place.on !== "esoteria" && <SelfHostedWebhooks />}
        </>
      )}
    </SettingsFrame>
  );
}

/** Run Atlas on this Mac instead: the Atlas set up here, put back; or, with none here, setting
 * Atlas up here. Once it is put back, a press after a reopen that failed only reopens: nothing is
 * set aside any more, so switching again would set Atlas up afresh. */
function UseThisComputer({ computer, setUpHere }: { computer: string; setUpHere: boolean }) {
  const navigator = useNavigator();
  const [busy, setBusy] = useState(false);
  const [stuck, setStuck] = useState<"reopen" | "switch" | null>(null);
  const use = async () => {
    const bridge = window.atlas.whereAtlasRuns;
    if (!bridge) return;
    setBusy(true);
    if (stuck !== "reopen") {
      const used = await attempt(bridge.switchToThisComputer());
      if (!used.ok) {
        setStuck("switch");
        setBusy(false);
        return;
      }
      if (used.value === "none-here") {
        void attempt(selfHosting().setUp());
        navigator.go("settingUpHere");
        return;
      }
    }
    if (!(await attempt(window.atlas.signIn.reopen())).ok) {
      setStuck("reopen");
      setBusy(false);
    }
  };
  return (
    <Group title={`Run Atlas on this ${computer} instead`}>
      <ul className={ROWS}>
        <Row
          anchor="use-this-computer"
          title={`Use this ${computer}`}
          sub={
            setUpHere
              ? `Back to the Atlas on this ${computer}, with its own chats and what it knows. The other computer keeps everything of its own.`
              : `Sets Atlas up on this ${computer}, starting fresh. The other computer keeps everything of its own.`
          }
        >
          <Button size="sm" disabled={busy} onClick={() => void use()}>
            Use this {computer}
          </Button>
        </Row>
      </ul>
      {stuck && (
        <p role="alert" className={NOTE}>
          {stuck === "reopen"
            ? "Atlas couldn't open again by itself. Quit Atlas and open it again."
            : "Atlas couldn't switch. Nothing changed."}
        </p>
      )}
    </Group>
  );
}

function AtlasCloudGroup() {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const signInToCloud = async () => {
    setBusy(true);
    setFailed(null);
    const signed = await attempt(window.atlas.signIn.start());
    if (!signed.ok || signed.value !== "signed-in") {
      setFailed(
        signed.ok && signed.value === "cancelled"
          ? null
          : "Atlas couldn't sign in to Atlas Cloud. Try again.",
      );
      setBusy(false);
      return;
    }
    if (!(await attempt(window.atlas.signIn.reopen())).ok) {
      setFailed("Atlas couldn't open again by itself. Quit Atlas and open it again.");
      setBusy(false);
    }
  };
  return (
    <Group title="Atlas Cloud">
      <ul className={ROWS}>
        <Row
          anchor="atlas-cloud"
          title="Sign in to Atlas Cloud"
          sub="Run Atlas 24/7 in the cloud with a cloud browser, even while this computer sleeps. Your local setup stays untouched."
        >
          <Button size="sm" disabled={busy} onClick={() => void signInToCloud()}>
            {busy ? "Signing in…" : "Sign in to Atlas Cloud"}
          </Button>
        </Row>
      </ul>
      {failed && (
        <p role="alert" className={NOTE}>
          {failed}
        </p>
      )}
    </Group>
  );
}

function SelfHostedWebhooks() {
  const page = useBringing().data;
  const change = useBringingChange();
  const { one, locked } = useOneChange();
  if (!page || page.webhooks.hosted) return null;
  const run: ReturnType<typeof useBringingChange> = async (method, params) => {
    const done = await one(change(method, params));
    if (!done.ok) {
      toast(notSaved(done.error, { refusals: true }));
      throw done.error;
    }
  };
  return <WebhooksGroup webhooks={page.webhooks} locked={locked} run={run} />;
}

const SAVED_COMPUTERS_KEY = ["saved-computers"] as const;

function SavedComputersGroup() {
  const queries = useQueryClient();
  const bridge = window.atlas.whereAtlasRuns;
  const [busyUrl, setBusyUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const read = useQuery({
    queryKey: SAVED_COMPUTERS_KEY,
    queryFn: async (): Promise<SavedComputer[]> => (await bridge?.saved?.()) ?? [],
    enabled: Boolean(bridge?.saved),
  });
  const saved = read.data ?? [];
  if (saved.length === 0) return null;

  const switchTo = async (serverUrl: string) => {
    if (!bridge?.switchTo) return;
    setBusyUrl(serverUrl);
    setError(null);
    const done = await attempt(bridge.switchTo(serverUrl));
    if (!done.ok || !done.value.ok) {
      setError("Atlas couldn't connect to that computer. Nothing changed.");
      setBusyUrl(null);
      return;
    }
    if (!(await attempt(window.atlas.signIn.reopen())).ok) {
      setError("Atlas couldn't open again by itself. Quit Atlas and open it again.");
      setBusyUrl(null);
    }
  };

  const remove = async (serverUrl: string) => {
    if (!bridge?.removeSaved) return;
    setBusyUrl(serverUrl);
    setError(null);
    const done = await attempt(bridge.removeSaved(serverUrl));
    setBusyUrl(null);
    if (!done.ok) {
      setError("Atlas couldn't remove that computer.");
      return;
    }
    await queries.invalidateQueries({ queryKey: SAVED_COMPUTERS_KEY });
  };

  return (
    <Group title="Saved computers">
      <ul className={ROWS}>
        {saved.map((item) => (
          <Row
            key={item.serverUrl}
            title={item.computer ?? item.serverUrl}
            sub={item.computer ? item.serverUrl : undefined}
          >
            <div className="flex items-center gap-2">
              {item.active ? (
                <span className={VALUE}>Connected</span>
              ) : (
                <Button
                  size="sm"
                  disabled={busyUrl !== null}
                  onClick={() => void switchTo(item.serverUrl)}
                >
                  Switch
                </Button>
              )}
              {!item.active && (
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={busyUrl !== null}
                  onClick={() => void remove(item.serverUrl)}
                >
                  Remove
                </Button>
              )}
            </div>
          </Row>
        ))}
      </ul>
      {error && (
        <p role="alert" className={NOTE}>
          {error}
        </p>
      )}
    </Group>
  );
}
