// The open chat's work area pill: shows how Atlas filed the chat, lets the user move it, or opens
// that area's page directly.
import type { SessionListEntry } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { useNavigator } from "../../store/nav";
import { useChatStores } from "./chat-context";
import { isWorkArea, NO_AREA, WORK_AREA_META, WORK_AREA_ORDER } from "./work-area-options";

export function SessionAreaPicker({ session }: { session: SessionListEntry }) {
  const { sessions } = useChatStores();
  const navigator = useNavigator();
  const area = session.area ?? null;
  const meta = area ? WORK_AREA_META[area] : null;

  const pick = (value: string) => {
    const next = value === NO_AREA ? null : isWorkArea(value) ? value : null;
    if (next === area) return;
    sessions.setArea(session.id, next);
  };

  return (
    <div className="flex items-center">
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            data-session-area=""
            aria-label={meta ? `Work area: ${meta.label}` : "Work area"}
            className="-ml-2"
          >
            <Icon name={meta ? meta.icon : "work"} size="xs" />
            <span>{meta ? meta.label : "Add to Work"}</span>
            <Icon name="down" size="xs" className="text-ink-3" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" aria-label="Work area">
          <div className="px-2.5 pt-1 pb-0.5 text-faint text-ink-3 select-none">Work area</div>
          <DropdownMenuRadioGroup value={area ?? NO_AREA} onValueChange={pick}>
            <DropdownMenuRadioItem value={NO_AREA}>No area</DropdownMenuRadioItem>
            {WORK_AREA_ORDER.map((id) => (
              <DropdownMenuRadioItem key={id} value={id} mark={WORK_AREA_META[id].icon}>
                {WORK_AREA_META[id].label}
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
          {area && meta && (
            <>
              <DropdownMenuSeparator />
              <DropdownMenuItem onSelect={() => navigator.go(area)}>
                <Icon name="right" size="s" />
                {`Open ${meta.label}`}
              </DropdownMenuItem>
            </>
          )}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}
