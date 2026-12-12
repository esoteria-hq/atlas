import { stopMemo } from "./chat/memo-player";
import { useCallback, useRef, useState } from "react";
import { useFocusEffect } from "expo-router";
import {
  ActivityIndicator,
  Alert,
  AppState,
  Platform,
  Pressable,
  View,
} from "react-native";
import {
  requestRecordingPermissionsAsync,
  useAudioStream,
  setAudioModeAsync,
} from "expo-audio";
import { randomUUID } from "expo-crypto";
import { Mic, Check, X } from "lucide-react-native";
import { clientProtocols } from "../../desktop/src/shared/client-version";
import { listen } from "./voice";
import { useAtlas } from "./runtime";
import { IconButton } from "./ui";
import { Orb } from "./brand";
import { useColors } from "./theme";

export function Dictate({ onText }: { onText: (text: string) => void }) {
  const { profile, online } = useAtlas();
  const c = useColors();
  const [mode, show] = useState<"idle" | "opening" | "listening" | "waiting">(
    "idle",
  );
  const take = useRef<ReturnType<typeof listen> | null>(null);
  const generation = useRef(0);
  const { stream } = useAudioStream({
    sampleRate: 16000,
    channels: 1,
    encoding: "int16",
    onBuffer: ({ data }) => take.current?.audio(data),
  });
  function stop() {
    if (stream?.isStreaming) stream.stop();
    if (stream)
      void setAudioModeAsync({ allowsRecording: false }).catch(() => {});
  }
  function cancel() {
    ++generation.current;
    if (take.current) {
      take.current.cancel();
      take.current = null;
      stop();
    }
    show("idle");
  }
  useFocusEffect(
    useCallback(() => {
      const app = AppState.addEventListener("change", (state) => {
        if (state === "background") cancel();
      });
      return () => {
        app.remove();
        cancel();
      };
    }, [stream]),
  );
  async function begin() {
    if (Platform.OS !== "ios" || !stream) {
      Alert.alert(
        "Open Atlas on iPhone",
        "Microphone streaming is available in the iPhone app.",
      );
      return;
    }
    stopMemo();
    const current = ++generation.current;
    show("opening");
    function fail(reason: string) {
      if (current !== generation.current) return;
      cancel();
      Alert.alert("Dictation stopped", reason);
    }
    try {
      const permission = await requestRecordingPermissionsAsync();
      if (current !== generation.current) return;
      if (!permission.granted)
        return fail("Allow Atlas to use the microphone in iPhone Settings.");
      const url = profile.serverUrl.replace(/^http/, "ws") + "/voice/compose";
      const socket = new WebSocket(url, clientProtocols(profile.token));
      take.current = listen(socket, randomUUID(), {
        ready: async () => {
          try {
            await setAudioModeAsync({
              allowsRecording: true,
              playsInSilentMode: true,
            });
            if (current !== generation.current) return stop();
            await stream.start();
            if (current !== generation.current) return stop();
            show("listening");
          } catch {
            fail("Check your microphone and try again.");
          }
        },
        text: (value) => {
          if (current === generation.current) {
            cancel();
            onText(value);
          }
        },
        fail,
      });
    } catch {
      fail("Check your microphone and connection.");
    }
  }
  if (mode === "idle")
    return (
      <Pressable
        disabled={!online}
        accessibilityLabel="Dictate message"
        accessibilityRole="button"
        onPress={begin}
        style={{
          width: 44,
          height: 44,
          backgroundColor: c.ink,
          borderRadius: 24,
          justifyContent: "center",
          alignItems: "center",
          opacity: online ? 1 : 0.5,
        }}
      >
        <Mic color={c.bg} size={19} />
      </Pressable>
    );
  return (
    <View style={{ flexDirection: "row", alignItems: "center" }}>
      <IconButton label="Cancel dictation" icon={X} onPress={cancel} />
      {mode === "listening" ? (
        <>
          <Orb state="listening" />
          <IconButton
            label="Finish dictation"
            icon={Check}
            onPress={() => {
              stop();
              show("waiting");
              take.current?.finish();
            }}
          />
        </>
      ) : (
        <ActivityIndicator color={c.ink} />
      )}
    </View>
  );
}
