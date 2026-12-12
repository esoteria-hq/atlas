import { useEffect, useState } from "react";
import { Pressable, ScrollView, View, ActivityIndicator } from "react-native";
import { router } from "expo-router";
import { useQuery } from "@tanstack/react-query";
import { FileText, ChevronRight, type LucideIcon } from "lucide-react-native";
import { useAtlas } from "./runtime";
import { Label, Problem } from "./ui";
import { useColors } from "./theme";
import { when } from "./library";

export function Filters<T extends string>({
  items,
  current,
  onSelect,
}: {
  items: Record<T, string>;
  current: T;
  onSelect: (value: T) => void;
}) {
  const c = useColors();
  return (
    <View>
      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={{ gap: 6 }}
      >
        {(Object.keys(items) as T[]).map((id) => (
          <Pressable
            accessibilityRole="tab"
            accessibilityState={{ selected: id === current }}
            key={id}
            onPress={() => onSelect(id)}
            style={{
              justifyContent: "center",
              minHeight: 44,
              borderRadius: 22,
              paddingHorizontal: 15,
              backgroundColor: id === current ? c.ink : c.fill,
            }}
          >
            <Label
              size={14}
              strong={current === id}
              style={{ color: current === id ? c.bg : c.ink }}
            >
              {items[id]}
            </Label>
          </Pressable>
        ))}
      </ScrollView>
    </View>
  );
}
export function useWords(input: string) {
  const [words, set] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => set(input.trim()), 220);
    return () => clearTimeout(timer);
  }, [input]);
  return words;
}
export function Load({
  read,
}: {
  read: { isLoading: boolean; error: unknown; refetch: () => unknown };
}) {
  return read.isLoading ? (
    <ActivityIndicator />
  ) : (
    <Problem error={read.error} retry={() => void read.refetch()} />
  );
}
export function Entry({
  icon: Icon = FileText,
  mark,
  title,
  detail,
  unread,
  onPress,
}: {
  icon?: LucideIcon;
  mark?: React.ReactNode;
  title: string;
  detail?: string;
  unread?: boolean;
  onPress: () => void;
}) {
  const c = useColors();
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      style={({ pressed }) => ({
        flexDirection: "row",
        gap: 12,
        alignItems: "center",
        paddingVertical: 14,
        minHeight: 52,
        borderBottomWidth: 1,
        borderBottomColor: c.line,
        opacity: pressed ? 0.65 : 1,
      })}
    >
      {mark ?? <Icon size={20} color={c.secondary} strokeWidth={1.6} />}
      <View style={{ flex: 1, gap: 3 }}>
        <Label strong={unread} numberOfLines={2}>
          {title}
        </Label>
        {!!detail && (
          <Label tone="muted" size={14} numberOfLines={2}>
            {detail}
          </Label>
        )}
      </View>
      <ChevronRight size={17} color={c.muted} />
    </Pressable>
  );
}
export function useLibrary() {
  const { engine, online } = useAtlas();
  return useQuery({
    queryKey: ["documents", "list"],
    enabled: online,
    meta: { cache: true },
    queryFn: async () => (await engine.request("document.list", {})).documents,
  });
}
export function useFiles() {
  const { engine, online } = useAtlas();
  return useQuery({
    queryKey: ["documents", "files"],
    enabled: online,
    queryFn: () => engine.request("artifact.list", {}),
  });
}
export function useUpdates() {
  const { engine, online } = useAtlas();
  return useQuery({
    queryKey: ["trail", "updates"],
    enabled: online,
    meta: { cache: true },
    queryFn: async () =>
      (await engine.request("trail.list", { limit: 5 })).records,
  });
}
export function DocumentEntry({
  id,
  title,
  created_at,
  read_at,
  preview,
}: {
  id: string;
  title: string;
  created_at: number;
  read_at?: number | null;
  preview?: string;
}) {
  return (
    <Entry
      title={title}
      detail={[when(created_at), preview].filter(Boolean).join(" · ")}
      unread={!read_at}
      onPress={() => router.push({ pathname: "/document", params: { id } })}
    />
  );
}
