// Settings › Voice and keys, in groups: Keys, Sound, Capsule and Startup.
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
import { SettingsFrame } from "./SettingsPage";
import { OpenAtLoginGroup } from "./OpenAtLoginGroup";
import { SoundsRow } from "./SoundsRow";
import { SpeechSettingsGroup } from "./SpeechSettingsGroup";
import { CapsuleRecordingsGroup } from "./CapsuleRecordingsGroup";
import { BOX, Group } from "./settings-parts";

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
  const here = window.atlas.platform === "darwin" ? "your Mac" : "this computer";
  return (
    <SettingsFrame tab="keys">
      <Group
        title="Keys"
        sub={`${keysHold(window.atlas.platform) ? "Hold or tap" : "Tap"} one anywhere on ${here}`}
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
        {keyNotices(health, words).map((notice) => (
          <KeyNoticeView key={notice.title} notice={notice} onChange={change} />
        ))}
      </Group>
      <MicrophoneSettings more={<SoundsRow />} />
      <SpeechSettingsGroup />
      <CapsuleRecordingsGroup />
      <OpenAtLoginGroup />
    </SettingsFrame>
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
