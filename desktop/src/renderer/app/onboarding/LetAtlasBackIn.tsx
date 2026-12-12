// Let Atlas back in: a takeover for the permissions macOS took away since they were allowed.
import { useQuery } from "@tanstack/react-query";
import type { GrantKey } from "../../../preload/bridge";
import { isCoachGrantKey } from "../../../preload/permission-coach";
import { TakeoverFoot, TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { asksOnlyTheMic } from "../../lib/platform";
import { useNavigator } from "../../store/nav";
import { useScreenMeta } from "../shell/screen-meta";
import { GrantRows, useGrantChecklist } from "./GrantChecklist";
import { ALL_SET, allAllowed, lostLead, lostRows, shownRows, switchStillOff } from "./grant-rows";

export function LetAtlasBackIn() {
  useScreenMeta({ crumbs: [["Permissions"]] });
  const navigator = useNavigator();
  const lost: readonly GrantKey[] | undefined = useQuery({
    queryKey: ["grants-lost"],
    queryFn: () => window.atlas.grants.lost().catch((): GrantKey[] => []),
    staleTime: Infinity,
    gcTime: 0,
  }).data;
  const checklist = useGrantChecklist();
  const rows = shownRows(lostRows(asksOnlyTheMic(), lost ?? []), checklist.states);
  const done = allAllowed(rows, checklist.states);
  const switchOff = switchStillOff(rows, checklist.states);
  const pendingSwitches = rows
    .map((row) => row.key)
    .filter((key) => isCoachGrantKey(key) && checklist.states?.[key] !== "granted");
  return (
    <TakeoverFrame
      foot={
        <TakeoverFoot
          next={() => {
            if (!done) void window.atlas.grants.letLostGo().catch(() => undefined);
            navigator.go("home");
          }}
          nextLabel={done ? "Done" : "Not now"}
        />
      }
    >
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <h1 className="m-0 font-display text-page font-normal">Let Atlas back in.</h1>
          {lost && <p className="m-0 text-body text-ink-2">{lostLead(lost.length)}</p>}
        </div>
        {!asksOnlyTheMic() && pendingSwitches.length > 1 && (
          <Button
            size="sm"
            variant="primary"
            disabled={checklist.asking !== null}
            onClick={() => void checklist.guideAll(pendingSwitches)}
          >
            Turn all back on
          </Button>
        )}
      </div>
      {lost && <GrantRows rows={rows} checklist={checklist} />}
      {lost && (done || switchOff) && (
        <p className="m-0 text-faint text-ink-3">
          {done
            ? ALL_SET
            : "The switches are in System Settings: turn one on, then come back here."}
        </p>
      )}
    </TakeoverFrame>
  );
}
