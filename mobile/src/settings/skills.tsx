import { useState } from "react";
import { View } from "react-native";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { fromByteArray } from "base64-js";
import { useAtlas } from "../runtime";
import { answerOf } from "../engine";
import { Label, Field, Button, Card, Problem } from "../ui";
import { Entry, Load } from "../collections";
import { matches } from "../library";
import { Reading } from "../reading";

export function Skills() {
  const { online, engine } = useAtlas();
  const client = useQueryClient();
  const [id, choose] = useState("");
  const [words, type] = useState("");
  const [source, paste] = useState<string>();
  const [remove, ask] = useState(false);
  const list = useQuery({
    queryKey: ["skills"],
    enabled: online,
    queryFn: async () => (await engine.request("skill.list", {})).skills,
  });
  const read = useQuery({
    queryKey: ["skills", id],
    enabled: online && !!id,
    queryFn: () => engine.request("skill.read", { id }),
  });
  const change = useMutation({
    mutationFn: async (action: "import" | "toggle" | "remove") => {
      if (action === "import")
        return answerOf(
          await engine.once("skill.import", {
            files: {
              "SKILL.md": fromByteArray(
                new TextEncoder().encode(source!.trim()),
              ),
            },
          }),
        );
      if (action === "toggle")
        return answerOf(
          await engine.once("skill.enable", {
            id,
            enabled: !read.data?.enabled,
          }),
        );
      return answerOf(await engine.once("skill.remove", { id }));
    },
    onSuccess: async (result, action) => {
      await client.invalidateQueries({ queryKey: ["skills"] });
      ask(false);
      choose(action === "remove" ? "" : result.id);
      paste(undefined);
    },
  });
  const disabled = !online || change.isPending;
  return (
    <>
      <Problem error={change.error} />
      {source !== undefined ? (
        <Card>
          <Label strong>Import a personal skill</Label>
          <Field
            multiline
            style={{ minHeight: 160, textAlignVertical: "top" }}
            value={source}
            onChangeText={paste}
            autoCapitalize="none"
            autoCorrect={false}
            placeholder="Paste SKILL.md"
          />
          <Button
            title="Import"
            primary
            disabled={disabled || !source.trim()}
            onPress={() => change.mutate("import")}
          />
          <Button title="Cancel" onPress={() => paste(undefined)} />
        </Card>
      ) : id ? (
        <>
          <Button
            title="All skills"
            onPress={() => {
              choose("");
              ask(false);
              change.reset();
            }}
          />
          <Load read={read} />
          {read.data && (
            <>
              <Label strong size={23}>
                {read.data.name}
              </Label>
              <Label tone="muted">
                {read.data.problem || read.data.description}
              </Label>
              <Button
                title={read.data.enabled ? "Disable skill" : "Enable skill"}
                disabled={disabled}
                onPress={() => change.mutate("toggle")}
              />
              {read.data.origin === "personal" && (
                <Button
                  title={remove ? "Confirm removal" : "Remove skill"}
                  destructive
                  disabled={disabled}
                  onPress={() => (remove ? change.mutate("remove") : ask(true))}
                />
              )}
              <Reading text={read.data.content} />
            </>
          )}
        </>
      ) : (
        <>
          <Field placeholder="Find a skill" value={words} onChangeText={type} />
          <Button title="Import a skill" onPress={() => paste("")} />
          <Load read={list} />
          <View>
            {list.data
              ?.filter((s) => matches(words, s.name, s.description))
              .map((s) => (
                <Entry
                  key={s.id}
                  title={s.name}
                  detail={
                    s.problem ||
                    (s.enabled ? "Enabled" : "Off") + " · " + s.description
                  }
                  onPress={() => choose(s.id)}
                />
              ))}
          </View>
        </>
      )}
    </>
  );
}
