import { useState } from "react";
import { ActivityIndicator } from "react-native";
import { useLocalSearchParams, router } from "expo-router";
import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react-native";
import { useAtlas } from "../src/runtime";
import { useColors } from "../src/theme";
import { Button, Field, Label, Page, Problem } from "../src/ui";
import {
  Editor,
  Feedback,
  MemoryCard,
  useChanges,
} from "../src/memory/actions";
import {
  group,
  keys,
  places,
  titles,
  pointItem,
  type Group,
} from "../src/memory/model";
import {
  Archive,
  Markers,
  MemoryFileView,
  Overview,
  RecentlyLearned,
  Selling,
} from "../src/memory/sections";

export default function Memory() {
  const { tab } = useLocalSearchParams<{ tab?: string }>();
  const section = group(tab);
  return <Screen key={section} section={section} />;
}
function Screen({ section }: { section: Group }) {
  const { online, engine } = useAtlas();
  const c = useColors();
  const [find, type] = useState("");
  const actions = useChanges(() => type(""));
  const file = keys.find((key) => places[key] === section);
  const home = section === "overview";
  const read = useQuery({
    queryKey: ["memory", "files"],
    enabled: online && section !== "markers" && section !== "briefs",
    queryFn: () => engine.request("memory.files", {}),
  });
  const overview = useQuery({
    queryKey: ["memory", "overview"],
    enabled: online && (home || section === "briefs"),
    queryFn: () => engine.request("memory.overview", {}),
  });
  const markers = useQuery({
    queryKey: ["memory", "markers"],
    enabled: online && section === "markers",
    queryFn: () => engine.request("memory.markers", {}),
  });
  const queries = [read, overview, markers].filter((query) => query.isEnabled);
  const refresh = () => queries.forEach((query) => void query.refetch());
  const briefs = overview.data?.points.filter(
    (point) => point.group === "briefs",
  );
  const files = read.data;
  if (actions.panel)
    return (
      <Page
        back
        title={
          {
            add: "Remember",
            forget: "Forget everywhere",
            edit: "Edit memory",
            remove: "Remove from memory",
            unmark: "Remove marker",
          }[actions.panel.type]
        }
      >
        <Editor action={actions.panel} actions={actions} />
      </Page>
    );
  return (
    <Page
      title={titles[section]}
      back
      refresh={online ? refresh : undefined}
      refreshing={queries.some((q) => q.isRefetching)}
      footer={
        home || file ? (
          <Button
            title={home ? "Remember" : "Add a line"}
            icon={Plus}
            primary
            disabled={actions.disabled}
            onPress={() =>
              actions.open({ type: "add", file: file ?? "about", text: "" })
            }
          />
        ) : undefined
      }
    >
      {actions.busy && <ActivityIndicator />}
      <Feedback actions={actions} />
      {!online && (
        <Label tone="muted">Connect to Atlas to read and update memory.</Label>
      )}
      {queries.some((query) => query.isLoading) && <ActivityIndicator />}
      {queries.map((query, i) => (
        <Problem key={i} error={query.error} retry={refresh} />
      ))}
      {!!overview.data?.unavailable.length && (
        <Label tone="error">
          Unable to read {overview.data.unavailable.join(", ")}.
        </Label>
      )}
      {home && (
        <>
          <Field
            accessibilityLabel="Search memory"
            placeholder="Search memory"
            clearButtonMode="while-editing"
            style={{
              backgroundColor: c.fill,
              borderWidth: 0,
              minHeight: 44,
              paddingVertical: 10,
            }}
            value={find}
            onChangeText={type}
          />
          {files && (
            <Overview
              files={files}
              points={overview.data?.points ?? []}
              actions={actions}
              find={find}
            />
          )}
        </>
      )}
      {section === "markers" && markers.data && (
        <Markers markers={markers.data.markers} actions={actions} />
      )}
      {section === "briefs" && briefs && (
        <>
          {!briefs.length && (
            <Label tone="muted">
              Tell Atlas which meetings should get a brief and what to include.
            </Label>
          )}
          {briefs.map((point) => (
            <MemoryCard
              key={point.id}
              item={pointItem(point)}
              actions={actions}
            />
          ))}
          <Button
            title="Change brief preferences"
            onPress={() =>
              router.push({
                pathname: "/chat",
                params: { text: "Update my briefing preferences: " },
              })
            }
          />
        </>
      )}
      {files && file && (
        <MemoryFileView files={files} actions={actions} file={file} />
      )}
      {files && section === "archive" && (
        <Archive files={files} actions={actions} />
      )}
      {files && section === "selling" && (
        <Selling files={files} actions={actions} />
      )}
      {files && section === "recent" && (
        <RecentlyLearned files={files} actions={actions} />
      )}
    </Page>
  );
}
