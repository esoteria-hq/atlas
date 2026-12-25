// Settings › Voice and keys, in groups: Shortcuts, Writing, Audio and App behavior.
import { useEffect, useState } from "react";
import { type KeyChoices, type KeyName, keysHold } from "../../../shared/keys";
import {
  type KeyFix,
  type KeyNotice,
  backupLine,
  dictateKeyWord,
  keyNotices,
} from "../../../shared/key-health";
import { useKeysHealth } from "../../lib/use-keys-health";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { composeKeyName } from "../../lib/platform";
import { MicrophoneSettings } from "./MicrophoneSettings";
import { KeyPicker } from "./KeyPicker";
import { SettingsFrame } from "./SettingsFrame";
import { SoundsRow } from "./SoundsRow";
import { WritingSettings } from "./WritingSettings";
import { Switch } from "../../components/ui/switch";
import { BOX, Group, Row, ROWS, StatusDot, useKeptSwitch } from "./settings-parts";

const DICTATE_DOES = "Types what you say into any app.";
const COMPOSE_DOES = "Ask or tell Atlas anything.";

export function KeysTab() {
  const [choices, setChoices] = useState<KeyChoices>(() => window.atlas.keys.now());
  useEffect(() => window.atlas.keys.onChange(setChoices), []);
  const health = useKeysHealth();
  const [asked, setAsked] = useState<{ key: KeyName; at: number } | null>(null);
  const change = (key: KeyName) => setAsked({ key, at: Date.now() });
  const key = dictateKeyWord(choices, health, window.atlas.platform);
  const words = { dictate: key, compose: composeKeyName(), platform: window.atlas.platform };
  const backup = backupLine(health, words);
  const notices = keyNotices(health, words);
  return (
    <SettingsFrame
      tab="keys"
      action={notices.length === 0 ? <StatusDot tone="ok">Keys active</StatusDot> : undefined}
    >
      <Group
        title="Shortcuts"
        sub={keysHold(window.atlas.platform) ? "Click a key to change" : undefined}
      >
        <div className={BOX}>
          <KeyPicker
            key={`compose-${asked?.key === "compose" ? asked.at : 0}`}
            which="compose"
            listening={asked?.key === "compose"}
            choices={choices}
            onChoose={(next) => window.atlas.keys.choose(next)}
          >
            {COMPOSE_DOES}
          </KeyPicker>
          <KeyPicker
            key={`dictate-${asked?.key === "dictate" ? asked.at : 0}`}
            which="dictate"
            listening={asked?.key === "dictate"}
            choices={choices}
            keyName={key}
            onChoose={(next) => window.atlas.keys.choose(next)}
          >
            {DICTATE_DOES}
            {backup && ` ${backup}`}
          </KeyPicker>
        </div>
        {notices.map((notice) => (
          <KeyNoticeView key={notice.title} notice={notice} onChange={change} />
        ))}
      </Group>
      {window.atlas.platform === "darwin" && window.atlas.writing && (
        <WritingSettings writing={window.atlas.writing} />
      )}
      <MicrophoneSettings more={<SoundsRow />} />
      <BehaviorGroup />
    </SettingsFrame>
  );
}

function BehaviorGroup() {
  const recordings = useKeptSwitch("capsule-in-recordings", window.atlas.capsuleRecordings);
  const login = useKeptSwitch("open-at-login", window.atlas.openAtLogin);
  if (!recordings && !login) return null;
  return (
    <Group title="App behavior">
      <ul className={ROWS}>
        {recordings && (
          <Row
            anchor="capsule-in-recordings"
            title="Show capsule in recordings"
            sub="Visible in screen shares and screenshots"
          >
            <Switch
              on={recordings.on}
              label="Show the capsule in recordings"
              disabled={recordings.saving}
              onFlip={recordings.flip}
            />
          </Row>
        )}
        {login && (
          <Row
            anchor="open-at-login"
            title="Open Atlas at login"
            sub="Shortcuts work right after signing in"
          >
            <Switch
              on={login.on}
              label="Open Atlas at login"
              disabled={login.saving}
              onFlip={login.flip}
            />
          </Row>
        )}
      </ul>
    </Group>
  );
}

function KeyNoticeView({
  notice,
  onChange,
}: {
  notice: KeyNotice;
  onChange: (key: KeyName) => void;
}) {
  return (
    <section
      aria-label={notice.title}
      className="flex flex-wrap items-center gap-x-2 gap-y-1.5 px-1 text-meta text-ink-2"
    >
      <p className="m-0">
        <b className="font-medium text-ink">{notice.title}</b>
        {notice.fix?.kind !== "change" && ` ${notice.body}`}
      </p>
      {notice.fix && <FixKey fix={notice.fix} onChange={onChange} />}
    </section>
  );
}

async function applyFix(fix: KeyFix, onChange: (key: KeyName) => void) {
  if (fix.kind === "grant") await window.atlas.grants.openSettings(fix.grant);
  else if (fix.kind === "retry") await window.atlas.keys.retry();
  else if (fix.kind === "change") onChange(fix.key);
  else await window.atlas.keys.fixGlobeKey();
}

function FixKey({ fix, onChange }: { fix: KeyFix; onChange: (key: KeyName) => void }) {
  const [busy, setBusy] = useState(false);
  const press = async () => {
    setBusy(true);
    const done = await attempt(applyFix(fix, onChange));
    setBusy(false);
    if (!done.ok) throw done.error;
  };
  return (
    <Button variant="link" disabled={busy} onClick={() => void press()}>
      {fix.label}
    </Button>
  );
}
