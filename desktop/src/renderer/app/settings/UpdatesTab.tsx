// Settings › Updates: the running desktop version and where it stands, and what is new in it.
import type { UpdateState } from "../../../preload/bridge";
import { RELEASE_CHANNELS, type ReleaseChannel } from "../../../shared/client-version";
import { readyToInstall, type UpdatePhase } from "../../../shared/update-phase";
import { Button } from "../../components/ui/button";
import { reinstall, UPDATING, useInstallUpdate, useUpdateState } from "../shell/use-update";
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
    const sub = !state.canUpdate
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
  const { busy, failure, install, check, setChannel } = useInstallUpdate();
  const said = updateWords(state, { selfHosted: useSelfHosted() });
  const installable = readyToInstall(state);
  const channel: ReleaseChannel = state?.channel ?? "stable";
  const switchingDisabled = busy || state?.phase === "checking" || state?.phase === "downloading";
  return (
    <SettingsFrame tab="updates">
      <ul className={ROWS}>
        <Row title={said.title} sub={failure ?? state?.error ?? said.sub}>
          {installable && (
            <Button size="sm" variant="primary" disabled={busy} onClick={() => void install()}>
              {busy ? UPDATING : failure ? "Try again" : "Restart to update"}
            </Button>
          )}
          {state?.checks && !busy && (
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
            title="Release channel"
            sub={
              channel === "nightly"
                ? "Receiving nightly builds from main before stable releases."
                : "Receiving tested stable releases."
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
