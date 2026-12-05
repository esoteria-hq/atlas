// An app shown as itself: its mark, its name and what Atlas found there; it opens Connectors on it.
import type { Connector } from "../../../api/connectors";
import { Icon } from "../../../components/icon";
import { statusOf } from "../../connectors";
import { CONNECT } from "../work-words";
import { AppMark } from "./AppMark";
import { READS_THIS } from "./board-words";
import { BoardTile, FaceFace } from "./Tile";

export function AppTile({
  app,
  offline,
  now,
  onOpen,
}: {
  app: Connector;
  offline: boolean;
  now: number;
  onOpen: () => void;
}) {
  const connected = app.status === "on" || app.status === "need";
  const invite = app.why || app.what;
  if (!connected)
    return (
      <BoardTile
        tile="connect"
        face
        id={app.id}
        label={app.name}
        description={[CONNECT, invite].filter(Boolean).join(". ")}
        caption={invite}
        onOpen={onOpen}
      >
        <FaceFace
          side
          mark={<AppMark c={app} />}
          name={app.name}
          line={invite}
          footLeft={<span className="font-medium text-ink">{CONNECT}</span>}
        />
      </BoardTile>
    );
  const state = statusOf(app, offline, new Date(now));
  const stopped = app.status === "need";
  const line = app.found || app.reads || null;
  return (
    <BoardTile
      tile="app"
      face
      id={app.id}
      label={app.name}
      description={[line, state, READS_THIS].filter(Boolean).join(", ")}
      caption={READS_THIS}
      onOpen={onOpen}
    >
      <FaceFace
        side
        mark={<AppMark c={app} />}
        name={app.name}
        line={line}
        footLeft={
          <span className="inline-flex items-center gap-1.5">
            {stopped && <Icon name="pause" size="xs" className="size-2.5 text-ink" />}
            <span className={stopped ? "text-ink" : undefined}>{state}</span>
          </span>
        }
      />
    </BoardTile>
  );
}
