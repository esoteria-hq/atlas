import { LockSetting } from "../privacy";
import { useState } from "react";
import { View, Linking, Platform } from "react-native";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { Monitor, Shield, Cloud } from "lucide-react-native";
import { File, Paths } from "expo-file-system";
import { randomUUID } from "expo-crypto";
import { shareAsync } from "expo-sharing";
import { useAtlas } from "../runtime";
import { answerOf } from "../engine";
import { Section, Label, Row, Field, Button, Card, Problem } from "../ui";
import { Load } from "../collections";
import { useColors } from "../theme";
import { when } from "../library";
import { spendCap } from "./preferences";
import type { SafetyState } from "../../../desktop/src/contract/generated";

export function useIdentity() {
  const { engine, online } = useAtlas();
  return useQuery({
    queryKey: ["connections", "identity"],
    enabled: online,
    queryFn: () => engine.request("rep.get", {}),
  });
}
export function Identity() {
  const { engine, online, profile } = useAtlas();
  const read = useIdentity();
  const [typed, type] = useState<string>();
  const rename = useMutation({
    mutationFn: async () =>
      answerOf(await engine.once("rep.rename", { name: typed!.trim() })),
    onSuccess: () => {
      type(undefined);
      void read.refetch();
    },
  });
  return (
    <>
      <Load read={read} />
      {read.data && (
        <>
          <Card>
            <Label size={14} tone="muted">
              Your name
            </Label>
            <Field
              accessibilityLabel="Your name"
              value={typed ?? read.data.name ?? ""}
              maxLength={60}
              onChangeText={type}
              placeholder="How should Atlas address you?"
            />
            {typed !== undefined && (
              <Button
                title="Save name"
                primary
                disabled={!online || !typed.trim()}
                busy={rename.isPending}
                onPress={() => rename.mutate()}
              />
            )}
            <Problem error={rename.error} />
            {read.data.addresses.map((email) => (
              <Label key={email} selectable>
                {email}
              </Label>
            ))}
            {read.data.timezone && (
              <Label tone="muted">{read.data.timezone.name}</Label>
            )}
          </Card>
          <Section title="Where Atlas runs">
            <Card>
              <Row
                icon={profile.kind === "cloud" ? Cloud : Monitor}
                title={profile.name}
                detail={profile.serverUrl}
                onPress={() => router.push("/account")}
              />
            </Card>
          </Section>
          <Section title="Computers">
            {read.data.devices.length ? (
              <Card>
                {read.data.devices.map((d) => (
                  <Row
                    key={d.id}
                    icon={Monitor}
                    title={d.name}
                    detail={"Last seen " + when(d.last_seen)}
                  />
                ))}
              </Card>
            ) : (
              <Label tone="muted">No computers have checked in.</Label>
            )}
          </Section>
        </>
      )}
    </>
  );
}
export function Safety() {
  const { engine, online } = useAtlas();
  const read = useQuery({
    queryKey: ["safety"],
    enabled: online,
    staleTime: 0,
    queryFn: () => engine.request("safety.read", {}),
  });
  return (
    <>
      <Load read={read} />
      {read.data && (
        <Limits
          key={JSON.stringify([
            read.data.active,
            read.data.hourly_cap_usd,
            read.data.daily_cap_usd,
          ])}
          state={read.data}
        />
      )}
    </>
  );
}
function Limits({ state }: { state: SafetyState }) {
  const { engine, online } = useAtlas();
  const client = useQueryClient();
  const [hour, hourly] = useState(String(state.hourly_cap_usd ?? ""));
  const [day, daily] = useState(String(state.daily_cap_usd ?? ""));
  const [check, confirm] = useState(false);
  const save = useMutation({
    mutationFn: async (action: "toggle" | "caps") => {
      if (action === "caps")
        return answerOf(
          await engine.once("safety.set_spend_caps", {
            hourly_cap_usd: spendCap(hour),
            daily_cap_usd: spendCap(day),
          }),
        );
      if (state.active)
        return answerOf(await engine.once("safety.emergency_resume", {}));
      return answerOf(
        await engine.once("safety.emergency_stop", {
          reason: "Stopped from iPhone",
        }),
      );
    },
    onSuccess: (value) => {
      client.setQueryData(["safety"], value);
      confirm(false);
      void client.invalidateQueries();
    },
  });
  const c = useColors();
  const action = state.active ? "Resume Atlas" : "Stop Atlas";
  return (
    <>
      <Card>
        <Row
          icon={Shield}
          title={state.active ? "Atlas is stopped" : "Atlas is running"}
          detail={
            state.active
              ? state.reason
              : "Stopping pauses automation and ends active work across devices."
          }
        />
        {check && (
          <Label>
            {state.active
              ? "Allow Atlas to start work again?"
              : "Stop running tasks and queued work now?"}
          </Label>
        )}
        <Button
          title={check ? "Confirm · " + action : action}
          destructive={!state.active}
          disabled={!online || save.isPending}
          onPress={() => (check ? save.mutate("toggle") : confirm(true))}
        />
        {check && (
          <Button
            title="Cancel"
            disabled={save.isPending}
            onPress={() => confirm(false)}
          />
        )}
      </Card>
      <Section title="Rolling spend limits">
        <Label tone="muted" size={14}>
          Enter amounts in US dollars. A blank field removes that limit.
        </Label>
        <Card>
          {[
            {
              name: "Hourly",
              value: hour,
              set: hourly,
              spent: state.hourly_spent_usd,
            },
            {
              name: "Daily",
              value: day,
              set: daily,
              spent: state.daily_spent_usd,
            },
          ].map(({ name, value, set, spent }) => (
            <View style={{ gap: 6 }} key={name}>
              <Label>
                {name} · ${spent.toFixed(2)} spent
              </Label>
              <Field
                accessibilityLabel={name + " limit"}
                keyboardType="decimal-pad"
                placeholder="No limit"
                value={value}
                onChangeText={(text) => set(text.replace(",", "."))}
              />
              {Number(value) > 0 && (
                <View
                  style={{
                    backgroundColor: c.fill,
                    height: 4,
                    borderRadius: 4,
                  }}
                >
                  <View
                    style={{
                      height: 4,
                      width: `${Math.min(100, (spent * 100) / Number(value))}%`,
                      backgroundColor: c.ink,
                    }}
                  />
                </View>
              )}
            </View>
          ))}
          <Button
            title="Save limits"
            primary
            disabled={!online || check}
            busy={save.isPending}
            onPress={() => save.mutate("caps")}
          />
        </Card>
      </Section>
      <Problem error={save.error} />
    </>
  );
}
export function Feedback() {
  const { engine, online } = useAtlas();
  const [words, type] = useState("");
  const send = useMutation({
    mutationFn: async () => {
      if (
        !answerOf(await engine.once("feedback.send", { words: words.trim() }))
          .kept
      )
        throw new Error("Couldn’t save your feedback. Please try again.");
    },
    onSuccess: () => type(""),
  });
  return (
    <>
      <Label>What would you like the Atlas team to know?</Label>
      <Field
        multiline
        style={{ minHeight: 155, textAlignVertical: "top" }}
        value={words}
        placeholder="Your feedback"
        onChangeText={(v) => {
          send.reset();
          type(v);
        }}
        editable={!send.isPending}
      />
      <Label tone="muted" size={14}>
        Leave out passwords, private conversations and access keys.
      </Label>
      <Button
        title="Send feedback"
        primary
        disabled={!online || !words.trim()}
        busy={send.isPending}
        onPress={() => send.mutate()}
      />
      {send.isSuccess && <Label>Thank you. Atlas saved your feedback.</Label>}
      <Problem error={send.error} />
    </>
  );
}
async function shareData(data: unknown) {
  const text = JSON.stringify(data, null, 2);
  if (Platform.OS === "web") {
    const link = document.createElement("a");
    link.download = "Atlas.json";
    link.href = URL.createObjectURL(
      new Blob([text], { type: "application/json" }),
    );
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    return;
  }
  const file = new File(Paths.cache, "Atlas-" + randomUUID() + ".json");
  try {
    file.create();
    file.write(text);
    await shareAsync(file.uri);
  } finally {
    if (file.exists) file.delete();
  }
}
export function Privacy() {
  const { online, engine, cache } = useAtlas();
  const client = useQueryClient();
  const [confirmed, confirm] = useState(false);
  const [phrase, type] = useState("");
  const action = useMutation({
    mutationFn: async (kind: "export" | "forget") => {
      if (kind === "export") {
        await shareData(await engine.request("rep.export", {}));
        return "";
      }
      if (phrase !== "Forget everything")
        throw new Error("Check the confirmation.");
      const result = answerOf(await engine.once("rep.forget", {}));
      cache.clear();
      client.removeQueries({ type: "inactive" });
      await client.resetQueries();
      type("");
      confirm(false);
      return (
        "Atlas removed " +
        result.sessions +
        " conversations. " +
        result.kept_left_out +
        " addresses remain on the exclusion list."
      );
    },
  });
  return (
    <>
      <LockSetting />
      <Card>
        <Label strong>Export your data</Label>
        <Label tone="muted">
          Includes conversations, memory, people and Glances. Save the file
          somewhere private.
        </Label>
        <Button
          title="Export data"
          disabled={!online || confirmed}
          busy={action.isPending}
          onPress={() => action.mutate("export")}
        />
      </Card>
      <Card>
        <Label strong>Forget everything</Label>
        <Label tone="secondary">
          Permanently delete all chats, memory and your Rolodex from this Atlas.
          Export first if you want a copy. People marked Left out stay excluded.
          This can’t be undone.
        </Label>
        {confirmed && (
          <Field
            value={phrase}
            onChangeText={type}
            placeholder="Type Forget everything"
            autoCorrect={false}
          />
        )}
        <Button
          title={confirmed ? "Permanently forget" : "Forget everything"}
          destructive
          disabled={
            !online ||
            action.isPending ||
            (confirmed && phrase !== "Forget everything")
          }
          onPress={() => (confirmed ? action.mutate("forget") : confirm(true))}
        />
        {confirmed && (
          <Button
            title="Cancel"
            disabled={action.isPending}
            onPress={() => {
              confirm(false);
              type("");
            }}
          />
        )}
      </Card>
      {!!action.data && <Label>{action.data}</Label>}
      <Problem error={action.error} />
      {Platform.OS === "ios" && (
        <Row
          title="iPhone permissions"
          detail="Camera and microphone access"
          onPress={() => void Linking.openSettings()}
        />
      )}
    </>
  );
}
