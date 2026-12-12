import { useState } from "react";
import { View } from "react-native";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { Check, Folder, Pencil, Search, Trash } from "lucide-react-native";
import type { SessionSetAreaParams } from "../../../desktop/src/contract/generated";
import { useAtlas } from "../runtime";
import { Button, Card, Field, Label, Problem, Row } from "../ui";

type Action = "Rename" | "Delete" | "Move";
const areas = [
  "sales",
  "marketing",
  "finance",
  "operations",
  "make",
  null,
] as const;
export function Options({
  id,
  title,
  area,
  close,
  find,
}: {
  id: string;
  title: string;
  area?: SessionSetAreaParams["area"];
  close: () => void;
  find: () => void;
}) {
  const { engine, online, cache } = useAtlas();
  const queries = useQueryClient();
  const [page, set] = useState<Action>();
  const [name, change] = useState(title);
  const save = useMutation({
    mutationFn: async (next?: SessionSetAreaParams["area"]) => {
      const params = { session_id: id };
      switch (page) {
        case "Rename":
          await engine.once("session.rename", {
            ...params,
            title: name.trim(),
          });
          break;
        case "Move":
          await engine.once("session.set_area", {
            ...params,
            area: next ?? null,
          });
          break;
        case "Delete":
          await engine.once("session.delete", params);
          cache.set("chat.draft." + id, null);
          if (router.canGoBack()) router.back();
          else router.replace("/");
          queries.removeQueries({ queryKey: ["chats", id] });
          break;
      }
      void queries.invalidateQueries({ queryKey: ["chats", "list"] });
      close();
    },
  });
  return (
    <Card>
      {!page && (
        <View>
          <Row icon={Search} title="Find in chat" onPress={find} />
          <Row
            icon={Pencil}
            title="Rename chat"
            onPress={() => set("Rename")}
          />
          <Row
            icon={Folder}
            title="Move to area"
            detail={area ?? "No area"}
            onPress={() => set("Move")}
          />
          <Row icon={Trash} title="Delete chat" onPress={() => set("Delete")} />
        </View>
      )}
      {page === "Rename" && (
        <Field
          value={name}
          onChangeText={change}
          maxLength={100}
          accessibilityLabel="Chat name"
          autoFocus
        />
      )}
      {page === "Delete" && (
        <>
          <Label strong size={18}>
            Delete this chat?
          </Label>
          <Label>{title}</Label>
          <Label tone="muted">You can’t undo this.</Label>
        </>
      )}
      {page === "Move" &&
        areas.map((a) => (
          <Button
            key={a ?? "none"}
            title={a ? a[0].toUpperCase() + a.slice(1) : "No area"}
            icon={a === (area ?? null) ? Check : undefined}
            disabled={!online || save.isPending}
            onPress={() => save.mutate(a)}
          />
        ))}
      <Problem error={save.error} />
      <View style={{ flexDirection: "row", gap: 8 }}>
        <Button
          title="Cancel"
          style={{ flex: 1 }}
          disabled={save.isPending}
          onPress={close}
        />
        {(page === "Delete" || page === "Rename") && (
          <Button
            title={page}
            style={{ flex: 1 }}
            primary={page === "Rename"}
            destructive={page === "Delete"}
            disabled={!online || (page === "Rename" && !name.trim())}
            busy={save.isPending}
            onPress={() => save.mutate(undefined)}
          />
        )}
      </View>
    </Card>
  );
}
