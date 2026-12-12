import { useState } from "react";
import { ActivityIndicator } from "react-native";
import { router } from "expo-router";
import { useInfiniteQuery, useMutation } from "@tanstack/react-query";
import { Undo2 } from "lucide-react-native";
import type {
  RolodexPageEntry,
  RolodexChange,
} from "../../../desktop/src/contract/generated";
import { useAtlas } from "../runtime";
import { answerOf } from "../engine";
import { Label, Button, Page, Card, Problem, Field } from "../ui";
import { candidates } from "./model";
import { Results, usePages, useRefresh } from "./shared";

export function History({ path }: { path?: string }) {
  const { online, engine } = useAtlas();
  const [chosen, pick] = useState<RolodexChange>();
  const refresh = useRefresh();
  const history = useInfiniteQuery({
    queryKey: ["rolodex", "history", path],
    enabled: online,
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      engine.request("rolodex.history", { path, limit: 20, skip: pageParam }),
    getNextPageParam: (last, pages) =>
      last.changes.length === 20 ? pages.length * 20 : undefined,
  });
  const undo = useMutation({
    mutationFn: async (change: string) =>
      answerOf(await engine.once("rolodex.undo", { change })),
    onSuccess: () => pick(undefined),
    onSettled: refresh,
  });
  const changes = history.data?.pages.flatMap((page) => page.changes);
  return (
    <Page
      title="Change history"
      back
      refresh={() => void history.refetch()}
      refreshing={history.isRefetching}
    >
      <Problem error={history.error} retry={() => void history.refetch()} />
      {history.isLoading && <ActivityIndicator />}
      {!!changes && !changes.length && (
        <Label tone="muted">No changes recorded yet.</Label>
      )}
      {undo.isSuccess && (
        <Label accessibilityLiveRegion="polite">Change undone.</Label>
      )}
      {changes?.map((change) => (
        <Card key={change.id}>
          <Label tone="muted" size={14}>
            {change.by === "atlas" ? "Atlas" : "You"} ·{" "}
            {new Date(change.at).toLocaleString()}
          </Label>
          <Label strong>{change.why}</Label>
          <Label selectable size={14} tone="secondary">
            {change.paths.join("\n")}
          </Label>
          {chosen?.id === change.id ? (
            <>
              <Label>
                Undo this change in every affected file, including linked
                records?
              </Label>
              <Problem error={undo.error} />
              <Button
                title="Undo this change"
                primary
                busy={undo.isPending}
                disabled={!online}
                onPress={() => undo.mutate(change.id)}
              />
              <Button
                title="Cancel"
                disabled={undo.isPending}
                onPress={() => pick(undefined)}
              />
            </>
          ) : (
            <Button
              title="Undo"
              icon={Undo2}
              disabled={!online || undo.isPending}
              onPress={() => {
                undo.reset();
                pick(change);
              }}
            />
          )}
        </Card>
      ))}
      {history.hasNextPage && (
        <Button
          title="Older changes"
          busy={history.isFetchingNextPage}
          onPress={() => void history.fetchNextPage()}
        />
      )}
    </Page>
  );
}

export function Merge({ keep }: { keep: RolodexPageEntry }) {
  const { online, engine } = useAtlas();
  const [words, type] = useState("");
  const [selected, pick] = useState<RolodexPageEntry>();
  const read = usePages(keep.kind === "person" ? "all" : "companies", words);
  const refresh = useRefresh();
  const merge = useMutation({
    mutationFn: async (merge_path: string) =>
      answerOf(
        await engine.once("rolodex.merge", {
          keep_path: keep.path,
          merge_path,
        }),
      ),
    onSettled: refresh,
  });
  return (
    <Page title="Merge pages" back>
      {merge.data ? (
        <>
          <Label strong>Merged into {keep.name}.</Label>
          <Label tone="secondary">
            Updated {merge.data.rewritten.length} linked pages. You can undo
            this in change history.
          </Label>
          <Button primary title="Done" onPress={() => router.back()} />
        </>
      ) : selected ? (
        <>
          <Card>
            <Label tone="muted" size={14}>
              Keep
            </Label>
            <Label strong>{keep.name}</Label>
            <Label size={14}>{keep.emails[0] || keep.path}</Label>
            <Label tone="muted" size={14}>
              Merge into this page
            </Label>
            <Label strong>{selected.name}</Label>
            <Label size={14}>{selected.emails[0] || selected.path}</Label>
          </Card>
          <Label>
            Contacts, notes and links move to {keep.name}. You can undo this in
            change history.
          </Label>
          <Problem error={merge.error} />
          <Button
            primary
            title="Merge pages"
            busy={merge.isPending}
            disabled={!online}
            onPress={() => merge.mutate(selected.path)}
          />
          <Button
            title="Cancel"
            disabled={merge.isPending}
            onPress={() => {
              merge.reset();
              pick(undefined);
            }}
          />
        </>
      ) : (
        <>
          <Label strong size={19}>
            Find a duplicate of {keep.name}
          </Label>
          <Field
            accessibilityLabel="Find duplicate"
            value={words}
            placeholder="Search by name"
            onChangeText={type}
          />
          <Results
            read={read}
            entries={candidates(keep, read.pages)}
            pick={pick}
          />
        </>
      )}
    </Page>
  );
}
