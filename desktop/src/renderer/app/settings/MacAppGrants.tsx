// Settings › Auto-review › Apps on your Mac: the apps the user pressed Always allow for on an app
// permission card ("Let Atlas use Numbers on your Mac?"), which Atlas uses without asking, each
// with Remove, after which Atlas asks again the next time a request uses it
// (`api/mac-app-grants.ts`). Auto Review still checks each change Atlas makes in them. The engine
// names whose apps they are: a Mac's, a PC's where a Windows app is the user's, or the computer's
// where both are; with neither (Linux) there are none, and no group.
import { useState } from "react";
import { useMacAppGrants, useRemoveMacAppGrant } from "../../api/mac-app-grants";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { Group, NotReady, OffNote, Row, ROWS, VALUE } from "./settings-parts";

export function MacAppGrantsSection() {
  const read = useMacAppGrants();
  const remove = useRemoveMacAppGrant();
  const offline = useOffline();
  const [removing, setRemoving] = useState<string | null>(null);
  const press = async (bundleId: string, app: string) => {
    setRemoving(bundleId);
    const removed = await attempt(remove(bundleId));
    if (!removed.ok) toast(`Atlas couldn't remove ${app}. It still uses it without asking.`);
    setRemoving(null);
  };
  const computer = read.data?.computer;
  if (read.data ? !computer : !read.isError) return null;
  return (
    <Group title={computer ? `Apps on your ${computer}` : "Apps"} anchor="mac-apps">
      {!read.data ? (
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      ) : read.data.apps.length === 0 ? (
        <ul className={ROWS}>
          <Row title="Always allowed">
            <span className={VALUE}>None yet</span>
          </Row>
        </ul>
      ) : (
        <ul className={ROWS} aria-label="Always allowed">
          {read.data.apps.map(({ bundle_id: bundleId, app }) => (
            <Row key={bundleId} title={app} sub="Always allowed">
              <Button
                size="sm"
                variant="quiet"
                aria-label={`Remove ${app}`}
                disabled={offline || removing !== null}
                onClick={() => void press(bundleId, app)}
              >
                Remove
              </Button>
            </Row>
          ))}
        </ul>
      )}
      {offline && read.data && <OffNote waits="Removing an app waits" />}
    </Group>
  );
}
