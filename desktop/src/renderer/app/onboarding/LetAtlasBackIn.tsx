// Let Atlas back in (old Atlas apps/desktop/src/renderer/views/atlas/GrantsScreen.tsx): a takeover
// for the permissions macOS took away since they were allowed, usually in an update. The same
// checklist as onboarding, only the lost ones; Not now (Done once all are back) goes Home.
import { useQuery } from "@tanstack/react-query";
import type { GrantKey } from "../../../preload/bridge";
import { TakeoverFoot, TakeoverFrame } from "../../components/takeover";
import { asksOnlyTheMic } from "../../lib/platform";
import { useNavigator } from "../../store/nav";
import { useScreenMeta } from "../shell/screen-meta";
import { GrantRows, useGrantChecklist } from "./GrantChecklist";
import { ALL_SET, allAllowed, lostLead, lostRows, shownRows, switchStillOff } from "./grant-rows";

export function LetAtlasBackIn() {
  useScreenMeta({ crumbs: [["Permissions"]] });
  const navigator = useNavigator();
  // Read once as the takeover opens: never again while it shows (staleTime), so a row the user
  // turns back on stays, ticked; and afresh each visit (gcTime), never the last visit's rows.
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
  return (
    <TakeoverFrame
      foot={
        <TakeoverFoot
          next={() => {
            // Not now lets the ones still off go; until then each stays here, launch after launch.
            if (!done) void window.atlas.grants.letLostGo().catch(() => undefined);
            navigator.go("home");
          }}
          nextLabel={done ? "Done" : "Not now"}
        />
      }
    >
      <div className="flex flex-col gap-2">
        <h1 className="m-0 font-display text-page font-normal">Let Atlas back in.</h1>
        {lost && <p className="m-0 text-body text-ink-2">{lostLead(lost.length)}</p>}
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
