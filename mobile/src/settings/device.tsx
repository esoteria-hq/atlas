import Constants from "expo-constants";
import { useEffect } from "react";
import { AppState, Linking, Platform, Switch } from "react-native";
import { Camera } from "expo-camera";
import {
  getRecordingPermissionsAsync,
  requestRecordingPermissionsAsync,
} from "expo-audio";
import { router } from "expo-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Bell,
  Camera as Lens,
  Images,
  Mic,
  Monitor,
  AudioLines,
  CheckCircle,
  Cloud,
  Eye,
  RefreshCw,
  Server,
  Smartphone,
} from "lucide-react-native";
import { DESKTOP_VERSION } from "../../../desktop/src/shared/client-version";
import { inspectServer } from "../connection";
import { useAtlas } from "../runtime";
import { Button, Card, Label, Problem, Row, Section } from "../ui";
import { useIdentity } from "./general";
import { accessFor } from "./device-access";
import { useDictation } from "./dictation";

const grants = {
  Camera: {
    icon: Lens,
    purpose: "Scan codes and take photos",
    read: Camera.getCameraPermissionsAsync,
    request: Camera.requestCameraPermissionsAsync,
  },
  Microphone: {
    icon: Mic,
    purpose: "Dictate messages and record meetings",
    read: getRecordingPermissionsAsync,
    request: requestRecordingPermissionsAsync,
  },
};

function Access({ name }: { name: keyof typeof grants }) {
  const { icon, purpose, read, request } = grants[name];
  const status = useQuery({
    queryKey: ["local", "permissions", name],
    queryFn: async () => accessFor(Platform.OS === "ios" ? await read() : null),
  });
  const { refetch } = status;
  useEffect(() => {
    const listener = AppState.addEventListener("change", (state) => {
      if (state === "active") void refetch();
    });
    return () => listener.remove();
  }, [refetch]);
  const ask = useMutation({
    mutationFn: async () => {
      if (status.data === "settings") await Linking.openSettings();
      else if (status.data === "ask") await request();
      await refetch();
    },
  });
  const action = status.data === "ask" || status.data === "settings";
  const label = {
    allowed: "Allowed",
    ask: "Allow",
    settings: "Open Settings",
    unavailable: "On iPhone",
  };
  return (
    <>
      <Row
        icon={icon}
        title={name}
        detail={purpose}
        end={
          <Label strong={action} size={14} tone={action ? "ink" : "muted"}>
            {status.data ? label[status.data] : "…"}
          </Label>
        }
        onPress={action && !ask.isPending ? () => ask.mutate() : undefined}
      />
      <Problem error={status.error ?? ask.error} retry={() => void refetch()} />
    </>
  );
}

export function Permissions() {
  const identity = useIdentity();
  return (
    <>
      <Section title="This iPhone">
        <Card style={{ paddingVertical: 4, gap: 0 }}>
          <Access name="Camera" />
          <Access name="Microphone" />
          <Row
            icon={Images}
            title="Photos"
            detail="Only the pictures you choose"
          />
          <Row
            icon={Bell}
            title="Notifications"
            detail="Meeting reminders"
            onPress={() => router.push("/notifications")}
          />
        </Card>
      </Section>
      <Section title="On your computer">
        <Card>
          <Label>
            Manage screen access and choose which apps Atlas can see in Atlas
            settings on each computer.
          </Label>
          {identity.data?.devices.map((device) => (
            <Row
              key={device.id}
              icon={Monitor}
              title={device.name}
              detail={
                { macos: "macOS", linux: "Linux", windows: "Windows" }[
                  device.platform
                ]
              }
            />
          ))}
          <Problem
            error={identity.error}
            retry={() => void identity.refetch()}
          />
        </Card>
      </Section>
    </>
  );
}

export function Voice() {
  const { visible, change } = useDictation();
  return (
    <>
      <Card>
        <Row
          icon={Eye}
          title="Show microphone"
          detail="Dictate messages on this iPhone"
          end={
            <Switch
              accessibilityLabel="Show microphone"
              value={visible}
              onValueChange={change}
            />
          }
        />
        <Access name="Microphone" />
        <Row
          icon={AudioLines}
          title="Speech model"
          detail="Transcribe voice and meetings"
          onPress={() => router.push("/models?section=speech")}
        />
      </Card>
      <Section title="Keyboard">
        <Label tone="muted">
          Return starts a new line. Tap the up arrow to send. Set up desktop
          shortcuts in Atlas on your computer.
        </Label>
      </Section>
    </>
  );
}

export function Updates() {
  const { profile, online } = useAtlas();
  const server = useQuery({
    queryKey: ["connections", "compatibility"],
    queryFn: () => inspectServer(profile),
    enabled: online,
    retry: false,
  });
  return (
    <>
      <Card>
        <Row
          icon={Smartphone}
          title="Atlas for iPhone"
          detail={Constants.expoConfig?.version}
        />
        <Row
          icon={profile.kind === "cloud" ? Cloud : Server}
          title={profile.name}
          detail={
            server.data ? "Server " + server.data.version : profile.serverUrl
          }
        />
        {online && server.data && !server.error && (
          <Row
            icon={CheckCircle}
            title="Compatible"
            detail={
              "This app uses client " +
              DESKTOP_VERSION +
              ". Your server requires " +
              server.data.minimum +
              " or later."
            }
          />
        )}
        {!online && (
          <Label tone="muted">Reconnect to check compatibility.</Label>
        )}
        <Problem error={server.error} />
        <Button
          icon={RefreshCw}
          title="Check compatibility"
          busy={server.isFetching}
          disabled={!online}
          onPress={() => void server.refetch()}
        />
      </Card>
      <Label tone="muted">
        To update this development build, install a newer build from your
        developer.
      </Label>
    </>
  );
}
