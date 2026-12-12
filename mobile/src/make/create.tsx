import { useState } from "react";
import { Keyboard, View } from "react-native";
import { router, useNavigation } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Paperclip } from "lucide-react-native";
import { useAtlas } from "../runtime";
import { answerOf } from "../engine";
import { useFiles } from "../chat/composer";
import { submit } from "../chat/send";
import { Button, Field, Label, Page, Problem, Row, Section } from "../ui";
import { Filters, Load } from "../collections";
import {
  DEFAULT_RATIO,
  kindsFor,
  RATIOS,
  requestWords,
  TOOL_SKILL,
} from "./model";

export function Create() {
  const { engine, online, cache } = useAtlas();
  const navigation = useNavigation();
  const client = useQueryClient();
  const [text, change] = useState(() => cache.get("make.words") ?? "");
  const [kind, select] = useState(() => cache.get("make.kind") ?? "any");
  const [ratio, shape] = useState(
    () => RATIOS.find((r) => r === cache.get("make.ratio")) ?? DEFAULT_RATIO,
  );
  const files = useFiles();
  const capabilities = useQuery({
    queryKey: ["connections", "can-build-tools"],
    enabled: online,
    queryFn: async () =>
      (await engine.request("skill.list", {})).skills.some(
        (s) => s.name === TOOL_SKILL && s.enabled && !s.problem,
      ),
  });
  const kinds = kindsFor(null, true, !!capabilities.data).filter(
    (k) => !k.coming,
  );
  const choice = kinds.find((k) => k.id === kind);
  const images = useQuery({
    queryKey: ["model", "image"],
    enabled: online && kind === "picture",
    queryFn: () => engine.request("image.get", {}),
  });
  const model = useMutation({
    mutationFn: async (id: string) => {
      const result = answerOf(await engine.once("image.choose", { model: id }));
      client.setQueryData(["model", "image"], result);
    },
  });
  const send = useMutation({
    mutationFn: async () => {
      Keyboard.dismiss();
      const id = await submit(
        engine,
        undefined,
        requestWords(kind, text, ratio),
        files.selected.map((f) => f.uri),
        files.send,
        undefined,
        { area: "make" },
      );
      cache.set("make.words", null);
      cache.set("make.kind", null);
      cache.set("make.ratio", null);
      void client.invalidateQueries({ queryKey: ["chats"] });
      if (navigation.isFocused())
        router.replace({ pathname: "/chat", params: { id } });
    },
  });
  const busy = send.isPending || model.isPending || files.picking;
  const needsImage = kind === "picture" && !images.data?.chosen;
  return (
    <Page
      back
      title="Create"
      footer={
        <View style={{ gap: 8 }}>
          <Problem error={send.error} />
          <Button
            title={
              choice && choice.id !== "any"
                ? "Make " + choice.word.toLowerCase()
                : "Start"
            }
            primary
            disabled={busy || !online || !choice || !text.trim() || needsImage}
            busy={send.isPending}
            onPress={() => send.mutate()}
          />
        </View>
      }
    >
      <Section title="What to make">
        <Filters
          current={kind}
          items={Object.fromEntries(kinds.map((k) => [k.id, k.word]))}
          onSelect={(id) => {
            if (!busy) {
              select(id);
              cache.set("make.kind", id);
            }
          }}
        />
        <Problem
          error={capabilities.error}
          retry={() => void capabilities.refetch()}
        />
        <Field
          accessibilityLabel="Description"
          value={text}
          onChangeText={(value) => {
            change(value);
            cache.set("make.words", value || null);
          }}
          placeholder="Describe what you’d like Atlas to make"
          style={{ minHeight: 142, textAlignVertical: "top" }}
          multiline
          editable={!busy}
        />
      </Section>
      {kind === "picture" && (
        <Section title="Picture shape">
          <Filters
            items={{
              "1:1": "1:1",
              "4:3": "4:3",
              "3:4": "3:4",
              "16:9": "16:9",
              "9:16": "9:16",
            }}
            current={ratio}
            onSelect={(value) => {
              if (!busy) {
                shape(value);
                cache.set("make.ratio", value);
              }
            }}
          />
        </Section>
      )}
      {files.chips(busy)}
      <Button
        title="Add reference files"
        icon={Paperclip}
        disabled={busy}
        onPress={files.pick}
      />
      {kind === "picture" && (
        <Section title="Image model">
          <Load read={images} />
          <Problem error={model.error} />
          {images.data && (
            <Label tone="muted" size={14}>
              {needsImage
                ? "Choose an image model to make a picture."
                : "Choosing a model changes it across this Atlas profile."}
            </Label>
          )}
          {images.data?.models
            .filter((m) => m.provider.key_from || m.id === images.data?.chosen)
            .map((m) => (
              <Row
                key={m.id}
                title={m.name}
                detail={m.cannot || m.provider.name}
                end={
                  m.id === images.data?.chosen ? (
                    <Check color="#77777D" size={19} />
                  ) : undefined
                }
                onPress={
                  !busy && online && !m.cannot
                    ? () => model.mutate(m.id)
                    : undefined
                }
              />
            ))}
          <Row
            title="Model settings"
            onPress={() => router.push("/settings")}
          />
        </Section>
      )}
    </Page>
  );
}
