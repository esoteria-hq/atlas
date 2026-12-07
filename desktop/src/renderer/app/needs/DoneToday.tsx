// The foot of Needs you: what Atlas finished today, in one line, and the way to What Atlas did.
import { useTodayActivity } from "../../api/today-activity";
import { useNavigator } from "../../store/nav";

export function DoneToday() {
  const navigator = useNavigator();
  const done = useTodayActivity().acted.length;
  return (
    <footer className="flex items-baseline gap-2 border-t border-hair-2 pt-3 text-meta text-ink-3">
      {done > 0 && (
        <span>
          Done today: <span className="tabular-nums">{done}</span> ·
        </span>
      )}
      <button
        type="button"
        onClick={() => navigator.go("trail")}
        className="text-ink-2 underline decoration-hair-2 underline-offset-[3px] hover:text-ink"
      >
        See all in What Atlas did
      </button>
    </footer>
  );
}
