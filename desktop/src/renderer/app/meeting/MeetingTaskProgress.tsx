// Durable decisions, progress and controls for the meeting's retained conversation.
import { useEffect } from "react";
import { useScreenStore } from "../../store/screen";
import { ScreenPane } from "../screen";
import "../screen/screen.css";
import { useQuery } from "@tanstack/react-query";
import { useEngine } from "../../api/engine-context";
import { ReadFailed } from "../../components/page";
import { DurableTaskPanel } from "../session";

export function MeetingTaskProgress({ meetingId }: { meetingId: string }) {
  const engine = useEngine();
  const screen = useScreenStore();
  const history = useQuery({
    queryKey: ["meeting-task", meetingId],
    queryFn: () => engine.request("meeting.history", { meeting_id: meetingId }),
    refetchInterval: (query) =>
      query.state.status === "error" || query.state.data?.session_id ? false : 5_000,
  });
  const sessionId = history.data?.session_id ?? null;
  useEffect(() => {
    screen.follow(sessionId);
    return () => screen.follow(null);
  }, [screen, sessionId]);
  if (history.isError)
    return (
      <div id="meeting-task">
        <ReadFailed
          what="the meeting's task progress"
          onRetry={() => void history.refetch()}
          busy={history.isFetching}
        />
      </div>
    );
  return (
    <div
      id="meeting-task"
      className="relative flex scroll-mt-4 flex-col gap-4 [&>.screen-pane]:min-h-[480px] [&>.screen-pane]:w-full [&>.screen-pane]:min-w-0"
    >
      <DurableTaskPanel sessionId={sessionId} showResult />
      <ScreenPane engine={engine} screen={screen} />
    </div>
  );
}
