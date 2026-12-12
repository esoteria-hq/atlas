import { useCallback, useState } from "react";
import { View, Pressable, AppState } from "react-native";
import { useFocusEffect } from "expo-router";
import {
  Play,
  Pause,
  Square,
  X,
  ChevronUp,
  ChevronDown,
} from "lucide-react-native";
import { useAtlas } from "../runtime";
import { Card, IconButton, Label } from "../ui";
import { useColors } from "../theme";
import { memoPlayer, initialMemo } from "./memo-player";
import { memoClip } from "./memo-clip";
import { Reading } from "../reading";

const time = (n: number) =>
  Number.isFinite(n)
    ? Math.floor(n / 60) + ":" + String(Math.floor(n % 60)).padStart(2, "0")
    : "–:––";
const labels = {
  idle: "Play voice memo",
  preparing: "Cancel playback",
  playing: "Pause voice memo",
  paused: "Resume voice memo",
};

export function Memo({
  id,
  call,
  content,
}: {
  id: string;
  call: string;
  content: string;
}) {
  const { engine, online } = useAtlas();
  const c = useColors();
  const [state, set] = useState(initialMemo);
  const [expanded, show] = useState(true);
  const [width, measure] = useState(0);
  const [player] = useState(() => {
    const params = { session_id: id, tool_call_id: call };
    return memoPlayer(
      {
        segments: () => engine.request("voice_memo.segments", params),
        audio: (segment) =>
          engine.request("voice_memo.audio", { ...params, segment }),
        clip: memoClip,
      },
      set,
    );
  });
  useFocusEffect(
    useCallback(() => {
      const listener = AppState.addEventListener("change", (status) => {
        if (status !== "active") player.stop();
      });
      return () => {
        listener.remove();
        player.stop();
      };
    }, [player]),
  );
  const { phase, position, duration, segment, count } = state;
  const active = phase === "playing" || phase === "paused";
  const disabled = !online && phase === "idle";
  const Control =
    phase === "playing" ? Pause : phase === "preparing" ? X : Play;
  const fraction =
    duration > 0 && Number.isFinite(position)
      ? Math.max(0, Math.min(position / duration, 1))
      : 0;
  const elapsed = time(position) + " / " + time(duration);
  return (
    <Card style={{ gap: 6 }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={labels[phase]}
          disabled={disabled}
          onPress={player.toggle}
          style={({ pressed }) => ({
            width: 46,
            height: 46,
            alignItems: "center",
            justifyContent: "center",
            backgroundColor: c.ink,
            borderRadius: 24,
            opacity: disabled ? 0.45 : pressed ? 0.7 : 1,
          })}
        >
          <Control
            size={19}
            color={c.bg}
            fill={Control === X ? "none" : c.bg}
          />
        </Pressable>
        <View style={{ flex: 1, gap: 3 }}>
          <Label strong>Voice memo</Label>
          <Label size={14} tone="muted">
            {phase === "preparing"
              ? "Preparing audio…"
              : active
                ? (count > 1
                    ? "Part " + (segment + 1) + " of " + count + " · "
                    : "") + elapsed
                : disabled
                  ? "Connect to play"
                  : "Tap to play"}
          </Label>
        </View>
        {active && (
          <IconButton
            label="Stop voice memo"
            icon={Square}
            onPress={() => player.stop()}
          />
        )}
      </View>
      {active && (
        <Pressable
          accessibilityRole="adjustable"
          accessibilityLabel="Voice memo position"
          accessibilityValue={{
            min: 0,
            max: 100,
            now: Math.round(fraction * 100),
            text: elapsed,
          }}
          accessibilityActions={[{ name: "increment" }, { name: "decrement" }]}
          onAccessibilityAction={(e) => {
            if (duration > 0)
              player.seek(
                fraction +
                  (e.nativeEvent.actionName === "increment" ? 10 : -10) /
                    duration,
              );
          }}
          onLayout={(e) => measure(e.nativeEvent.layout.width)}
          onPress={(e) => {
            const point = e.nativeEvent;
            const x =
              "offsetX" in point && typeof point.offsetX === "number"
                ? point.offsetX
                : point.locationX;
            if (width > 0) player.seek(x / width);
          }}
          style={{ height: 44, justifyContent: "center" }}
        >
          <View
            pointerEvents="none"
            style={{ height: 4, backgroundColor: c.line, borderRadius: 4 }}
          >
            <View
              style={{
                width: `${fraction * 100}%`,
                height: 4,
                backgroundColor: c.ink,
                borderRadius: 4,
              }}
            />
          </View>
        </Pressable>
      )}
      {state.problem && (
        <Label accessibilityLiveRegion="polite" tone="error" size={14}>
          {state.problem}
        </Label>
      )}
      {state.truncated && (
        <Label tone="muted" size={14}>
          This memo is too long to play in full. Read the rest below.
        </Label>
      )}
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded }}
        accessibilityLabel={expanded ? "Hide transcript" : "Show transcript"}
        onPress={() => show(!expanded)}
        style={{
          flexDirection: "row",
          alignItems: "center",
          minHeight: 44,
          justifyContent: "space-between",
        }}
      >
        <Label size={14} strong tone="secondary">
          Transcript
        </Label>
        {expanded ? (
          <ChevronUp color={c.muted} size={17} />
        ) : (
          <ChevronDown color={c.muted} size={17} />
        )}
      </Pressable>
      {expanded && <Reading text={content} />}
    </Card>
  );
}
