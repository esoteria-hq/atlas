import { useState, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { ActivityIndicator, Pressable, View } from "react-native";
import { router } from "expo-router";
import { SquarePen, ChevronRight } from "lucide-react-native";
import { useAtlas } from "../runtime";
import { useColors } from "../theme";
import { Card, Field, IconButton, Label, Page, Problem, Row } from "../ui";
import { Composer } from "./composer";
export { Composer };

export function useChats(search = "") {
  const { engine, online } = useAtlas();
  return useQuery({
    queryKey: ["chats", "list", search],
    enabled: online,
    meta: { cache: !search },
    queryFn: async () =>
      search
        ? (await engine.request("session.search", { query: search })).sessions
        : (await engine.request("session.list", { limit: 200 })).sessions,
  });
}

function time(seconds: number) {
  const at = new Date(seconds * 1000);
  return at.toDateString() === new Date().toDateString()
    ? at.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })
    : at.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}
export function Chats() {
  const { engine, online } = useAtlas();
  const c = useColors();
  const [text, setText] = useState("");
  const [search, setSearch] = useState("");
  useEffect(() => {
    const handle = setTimeout(() => setSearch(text.trim()), 250);
    return () => clearTimeout(handle);
  }, [text]);
  const chats = useChats(online ? search : "");
  const marks = useQuery({
    queryKey: ["chats", "marks"],
    enabled: online,
    queryFn: async () => (await engine.request("session.marks", {})).marks,
  });
  const rows = chats.data?.filter(
    (s) =>
      online ||
      !search ||
      (s.title + " " + s.preview).toLowerCase().includes(search.toLowerCase()),
  );
  const create = () => router.push("/chat");
  return (
    <Page
      title="Chats"
      right={
        <IconButton
          icon={SquarePen}
          label="Start a new chat"
          onPress={create}
        />
      }
      refresh={
        online
          ? () => {
              void chats.refetch();
              void marks.refetch();
            }
          : undefined
      }
      refreshing={chats.isRefetching}
      footer={<Composer />}
    >
      <Field
        accessibilityLabel="Search chats"
        placeholder={online ? "Search chats" : "Search saved chats"}
        value={text}
        onChangeText={setText}
        clearButtonMode="while-editing"
        returnKeyType="search"
        autoCapitalize="none"
        style={{ backgroundColor: c.fill, borderWidth: 0 }}
      />
      <Problem
        error={chats.error || marks.error}
        retry={() => {
          void chats.refetch();
          void marks.refetch();
        }}
      />
      {chats.isLoading && <ActivityIndicator color={c.muted} />}
      {rows?.length === 0 &&
        (search ? (
          <Label tone="muted">No matches. Try a shorter name or phrase.</Label>
        ) : (
          <Card>
            <Row
              icon={SquarePen}
              title="Start a chat"
              detail="Ask a question or give Atlas a task."
              onPress={create}
            />
          </Card>
        ))}
      <View>
        {rows?.map((row) => {
          const mark = marks.data?.[row.id];
          const snippet =
            "snippet" in row
              ? row.snippet.map((p) => p.text).join("")
              : row.preview;
          return (
            <Pressable
              key={row.id}
              accessibilityRole="button"
              onPress={() =>
                router.push({ pathname: "/chat", params: { id: row.id } })
              }
              style={({ pressed }) => ({
                paddingVertical: 14,
                borderBottomWidth: 1,
                borderColor: c.line,
                opacity: pressed ? 0.6 : 1,
                flexDirection: "row",
                alignItems: "center",
                gap: 10,
              })}
            >
              <View style={{ flex: 1, gap: 4 }}>
                <View
                  style={{ flexDirection: "row", alignItems: "center", gap: 8 }}
                >
                  <Label strong numberOfLines={1} style={{ flex: 1 }}>
                    {row.title || "New chat"}
                  </Label>
                  <Label size={13} tone="muted">
                    {time(row.last_activity_at)}
                  </Label>
                </View>
                {!!snippet && (
                  <Label tone="muted" size={15} numberOfLines={2}>
                    {snippet}
                  </Label>
                )}
                {!!mark && (
                  <Label size={13} strong>
                    {mark === "needs_you" ? "Needs you" : "Working"}
                  </Label>
                )}
              </View>
              <ChevronRight size={17} color={c.muted} />
            </Pressable>
          );
        })}
      </View>
    </Page>
  );
}
