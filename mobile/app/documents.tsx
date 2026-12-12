import { useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { FolderOpen } from "lucide-react-native";
import { Page, Field, Label, IconButton } from "../src/ui";
import { Filters, Load, useLibrary, DocumentEntry } from "../src/collections";
import { category, matches } from "../src/library";

const groups = {
  all: "Everything",
  morning: "Morning briefs",
  meeting: "Meetings",
  routine: "Routine reports",
  document: "From your chats",
  atlas: "From Atlas",
};
export default function Documents() {
  const library = useLibrary();
  const [words, search] = useState("");
  const [group, select] = useState<keyof typeof groups>("all");
  const rows = library.data?.filter(
    (d) =>
      (group === "all" || category(d.kind) === group) &&
      matches(words, d.title, d.preview, d.file_name, d.made_in),
  );
  return (
    <Page
      back
      title="Documents"
      refresh={() => void library.refetch()}
      refreshing={library.isRefetching}
      right={
        <IconButton
          icon={FolderOpen}
          label="Files"
          onPress={() => router.push("/files")}
        />
      }
    >
      <Field
        value={words}
        onChangeText={search}
        placeholder="Find a document"
        clearButtonMode="while-editing"
      />
      <Filters items={groups} current={group} onSelect={select} />
      <Load read={library} />
      {rows?.length === 0 && (
        <Label tone="muted">
          {words
            ? "No matching documents."
            : "Nothing here yet. Briefs, reports and documents from chats will appear here."}
        </Label>
      )}
      <View>
        {rows?.map((d) => (
          <DocumentEntry key={d.id} {...d} />
        ))}
      </View>
    </Page>
  );
}
