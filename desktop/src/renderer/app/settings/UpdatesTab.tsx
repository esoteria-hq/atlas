// Settings › Updates: the running desktop version and where it stands, and what is new in it.
import type { UpdateState } from "../../../preload/bridge";
import { RELEASE_CHANNELS, type ReleaseChannel } from "../../../shared/client-version";
import { readyToInstall, type UpdatePhase } from "../../../shared/update-phase";
import { AtlasMark } from "../../components/brand";
import { Button } from "../../components/ui/button";
import {
  MOVE_TO_APPLICATIONS_COPY,
  reinstall,
  UPDATING,
  useInstallUpdate,
  useUpdateState,
  WAITING_COPY,
} from "../shell/use-update";
import { useSelfHosted } from "../../api/self-hosted";
import { WhatsNewList } from "../shell/UpdateCard";
import { SettingsFrame } from "./SettingsFrame";
import { CARD, Group, Row, ROWS } from "./settings-parts";

interface Said {
  title: string;
  sub: string;
}

const NEWER: Record<
  Exclude<UpdatePhase, "failed" | "checking">,
  (latest: string, state: UpdateState) => string
> = {
  idle: () => "Ready to install. Restart Atlas or quit normally to finish.",
  downloading: (latest, state) => `Downloading Atlas ${latest}: ${state.progress ?? 0}%.`,
  ready: () => "Ready to install. Restart Atlas or quit normally to finish.",
  waiting: () => WAITING_COPY,
  verifying: () => "Saving your drafts and preparing the update.",
  installing: () => "Saving your drafts and preparing the update.",
};

export function updateWords(
  state: UpdateState | null,
  { selfHosted = false }: { selfHosted?: boolean } = {},
): Said {
  if (!state) return { title: "Atlas", sub: "Checking for a newer Atlas." };
  const { current, latest, phase } = state;
  if (phase === "failed")
    return {
      title: `Atlas ${current}`,
      sub: state.error ?? "The update could not finish. Try again.",
    };
  if (phase === "checking") return { title: `Atlas ${current}`, sub: "Checking for updates." };
  if (state.available && latest) {
    const sub = state.moveRequired
      ? MOVE_TO_APPLICATIONS_COPY
      : !state.canUpdate
        ? `This build can't update itself. ${reinstall(selfHosted)}.`
        : NEWER[phase](latest, state);
    return { title: `Atlas ${latest} is available`, sub };
  }
  if (latest) return { title: `Atlas ${current}`, sub: "Up to date" };
  return {
    title: `Atlas ${current}`,
    sub: state.checks
      ? "Atlas couldn't check for updates, so this is unknown, not up to date."
      : "This build can't check for updates from here.",
  };
}

export function UpdatesTab() {
  const state = useUpdateState();
  const {
    busy,
    stopping,
    moving,
    failure,
    install,
    stopAndInstall,
    moveToApplications,
    check,
    setChannel,
  } = useInstallUpdate();
  const said = updateWords(state, { selfHosted: useSelfHosted() });
  const moveRequired = !!state?.available && state.moveRequired;
  const waiting =
    !!state?.available && state.canUpdate && !state.moveRequired && state.phase === "waiting";
  const installable = readyToInstall(state);
  const channel: ReleaseChannel = state?.channel ?? "stable";
  const switchingDisabled =
    busy ||
    stopping ||
    moving ||
    waiting ||
    state?.phase === "checking" ||
    state?.phase === "downloading";
  return (
    <SettingsFrame tab="updates">
      <ul className={ROWS}>
        <Row
          lead={<AtlasMark size={32} />}
          title={said.title}
          sub={failure ?? state?.error ?? said.sub}
        >
          {moveRequired && (
            <Button
              size="sm"
              variant="primary"
              disabled={moving}
              onClick={() => void moveToApplications()}
            >
              Move to Applications
            </Button>
          )}
          {waiting && (
            <Button
              size="sm"
              variant="primary"
              disabled={stopping}
              onClick={() => void stopAndInstall()}
            >
              {stopping ? UPDATING : "Stop and update"}
            </Button>
          )}
          {installable && (
            <Button size="sm" variant="primary" disabled={busy} onClick={() => void install()}>
              {busy ? UPDATING : failure ? "Try again" : "Restart to update"}
            </Button>
          )}
          {state?.checks && !busy && !waiting && !moving && (
            <Button
              size="sm"
              data-ui-anchor="check"
              disabled={state.phase === "checking" || state.phase === "downloading"}
              onClick={() => void check()}
            >
              {state.phase === "failed" ? "Retry update" : "Check now"}
            </Button>
          )}
        </Row>
        {state?.checks && (
          <Row
            icon="layers"
            title="Release channel"
            sub={
              channel === "nightly"
                ? "Every night's build, before it is stable."
                : "Tested releases."
            }
          >
            <div className="flex items-center gap-1.5" role="group" aria-label="Release channel">
              {RELEASE_CHANNELS.map((option) => (
                <Button
                  key={option}
                  size="sm"
                  variant={channel === option ? "primary" : "outline"}
                  aria-pressed={channel === option}
                  disabled={switchingDisabled}
                  onClick={() => void setChannel(option)}
                >
                  {option === "nightly" ? "Nightly" : "Stable"}
                </Button>
              ))}
            </div>
          </Row>
        )}
      </ul>
      {state?.currentNotes && (
        <Group title={`What's new in Atlas ${state.current}`}>
          <WhatsNewList notes={state.currentNotes} className={`${CARD} px-5 py-4`} />
        </Group>
      )}
    </SettingsFrame>
  );
}
