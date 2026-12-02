// Voice and keys' Capsule group: Show the capsule in recordings (Akash's D4), off by default, the
// user's to turn on for a demo or a tester's video (`window.atlas.capsuleRecordings`,
// main/capsule-recordings.ts). It hides at the website, which has no capsule.
import { Switch } from "../../components/ui/switch";
import { Group, Row, ROWS, useKeptSwitch } from "./settings-parts";

const TITLE = "Show the capsule in recordings";

export function CapsuleRecordingsGroup() {
  const recordings = useKeptSwitch("capsule-in-recordings", window.atlas.capsuleRecordings);
  if (!recordings) return null;
  return (
    <Group title="Capsule">
      <ul className={ROWS}>
        <Row
          anchor="capsule-in-recordings"
          title={TITLE}
          sub="Lets screen recordings and screenshots show the capsule. It then shows in screen shares too, with the words it heard."
        >
          <Switch
            on={recordings.on}
            label={TITLE}
            disabled={recordings.saving}
            onFlip={recordings.flip}
          />
        </Row>
      </ul>
    </Group>
  );
}
