// Durable decisions, progress and controls for the meeting's retained conversation.
import { useEffect } from "react";
import { useScreenStore } from "../../store/screen";
import { ScreenPane } from "../screen";
import "../screen/screen.css";
import { useQuery } from "@tanstack/react-query";
import { useEngine } from "../../api/engine-context";
import { DurableTaskPanel } from "../session";

export function MeetingTaskProgress({ meetingId }: { meetingId: string }) {
  const engine = useEngine();
  const screen = useScreenStore();
  const history = useQuery({
    queryKey: ["meeting-task", meetingId],
    queryFn: () => engine.request("meeting.history", { meeting_id: meetingId }),
    refetchInterval: 1000,
  });
  const sessionId = history.data?.session_id ?? null;
  useEffect(() => {
    screen.follow(sessionId);
    return () => screen.follow(null);
  }, [screen, sessionId]);
  if (history.isError)
    return (
      <p id="meeting-task" role="status">
        Task progress could not be read. Reconnecting will try again.
      </p>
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
