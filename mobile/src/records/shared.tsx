import { useEffect, useState } from "react";
import { Pressable, View, ScrollView, ActivityIndicator } from "react-native";
import { router } from "expo-router";
import {
  type InfiniteData,
  useInfiniteQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  Building2,
  ChartNoAxesCombined,
  Hash,
  ChevronRight,
} from "lucide-react-native";
import type {
  ListTab,
  RolodexPageEntry,
  RolodexPagesResult,
  PageKind,
} from "../../../desktop/src/contract/generated";
import { useAtlas } from "../runtime";
import { useColors } from "../theme";
import { Button, Label, Problem } from "../ui";
import { dealLine, matches } from "./model";

export const openRecord = (path: string, view?: string) =>
  router.push({ pathname: "/record", params: { path, view } });
export const compose = (text: string) =>
  router.push({ pathname: "/chat", params: { text } });
export function useRefresh() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: ["rolodex"] });
}

export function usePages(tab: ListTab, search: string, reach = 0) {
  const { online, engine } = useAtlas();
  const client = useQueryClient();
  const [words, set] = useState(search.trim());
  useEffect(() => {
    const timer = setTimeout(() => set(search.trim()), 220);
    return () => clearTimeout(timer);
  }, [search]);
  const query = useInfiniteQuery({
    queryKey: ["rolodex", "list", tab, words, reach],
    enabled: online,
    meta: { cache: !words },
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      engine.request("rolodex.pages", {
        tab,
        words: words || null,
        limit: 40,
        skip: pageParam,
        reach: pageParam === 0 ? reach : 0,
      }),
    getNextPageParam: (last, pages) =>
      last.more
        ? pages.reduce((n, page) => n + page.pages.length, 0)
        : undefined,
  });
  const all = query.data?.pages.flatMap((page) => page.pages) ?? [];
  if (words && !all.length && !query.isError) {
    const listed = client.getQueryData<InfiniteData<RolodexPagesResult>>([
      "rolodex",
      "list",
      tab,
      "",
      reach,
    ]);
    for (const result of listed?.pages ?? [])
      all.push(...result.pages.filter((entry) => matches(entry, words)));
  }
  const pages =
    words && tab !== "all" ? all.filter((p) => p.shown_on.includes(tab)) : all;
  return {
    ...query,
    first: query.data?.pages[0],
    pages,
    typing: words !== search.trim(),
  };
}

export function Chips<T extends string>({
  items,
  selected,
  change,
}: {
  items: { id: T; label: string }[];
  selected: T;
  change: (id: T) => void;
}) {
  const c = useColors();
  return (
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      style={{ flexGrow: 0 }}
      contentContainerStyle={{ gap: 7 }}
    >
      {items.map(({ id, label }) => (
        <Pressable
          key={id}
          accessibilityRole="tab"
          accessibilityState={{ selected: id === selected }}
          onPress={() => change(id)}
          style={{
            backgroundColor: id === selected ? c.ink : c.fill,
            paddingHorizontal: 15,
            minHeight: 44,
            borderRadius: 24,
            justifyContent: "center",
          }}
        >
          <Label
            strong={id === selected}
            size={15}
            style={{ color: id === selected ? c.bg : c.ink }}
          >
            {label}
          </Label>
        </Pressable>
      ))}
    </ScrollView>
  );
}

export function Avatar({
  kind,
  name,
  big = false,
}: {
  kind: PageKind;
  name: string;
  big?: boolean;
}) {
  const c = useColors();
  const side = big ? 64 : 40;
  const Icon =
    kind === "person"
      ? null
      : kind === "company"
        ? Building2
        : kind === "deal"
          ? ChartNoAxesCombined
          : Hash;
  return (
    <View
      style={{
        width: side,
        height: side,
        borderRadius: side / 2,
        alignItems: "center",
        justifyContent: "center",
        backgroundColor: c.fill,
      }}
    >
      {Icon ? (
        <Icon color={c.secondary} size={big ? 28 : 20} />
      ) : (
        <Label strong size={big ? 22 : 14}>
          {name
            .split(/\s+/)
            .slice(0, 2)
            .map((s) => s.charAt(0))
            .join("")
            .toUpperCase()}
        </Label>
      )}
    </View>
  );
}

export function Results({
  read,
  entries = read.pages,
  pick,
}: {
  read: ReturnType<typeof usePages>;
  entries?: RolodexPageEntry[];
  pick?: (entry: RolodexPageEntry) => void;
}) {
  const c = useColors();
  if (read.typing || read.isLoading) return <ActivityIndicator />;
  return (
    <View>
      <Problem error={read.error} retry={() => void read.refetch()} />
      {!read.data && !read.error && (
        <Label tone="muted">Connect to Atlas to load these records.</Label>
      )}
      {!!read.data && !entries.length && (
        <Label tone="muted">No matches here.</Label>
      )}
      {entries.map((entry) => {
        const sub =
          [entry.title, entry.company_name, entry.deal && dealLine(entry.deal)]
            .filter(Boolean)
            .join(" · ") ||
          entry.emails[0] ||
          entry.people
            .map((p) => p.name)
            .filter(Boolean)
            .join(", ");
        return (
          <Pressable
            key={entry.path}
            accessibilityRole="button"
            onPress={() => (pick ? pick(entry) : openRecord(entry.path))}
            style={({ pressed }) => ({
              flexDirection: "row",
              alignItems: "center",
              gap: 12,
              paddingVertical: 13,
              borderBottomWidth: 1,
              borderBottomColor: c.line,
              opacity: pressed ? 0.65 : 1,
            })}
          >
            <Avatar {...entry} />
            <View style={{ flex: 1, gap: 3 }}>
              <Label strong>{entry.name}</Label>
              {!!sub && (
                <Label numberOfLines={2} size={14} tone="muted">
                  {sub}
                </Label>
              )}
              {!!entry.user_owes && (
                <Label size={14}>You owe · {entry.user_owes}</Label>
              )}
            </View>
            <ChevronRight color={c.muted} size={17} />
          </Pressable>
        );
      })}
      {read.hasNextPage && (
        <Button
          title="Show more"
          style={{ marginTop: 16 }}
          busy={read.isFetchingNextPage}
          onPress={() => void read.fetchNextPage()}
        />
      )}
    </View>
  );
}
