// Settings › Where Atlas runs
// (docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md): the
// computer Atlas runs on, where the user's chats, what Atlas knows and their connections live;
// Connect to another computer by its connect code; and, while connected elsewhere, Use this Mac,
// which puts back the Atlas set up here or sets one up. Switching moves and deletes nothing on
// either computer. Not on the website (`shownTabs`).
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { atlasPlaceQuery } from "../../api/self-hosted";
import { selfHosting } from "../../api/self-hosting";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { computerWord } from "../../lib/platform";
import { useNavigator } from "../../store/nav";
import type { AtlasPlace } from "../../../shared/where-atlas-runs";
import { ConnectByCode } from "../where-atlas-runs";
import { SettingsFrame } from "./SettingsPage";
import { CARD, Group, NOTE, NotReady, Row, ROWS } from "./settings-parts";

/** The computer Atlas runs on, as its row names it. */
function runsOn(place: Exclude<AtlasPlace, { on: "nowhere" }>): string {
  switch (place.on) {
    case "this-computer":
      return `This ${computerWord()}`;
    case "another-computer":
      return place.computer ?? "Another computer";
    case "esoteria":
      return "Esoteria's server";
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
          {/* Switching from Esoteria's server would drop its sign-in, which isn't set aside. */}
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
          {place.on === "another-computer" && (
            <UseThisComputer computer={computer} setUpHere={place.thisComputerToo} />
          )}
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
