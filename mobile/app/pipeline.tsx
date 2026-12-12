import { useState } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import { View } from "react-native";
import { List, Users } from "lucide-react-native";
import { useAtlas } from "../src/runtime";
import { Results, usePages } from "../src/records/shared";
import { Load, Filters, Entry } from "../src/collections";
import { Label, Field, Button, Card, Page, Row, Section } from "../src/ui";
import { matches, when } from "../src/library";

export default function Pipeline() {
  const { id } = useLocalSearchParams<{ id?: string }>();
  const { engine, online } = useAtlas();
  const [filter, select] = useState<"deals" | "lists">("deals");
  const [words, type] = useState("");
  const pipeline = usePages("pipeline", words);
  const lists = useQuery({
    queryKey: ["rolodex", "prospects"],
    enabled: online,
    queryFn: async () => (await engine.request("prospect_list.list", {})).lists,
  });
  const current = lists.data?.find((item) => item.id === id);
  const read = useInfiniteQuery({
    queryKey: ["rolodex", "prospects", id],
    enabled: online && !!id,
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      engine.request("prospect_list.rows", {
        list_id: id!,
        offset: pageParam,
        limit: 40,
      }),
    getNextPageParam: (last, pages) => {
      const count = pages.reduce((n, page) => n + page.rows.length, 0);
      return last.rows.length && count < last.total ? count : undefined;
    },
  });
  const rows = read.data?.pages.flatMap((page) => page.rows);
  if (id)
    return (
      <Page back title={current?.name || "Prospects"}>
        <Load read={read} />
        {current && (
          <>
            <Label tone="muted">
              {current.rows} people · {when(current.created_at)}
            </Label>
            {current.columns.map((column) => (
              <Label size={14} key={column.id}>
                {column.id} · {column.filled} of {column.total}
                {column.filling ? " · In progress" : ""}
              </Label>
            ))}
            {current.waiting_card_ids.map((card) => (
              <Row
                key={card}
                title="Review request"
                onPress={() =>
                  router.push({ pathname: "/approval", params: { id: card } })
                }
              />
            ))}
          </>
        )}
        {rows?.map((row) => (
          <Card key={row.row}>
            <Label strong>{row.name}</Label>
            <Label tone="secondary">
              {[row.title, row.company, row.place].filter(Boolean).join(" · ")}
            </Label>
            {!!row.email && <Label selectable>{row.email}</Label>}
            {!!row.phone && <Label selectable>{row.phone}</Label>}
            {row.signal && (
              <Section title={row.signal.question}>
                <Label>{row.signal.answer}</Label>
                <Label tone="muted" size={14}>
                  {row.signal.why}
                </Label>
              </Section>
            )}
          </Card>
        ))}
        {read.hasNextPage && (
          <Button
            title="Show more"
            busy={read.isFetchingNextPage}
            onPress={() => void read.fetchNextPage()}
          />
        )}
      </Page>
    );
  return (
    <Page
      back
      title="Pipeline"
      refresh={() => {
        void pipeline.refetch();
        void lists.refetch();
      }}
      refreshing={pipeline.isRefetching || lists.isRefetching}
    >
      <Filters
        items={{ deals: "Deals", lists: "Prospect lists" }}
        current={filter}
        onSelect={(value) => {
          select(value);
          type("");
        }}
      />
      <Field
        placeholder={filter === "deals" ? "Search pipeline" : "Search lists"}
        value={words}
        onChangeText={type}
      />
      {filter === "deals" ? (
        <Results read={pipeline} />
      ) : (
        <>
          <Load read={lists} />
          {lists.data?.length === 0 && (
            <Card>
              <Row
                icon={Users}
                title="No prospect lists yet"
                detail="Start a list in a sales chat."
              />
            </Card>
          )}
          <View>
            {lists.data
              ?.filter((item) => matches(words, item.name))
              .map((item) => (
                <Entry
                  key={item.id}
                  icon={List}
                  title={item.name}
                  detail={item.rows + " people"}
                  onPress={() =>
                    router.push({
                      pathname: "/pipeline",
                      params: { id: item.id },
                    })
                  }
                />
              ))}
          </View>
          <Button
            title="Start a prospect list"
            primary
            onPress={() =>
              router.push({
                pathname: "/chat",
                params: { text: "Make a prospect list for " },
              })
            }
          />
        </>
      )}
    </Page>
  );
}
