// The page of every drawn area (FIX-SPEC-R6 S2, REDESIGN-R6 3.4): reached by the rail's `More`
// row, which is drawn only once a sixth area is drawn. Offered by no door today (R158).
import { Icon } from "../../components/icon";
import { Page } from "../../components/page";
import { useNavigator } from "../../store/nav";
import { type Area, DRAWN, MORE_ROW } from "./areas";

export function MorePage({ areas = DRAWN }: { areas?: readonly Area[] }) {
  const navigator = useNavigator();
  return (
    <Page title={MORE_ROW.label} measure="read">
      <ul className="m-0 flex list-none flex-col p-0">
        {areas.map((area) => (
          <li key={area.id}>
            <button
              data-raw="row"
              type="button"
              className="flex h-[54px] w-full items-center gap-3 rounded-[10px] px-3 text-left text-body text-ink hover:bg-paper-3"
              onClick={() => navigator.go(area.id)}
            >
              <Icon name={area.icon} />
              <span className="min-w-0 flex-1 truncate">{area.label}</span>
            </button>
          </li>
        ))}
      </ul>
    </Page>
  );
}
