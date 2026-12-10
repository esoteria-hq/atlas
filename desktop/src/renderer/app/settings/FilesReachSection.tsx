// Settings › Auto-review › Files on your computer: opt-in whole-disk chat file reach on
// self-hosted Windows and Linux engines.
import { useFilesReach, useSetFilesReach } from "../../api/files-reach";
import { toast } from "../../components/toast";
import { Switch } from "../../components/ui/switch";
import { useOffline } from "../../store/reach";
import { Group, notSaved, OffNote, Row, ROWS, useOneChange } from "./settings-parts";

const WHOLE_DISK_LABEL = "Reach files anywhere on disk in chat";

export function FilesReachSection() {
  const read = useFilesReach();
  const setReach = useSetFilesReach();
  const offline = useOffline();
  const { one, locked } = useOneChange();
  if (!read.data?.available) return null;
  const computer = read.data.computer ?? "computer";
  const flip = async (wholeDisk: boolean) => {
    const saved = await one(setReach(wholeDisk));
    if (!saved.ok) toast(notSaved(saved.error));
  };
  return (
    <Group title={`Files on your ${computer}`} anchor="files-reach">
      <ul className={ROWS}>
        <Row
          anchor="files-whole-disk"
          title={WHOLE_DISK_LABEL}
          sub="Let user-initiated chat search, list and read outside Desktop, Documents and Downloads. Background runs stay in your enabled folders, and keys and sign-ins stay off-limits."
        >
          <Switch
            on={read.data.whole_disk}
            label={WHOLE_DISK_LABEL}
            disabled={locked}
            onFlip={() => void flip(!read.data.whole_disk)}
          />
        </Row>
      </ul>
      {offline && <OffNote waits="Changing file reach waits" />}
    </Group>
  );
}
