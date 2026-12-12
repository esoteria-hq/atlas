import { ShareViaAtlas, Sharing } from "../src/sharing/Sharing";
import { Reading } from "../src/reading";
import { useState } from "react";
import { Image, ScrollView, View, Linking } from "react-native";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import { Share, Cloud, MessagesSquare } from "lucide-react-native";
import { sizeOf } from "../../desktop/src/renderer/lib/extras-words";
import type { ArtifactView } from "../../desktop/src/contract/generated";
import { Page, Card, Label, Row, Problem, Button, Section } from "../src/ui";
import { Load } from "../src/collections";
import { when } from "../src/library";
import { useAtlas } from "../src/runtime";
import { answerOf } from "../src/engine";
import { picture, exportFile } from "../src/export-file";
import { useColors } from "../src/theme";

function Reader({ file }: { file: ArtifactView }) {
  const { engine, online } = useAtlas();
  const client = useQueryClient();
  const c = useColors();
  const { id } = file;
  const [confirm, ask] = useState(false);
  const preview = useQuery({
    queryKey: ["documents", "preview", id, file.digest],
    enabled: online,
    queryFn: async () => {
      if (file.kind === "image") return { image: await picture(engine, file) };
      if (/\.(xlsx?|csv|ods)$/i.test(file.name))
        return engine.request("artifact.sheets", { id });
      if (file.kind === "video" || file.media_type.startsWith("audio/"))
        return null;
      return engine.request("artifact.text", { id });
    },
  });
  const share = useMutation({ mutationFn: () => exportFile(engine, file) });
  const save = useMutation({
    mutationFn: async () => {
      const result = answerOf(
        await engine.once("artifact.save_to_drive", { id }),
      );
      if (!result.place)
        throw new Error(
          result.refused === "no_drive"
            ? "Connect a drive first."
            : "Atlas couldn't save this file. Try again.",
        );
      return result.place;
    },
  });
  const remove = useMutation({
    mutationFn: async () => {
      if (!answerOf(await engine.once("artifact.delete", { id })).deleted)
        throw new Error("Atlas couldn't delete this file.");
      void client.invalidateQueries({ queryKey: ["documents"] });
      if (router.canGoBack()) router.back();
      else router.replace("/files");
    },
  });
  const data = preview.data;
  return (
    <>
      <Label size={22} strong>
        {file.name}
      </Label>
      <Label tone="muted" size={14}>
        {sizeOf(file.size)} · {when(file.created_at)}
      </Label>
      <Load read={preview} />
      {data && "image" in data && (
        <ScrollView maximumZoomScale={5} style={{ height: 340 }}>
          <Image
            style={{ height: 340, width: "100%" }}
            resizeMode="contain"
            source={{ uri: data.image }}
            accessibilityLabel={file.name}
          />
        </ScrollView>
      )}
      {data && "content" in data && (
        <Card>
          {file.kind === "markdown" || file.name.endsWith(".md") ? (
            <Reading text={data.content} />
          ) : (
            <Label selectable>{data.content}</Label>
          )}
          {data.truncated && (
            <Label tone="muted">
              Preview shortened. Save the file to read the rest.
            </Label>
          )}
        </Card>
      )}
      {data &&
        "sheets" in data &&
        data.sheets.map((sheet) => (
          <Section key={sheet.name} title={sheet.name}>
            <ScrollView horizontal>
              <View>
                {sheet.rows.map((row, i) => (
                  <View
                    key={i}
                    style={{
                      flexDirection: "row",
                      backgroundColor: i % 2 ? c.fill : c.bg,
                    }}
                  >
                    {row.map((cell, j) => (
                      <Label
                        selectable
                        key={j}
                        size={14}
                        style={{ padding: 7, width: 132 }}
                      >
                        {cell}
                      </Label>
                    ))}
                  </View>
                ))}
              </View>
            </ScrollView>
            {sheet.truncated && (
              <Label tone="muted">Showing the first rows.</Label>
            )}
          </Section>
        ))}
      <Problem error={share.error || save.error || remove.error} />
      <Button
        title="Share or save to Files"
        disabled={!online}
        busy={share.isPending}
        primary
        icon={Share}
        onPress={() => share.mutate()}
      />
      <ShareViaAtlas id={id} />
      {save.data ? (
        <Row
          title="Open in Drive"
          onPress={() => void Linking.openURL(save.data.url)}
        />
      ) : (
        <Button
          title="Save to cloud drive"
          icon={Cloud}
          disabled={!online}
          busy={save.isPending}
          onPress={() => save.mutate()}
        />
      )}
      <Row
        icon={MessagesSquare}
        title="Open chat"
        onPress={() =>
          router.push({
            pathname: "/chat",
            params: { id: file.root_session_id || file.session_id },
          })
        }
      />
      {confirm ? (
        <Card>
          <Label>Delete {file.name} from Atlas?</Label>
          <Button
            title="Delete from Atlas"
            destructive
            busy={remove.isPending}
            disabled={!online}
            onPress={() => remove.mutate()}
          />
          <Button
            title="Cancel"
            disabled={remove.isPending}
            onPress={() => ask(false)}
          />
        </Card>
      ) : (
        <Button title="Delete file" destructive onPress={() => ask(true)} />
      )}
    </>
  );
}
export default function FilePage() {
  const { id, mode } = useLocalSearchParams<{ id: string; mode?: string }>();
  const { engine, online } = useAtlas();
  const client = useQueryClient();
  const read = useQuery({
    queryKey: ["documents", "file", id],
    enabled: online,
    queryFn: async () => (await engine.request("artifact.get", { id })).file,
  });
  return (
    <Page
      back
      title={mode === "share" ? "Share via Atlas" : "File"}
      refresh={
        mode === "share" && online
          ? () => {
              void client.invalidateQueries({ queryKey: ["shares", id] });
              void read.refetch();
            }
          : undefined
      }
    >
      <Load read={read} />
      {!online && read.data === undefined && (
        <Label>Reconnect to open this file.</Label>
      )}
      {read.data ? (
        mode === "share" ? (
          <Sharing key={id} file={read.data} />
        ) : (
          <Reader key={id} file={read.data} />
        )
      ) : read.data === null ? (
        <Label>This file is no longer available.</Label>
      ) : null}
    </Page>
  );
}
