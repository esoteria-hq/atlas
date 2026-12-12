import { stopMemo } from "../chat/memo-player";
import { useEffect, useRef, useState } from "react";
import { AppState, Platform, Switch } from "react-native";
import { Stack, router } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Mic, Pause, Square, Upload } from "lucide-react-native";
import { File } from "expo-file-system";
import { CryptoDigestAlgorithm, digest, randomUUID } from "expo-crypto";
import {
  RecordingPresets,
  requestRecordingPermissionsAsync,
  setAudioModeAsync,
  useAudioRecorder,
  useAudioRecorderState,
} from "expo-audio";
import { useAtlas } from "../runtime";
import { Button, Card, Capsule, Field, Label, Page, Problem, Row } from "../ui";
import { elapsed } from "./transcript";
import { upload } from "./upload";
import { meetingName } from "./time";

type Take = {
  recording_id: string;
  title: string;
  started_at: string;
  ended_at: string;
  meeting_id?: string;
  uri: string;
};
const key = "recording.pending";
function pending(saved: string | null): Take | null {
  if (!saved) return null;
  try {
    const t = JSON.parse(saved);
    return t?.uri?.startsWith("file://") && typeof t.recording_id === "string"
      ? t
      : null;
  } catch {
    return null;
  }
}

export function Recorder({ id }: { id?: string }) {
  const { engine, cache, profile, online } = useAtlas();
  const queries = useQueryClient();
  const [take, save] = useState(() => pending(cache.get(key)));
  const [name, type] = useState("");
  const [consent, agree] = useState(false);
  const [started, begin] = useState("");
  const recording = useRef(false);
  const [discard, confirm] = useState(false);
  const mic = useAudioRecorder({
    ...RecordingPresets.HIGH_QUALITY,
    numberOfChannels: 1,
  });
  const status = useAudioRecorderState(mic);
  const event = useQuery({
    queryKey: ["calendar", "meeting", id],
    enabled: online && !!id && !take,
    queryFn: () => engine.request("meeting.get", { meeting_id: id! }),
  });
  const title = event.data?.meeting
    ? meetingName(event.data.meeting)
    : name.trim();
  useEffect(() => {
    const app = AppState.addEventListener("change", (state) => {
      // Explicit pause also cancels Expo's automatic resume after a system pause.
      if (state !== "active" && recording.current) mic.pause();
    });
    return () => {
      app.remove();
      void setAudioModeAsync({ allowsRecording: false }).catch(() => {});
    };
  }, [mic]);
  const control = useMutation({
    mutationFn: async (
      action: "start" | "stop" | "pause" | "save" | "discard",
    ) => {
      if (action === "start") {
        if (!consent || !title)
          throw new Error("Check that everyone agrees before recording.");
        stopMemo();
        if (!(await requestRecordingPermissionsAsync()).granted)
          throw new Error("Allow microphone access in Settings to record.");
        await setAudioModeAsync({
          allowsRecording: true,
          playsInSilentMode: true,
        });
        await mic.prepareToRecordAsync();
        if (AppState.currentState !== "active")
          throw new Error("Return to Atlas before recording.");
        mic.record();
        recording.current = true;
        begin(new Date().toISOString());
      } else if (action === "pause") {
        if (mic.isRecording) mic.pause();
        else mic.record();
      } else if (action === "stop") {
        await mic.stop();
        recording.current = false;
        if (!mic.uri)
          throw new Error("No audio was saved. Check your microphone.");
        const recorded = {
          recording_id: randomUUID(),
          title: title.slice(0, 300),
          meeting_id: id,
          uri: mic.uri,
          started_at: started,
          ended_at: new Date().toISOString(),
        };
        cache.set(key, JSON.stringify(recorded));
        save(recorded);
        begin("");
        await setAudioModeAsync({ allowsRecording: false });
      } else if (take) {
        const { uri, ...metadata } = take;
        const file = new File(uri);
        let destination: string | undefined;
        if (action === "save") {
          if (!file.exists)
            throw new Error("This recording is no longer on the phone.");
          const bytes = new Uint8Array(await file.arrayBuffer());
          const hash = await digest(CryptoDigestAlgorithm.SHA256, bytes);
          const sha256 = Array.from(new Uint8Array(hash), (b) =>
            b.toString(16).padStart(2, "0"),
          ).join("");
          destination = await upload(
            profile,
            { ...metadata, sha256 },
            bytes,
            async (params) =>
              (await engine.request("recording.register", params)).recording
                .meeting_id,
          );
        }
        if (file.exists) file.delete();
        cache.set(key, null);
        save(null);
        if (destination) {
          void queries.invalidateQueries({ queryKey: ["calendar"] });
          router.replace({ pathname: "/meeting", params: { id: destination } });
        } else router.back();
      }
    },
  });
  const busy = control.isPending;
  return (
    <Page
      title={started ? "Recording" : "Record a meeting"}
      back={!started && !busy}
    >
      <Stack.Screen options={{ gestureEnabled: !started && !busy }} />
      <Problem error={control.error || event.error} />
      {take ? (
        <Card>
          <Label strong>{take.title}</Label>
          <Label tone="muted">
            Audio is on this iPhone. Save it to your Atlas to start
            transcription.
          </Label>
          <Button
            primary
            title="Save to Atlas"
            icon={Upload}
            busy={busy}
            disabled={!online}
            onPress={() => control.mutate("save")}
          />
          {discard ? (
            <>
              <Label>Delete this recording from your phone?</Label>
              <Button
                title="Delete recording"
                destructive
                disabled={busy}
                onPress={() => control.mutate("discard")}
              />
              <Button title="Keep recording" onPress={() => confirm(false)} />
            </>
          ) : (
            <Button
              title="Discard"
              disabled={busy}
              onPress={() => confirm(true)}
            />
          )}
        </Card>
      ) : started ? (
        <>
          <Capsule
            title={
              (status.isRecording ? "Recording · " : "Paused · ") +
              elapsed(status.durationMillis / 1000)
            }
          />
          <Label strong size={22}>
            {title}
          </Label>
          <Label tone="secondary">
            Keep Atlas open. Going to the background pauses recording.
          </Label>
          <Button
            title={status.isRecording ? "Pause" : "Resume"}
            icon={status.isRecording ? Pause : Mic}
            disabled={busy}
            onPress={() => control.mutate("pause")}
          />
          <Button
            title="Finish recording"
            primary
            icon={Square}
            busy={busy}
            onPress={() => control.mutate("stop")}
          />
        </>
      ) : (
        <>
          {id ? (
            <Label strong size={22}>
              {title || "Loading meeting…"}
            </Label>
          ) : (
            <Field
              accessibilityLabel="Meeting name"
              placeholder="Meeting name"
              value={name}
              onChangeText={type}
              maxLength={300}
            />
          )}
          <Card>
            <Label strong>Does everyone agree?</Label>
            <Label tone="secondary">
              This records sound near the iPhone microphone. It can’t capture
              audio playing inside another app. Ask everyone before recording or
              sharing audio with Atlas.
            </Label>
            <Row
              title="Everyone agrees"
              end={
                <Switch
                  accessibilityLabel="Everyone agrees"
                  value={consent}
                  onValueChange={agree}
                />
              }
            />
          </Card>
          {Platform.OS !== "ios" && (
            <Label tone="muted">Open the iPhone app to record.</Label>
          )}
          <Button
            title="Start recording"
            primary
            icon={Mic}
            busy={busy}
            disabled={!consent || !title || Platform.OS !== "ios"}
            onPress={() => control.mutate("start")}
          />
        </>
      )}
    </Page>
  );
}
