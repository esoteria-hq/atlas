import { useState } from "react";
import { Pressable, Image, View } from "react-native";
import { useQuery } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import {
  Clock,
  Presentation,
  Image as ImageIcon,
  Table,
  FileText,
  LayoutGrid,
  Play,
  Plus,
  Globe,
  MessagesSquare,
} from "lucide-react-native";
import type { ArtifactView } from "../../desktop/src/contract/generated";
import { sizeOf } from "../../desktop/src/renderer/lib/extras-words";
import {
  Button,
  Card,
  Field,
  IconButton,
  Label,
  Page,
  Row,
  Section,
} from "../src/ui";
import { useColors } from "../src/theme";
import { useAtlas } from "../src/runtime";
import { picture } from "../src/export-file";
import { useFiles, Filters, Load } from "../src/collections";
import { matches, when } from "../src/library";
import { gallery, owner } from "../src/make/model";
import { stateOf, useProjects } from "../src/make/jobs";
import { Create } from "../src/make/create";

const tiles = {
  deck: [Presentation, "Decks"],
  picture: [ImageIcon, "Pictures"],
  document: [FileText, "Documents"],
  sheet: [Table, "Sheets"],
  canvas: [LayoutGrid, "Canvases"],
  video: [Play, "Videos"],
} as const;
type Kind = keyof typeof tiles;
const openFile = (id: string) =>
  router.push({ pathname: "/file", params: { id } });
const openChat = (id: string) =>
  router.push({ pathname: "/chat", params: { id } });
function Cover({ file, kind }: { file: ArtifactView; kind: Kind }) {
  const { online, engine } = useAtlas();
  const c = useColors();
  const preview = useQuery({
    queryKey: ["documents", "cover", file.id, file.digest],
    enabled: online && file.kind === "image" && file.size < 2 * 1024 * 1024,
    queryFn: () => picture(engine, file),
    staleTime: Infinity,
    gcTime: 30000,
  });
  const [Icon] = tiles[kind];
  return (
    <View
      style={{
        aspectRatio: 1.55,
        backgroundColor: c.fill,
        justifyContent: "center",
        alignItems: "center",
        borderRadius: 13,
        overflow: "hidden",
      }}
    >
      {preview.data ? (
        <Image
          source={{ uri: preview.data }}
          style={{ width: "100%", height: "100%" }}
          resizeMode="cover"
        />
      ) : (
        <Icon color={c.secondary} size={34} strokeWidth={1.4} />
      )}
    </View>
  );
}

export default function Make() {
  const { create, piece } = useLocalSearchParams<{
    create?: string;
    piece?: string;
  }>();
  return create ? <Create /> : <Gallery selected={piece} />;
}
function Gallery({ selected }: { selected?: string }) {
  const { online, engine } = useAtlas();
  const [kind, set] = useState("all");
  const [area, select] = useState("all");
  const [words, search] = useState("");
  const files = useFiles();
  const { read, sites } = useProjects();
  const tasks = useQuery({
    queryKey: ["chats", "studio-tasks"],
    enabled: online,
    queryFn: async () =>
      (await engine.request("task.list", {})).tasks.filter(
        (t) =>
          t.area === "make" &&
          !t.parent_id &&
          !t.superseded &&
          ["running", "ready", "waiting", "failed"].includes(t.status),
      ),
  });
  const all = gallery(files.data?.files ?? [], read.data ?? []);
  const refresh = () => {
    void files.refetch();
    void read.refetch();
    void tasks.refetch();
  };
  if (selected) {
    const piece = all.find(
      (p) => p.id === selected || p.versions.some((v) => v.id === selected),
    );
    return (
      <Page
        back
        title={piece?.latest.name || "Versions"}
        refresh={online ? refresh : undefined}
        refreshing={files.isRefetching}
      >
        <Load read={files} />
        {piece ? (
          <>
            <Cover file={piece.latest} kind={piece.kind} />
            <Button
              title="Open latest version"
              primary
              onPress={() => openFile(piece.latest.id)}
            />
            <Row
              icon={MessagesSquare}
              title="Open the chat"
              onPress={() => openChat(owner(piece.latest))}
            />
            <Section title={"Versions · " + piece.versions.length}>
              {piece.versions.map((v, i) => (
                <Row
                  key={v.id}
                  title={
                    "Version " +
                    (piece.versions.length - i) +
                    (i === 0 ? " · Latest" : "")
                  }
                  detail={when(v.created_at) + " · " + sizeOf(v.size)}
                  onPress={() => openFile(v.id)}
                />
              ))}
            </Section>
          </>
        ) : (
          files.data && <Label>This file is no longer available.</Label>
        )}
      </Page>
    );
  }
  const kinds = Object.fromEntries(all.map((p) => [p.kind, tiles[p.kind][1]]));
  const areas = Object.fromEntries(
    all.flatMap(({ latest: f }) =>
      f.area ? [[f.area, f.area[0].toUpperCase() + f.area.slice(1)]] : [],
    ),
  );
  const category =
    kind in kinds || (kind === "sites" && sites.length) ? kind : "all";
  const where = area in areas ? area : "all";
  const pieces = all.filter(
    (p) =>
      (category === "all" || category === p.kind) &&
      (where === "all" || p.latest.area === where) &&
      matches(words, p.latest.name, p.kind),
  );
  const projects = sites.filter(
    (s) =>
      (category === "all" || category === "sites") &&
      where === "all" &&
      matches(words, s.name, ...s.changes.map((j) => j.title)),
  );
  const unfinished = tasks.data?.filter(
    (t) => !all.some((p) => owner(p.latest) === t.session_id),
  );
  return (
    <Page
      back
      title="Make"
      refresh={online ? refresh : undefined}
      refreshing={files.isRefetching || read.isRefetching}
      right={
        <IconButton
          label="Create"
          icon={Plus}
          onPress={() =>
            router.push({ pathname: "/make", params: { create: "1" } })
          }
        />
      }
    >
      <Load read={files} />
      <Load read={read} />
      <Load read={tasks} />
      {!!unfinished?.length && (
        <Section title="In progress">
          {unfinished.slice(0, 4).map((t) => (
            <Row
              icon={Clock}
              key={t.id}
              title={t.description || t.instruction}
              detail={
                t.status === "failed"
                  ? "Couldn’t finish"
                  : t.status === "waiting"
                    ? "Waiting"
                    : "Working"
              }
              onPress={() =>
                router.push({ pathname: "/task", params: { id: t.id } })
              }
            />
          ))}
        </Section>
      )}
      <Field
        value={words}
        onChangeText={search}
        clearButtonMode="while-editing"
        accessibilityLabel="Find a creation"
        placeholder="Search your work"
      />
      <Filters
        items={{
          all: "All",
          ...kinds,
          ...(sites.length ? { sites: "Sites and apps" } : {}),
        }}
        current={category}
        onSelect={(value) => {
          set(value);
          if (value === "sites") select("all");
        }}
      />
      {Object.keys(areas).length > 0 && category !== "sites" && (
        <Filters
          items={{ all: "All areas", ...areas }}
          current={where}
          onSelect={select}
        />
      )}
      {!!projects.length && (
        <Section title="Sites and apps">
          {projects.map((s) => (
            <Row
              key={s.name}
              title={s.name}
              detail={s.changes[0].title + " · " + stateOf(s.changes[0])}
              icon={Globe}
              onPress={() =>
                router.push({ pathname: "/site", params: { id: s.name } })
              }
            />
          ))}
        </Section>
      )}
      {!!pieces.length && (
        <Section title="Gallery">
          <View
            style={{
              flexDirection: "row",
              flexWrap: "wrap",
              justifyContent: "space-between",
              rowGap: 22,
            }}
          >
            {pieces.map(({ latest: file, kind, versions, id }) => (
              <Pressable
                accessibilityRole="button"
                key={id}
                accessibilityLabel={file.name}
                style={({ pressed }) => ({
                  width: "48%",
                  gap: 6,
                  opacity: pressed ? 0.65 : 1,
                })}
                onPress={() =>
                  router.push({ pathname: "/make", params: { piece: id } })
                }
              >
                <Cover file={file} kind={kind} />
                <Label strong size={15} numberOfLines={2}>
                  {file.name}
                </Label>
                <Label tone="muted" size={13}>
                  {versions.length > 1
                    ? versions.length + " versions"
                    : when(file.created_at)}
                </Label>
              </Pressable>
            ))}
          </View>
        </Section>
      )}
      {files.data && !projects.length && !pieces.length && (
        <Card>
          <Label strong>
            {all.length || sites.length
              ? "No matches"
              : "What would you like to make?"}
          </Label>
          <Label tone="muted">
            {all.length || sites.length
              ? "Try a different search or filter."
              : "Tap + to start a deck, picture, document or sheet."}
          </Label>
        </Card>
      )}
    </Page>
  );
}
