import { useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { sizeOf } from "../../desktop/src/renderer/lib/extras-words";
import { Page, Field, Label } from "../src/ui";
import { Entry, Load, useFiles } from "../src/collections";
import { matches, when } from "../src/library";
export default function Files() {
  const read = useFiles();
  const [words, search] = useState("");
  const rows = read.data?.files.filter((f) => matches(words, f.name, f.kind));
  return (
    <Page
      back
      title="Files"
      refresh={() => void read.refetch()}
      refreshing={read.isRefetching}
    >
      <Field
        value={words}
        onChangeText={search}
        placeholder="Find a file"
        clearButtonMode="while-editing"
      />
      <Load read={read} />
      {read.data && (
        <Label tone={read.data.warning ? "error" : "muted"} size={14}>
          {sizeOf(read.data.used_bytes)} of {sizeOf(read.data.limit_bytes)} used
        </Label>
      )}
      {rows?.length === 0 && (
        <Label tone="muted">
          {words
            ? "No files match your search."
            : "Files Atlas makes for you will appear here."}
        </Label>
      )}
      <View>
        {rows?.map((f) => (
          <Entry
            key={f.id}
            title={f.name}
            detail={sizeOf(f.size) + " · " + when(f.created_at)}
            onPress={() =>
              router.push({ pathname: "/file", params: { id: f.id } })
            }
          />
        ))}
      </View>
    </Page>
  );
}
