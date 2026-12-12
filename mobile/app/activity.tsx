import { useState } from "react";
import { Linking, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import {
  useQuery,
  useQueryClient,
  useInfiniteQuery,
  useMutation,
} from "@tanstack/react-query";
import { Activity, Undo2 } from "lucide-react-native";
import type {
  TrailRecord,
  TrailLink,
  DismissedCard,
} from "../../desktop/src/contract/generated";
import { useAtlas } from "../src/runtime";
import { answerOf } from "../src/engine";
import { Filters, useWords, Load, Entry } from "../src/collections";
import { when } from "../src/library";
import { Page, Label, Row, Field, Button, Card, Problem } from "../src/ui";

const tabs = {
  all: "All",
  did: "Actions",
  made: "Written",
  learned: "Learned",
  dismissed: "Dismissed",
};
function target(link: TrailLink) {
  if (link.to === "session")
    return { pathname: "/chat", params: { id: link.id } };
  if (link.to === "person")
    return { pathname: "/record", params: { path: link.id } };
  if (link.to === "card")
    return { pathname: "/approval", params: { id: link.id } };
  return { pathname: "/" + link.to, params: { id: link.id, tab: link.tab } };
}
function Receipt({ item }: { item: TrailRecord }) {
  const { online, engine } = useAtlas();
  const client = useQueryClient();
  const undo = useMutation({
    mutationFn: async () =>
      answerOf(await engine.once("trail.undo", { id: item.id })),
    onSuccess: () => void client.invalidateQueries(),
  });
  return (
    <Card>
      <Label strong size={18}>
        {item.text}
      </Label>
      <Label size={14} tone="muted">
        {[item.at && when(item.at), item.by?.name, item.live]
          .filter(Boolean)
          .join(" · ")}
      </Label>
      {!!item.detail && <Label selectable>{item.detail}</Label>}
      {item.sent && (
        <>
          <Label tone="secondary">{item.sent.to.join(", ")}</Label>
          {!!item.sent.subject && <Label strong>{item.sent.subject}</Label>}
          <Label selectable>{item.sent.body}</Label>
        </>
      )}
      {item.changed?.map((change, i) => (
        <Label key={i}>{change}</Label>
      ))}
      {item.run && (
        <Label tone="secondary">
          {item.run.status} · {item.run.count} today
        </Label>
      )}
      {item.link && (
        <Row
          title={"Open " + item.link.to}
          onPress={() => router.push(target(item.link!))}
        />
      )}
      {item.opens?.url.startsWith("https://") && (
        <Row
          title={"Open in " + item.opens.app}
          onPress={() => void Linking.openURL(item.opens!.url)}
        />
      )}
      {item.undo === "offered" && !undo.data?.undone && (
        <Button
          icon={Undo2}
          title="Undo"
          disabled={!online}
          busy={undo.isPending}
          onPress={() => undo.mutate()}
        />
      )}
      <Problem error={undo.error} />
      {(undo.data || item.undo === "undone") && (
        <Label>{undo.data?.said || "Undone"}</Label>
      )}
    </Card>
  );
}
function Dismissed() {
  const { engine, online } = useAtlas();
  const client = useQueryClient();
  const read = useQuery({
    queryKey: ["trail", "dismissed"],
    enabled: online,
    queryFn: async () => (await engine.request("trail.dismissed", {})).cards,
  });
  const bring = useMutation({
    mutationFn: async ({ id, card }: DismissedCard) => {
      const outcome = answerOf(
        await engine.once("trail.bring_back", { id, card }),
      );
      if (!outcome.accepted)
        throw new Error("This card can no longer be restored.");
      return outcome.brought;
    },
    onSuccess: () => void client.invalidateQueries(),
  });
  return (
    <>
      <Load read={read} />
      <Problem error={bring.error} />
      {bring.data && (
        <Label>
          {bring.data === "check"
            ? "Atlas is checking again."
            : "Card restored."}
        </Label>
      )}
      {read.data?.length === 0 && (
        <Label tone="muted">No dismissed cards.</Label>
      )}
      {read.data?.map((item) => (
        <Card key={item.id}>
          <Label strong>{item.heading}</Label>
          <Label tone="muted">
            {item.withdrawn_reason || when(item.dismissed_at)}
          </Label>
          <Button
            title="Bring back"
            disabled={!online || bring.isPending}
            onPress={() => bring.mutate(item)}
          />
        </Card>
      ))}
    </>
  );
}
export default function History() {
  const { id } = useLocalSearchParams<{ id?: string }>();
  const { engine, online } = useAtlas();
  const [chosen, set] = useState(id);
  const [tab, select] = useState<keyof typeof tabs>("all");
  const [input, type] = useState("");
  const words = useWords(input);
  const read = useInfiniteQuery({
    queryKey: ["trail", "history", tab, words],
    enabled: online && tab !== "dismissed",
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      engine.request("trail.list", {
        before: pageParam,
        words: words || null,
        kind: tab === "all" || tab === "dismissed" ? null : tab,
      }),
    getNextPageParam: (page) => page.next,
  });
  const rows = read.data?.pages.flatMap((p) => p.records);
  return (
    <Page back title="Activity">
      <Filters
        items={tabs}
        current={tab}
        onSelect={(t) => {
          select(t);
          set(undefined);
          type("");
        }}
      />
      {tab === "dismissed" ? (
        <Dismissed />
      ) : (
        <>
          <Field
            accessibilityLabel="Search activity"
            placeholder="Search activity"
            value={input}
            onChangeText={type}
            clearButtonMode="while-editing"
          />
          <Load read={read} />
          {!rows?.length && read.data && (
            <Label tone="muted">
              {words ? "No matches." : "No activity yet."}
            </Label>
          )}
          <View style={{ gap: 3 }}>
            {rows?.map((item) =>
              chosen === item.id ? (
                <View key={item.id}>
                  <Receipt item={item} />
                  <Button
                    title="Close details"
                    onPress={() => set(undefined)}
                  />
                </View>
              ) : (
                <Entry
                  key={item.id}
                  icon={Activity}
                  title={item.text}
                  unread={!item.seen}
                  detail={[item.at && when(item.at), item.detail]
                    .filter(Boolean)
                    .join(" · ")}
                  onPress={() => {
                    set(item.id);
                    if (!item.seen && online)
                      void engine
                        .once("trail.read", { ids: [item.id] })
                        .catch(() => {});
                  }}
                />
              ),
            )}
          </View>
          {read.hasNextPage && (
            <Button
              title="Show earlier"
              busy={read.isFetchingNextPage}
              onPress={() => void read.fetchNextPage()}
            />
          )}
        </>
      )}
    </Page>
  );
}
