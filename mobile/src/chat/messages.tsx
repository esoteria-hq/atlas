import { Memo } from "./memo";
import { Reading } from "../reading";
import { useState } from "react";
import { Linking, View, Image, Pressable } from "react-native";
import { router } from "expo-router";
import { useMutation, useQueryClient, useQuery } from "@tanstack/react-query";
import { FileText, Pencil, ThumbsDown, ThumbsUp } from "lucide-react-native";
import type {
  HistoryMessage,
  HistoryPart,
  InfoCard,
  MessageFileView,
  ReplyRating,
  SentFileView,
} from "../../../desktop/src/contract/generated";
import { normalPath } from "../../../desktop/src/renderer/lib/cloud-path";
import { sizeOf } from "../../../desktop/src/renderer/lib/extras-words";
import { Orb } from "../brand";
import { useAtlas } from "../runtime";
import { useColors } from "../theme";
import { Button, Card, Field, IconButton, Label, Problem, Row } from "../ui";
import { submit } from "./send";

function FileCard({
  id,
  file,
  reply,
}: {
  id: string;
  file: MessageFileView | SentFileView;
  reply?: number;
}) {
  const { engine, online } = useAtlas();
  const preview = useMutation({
    mutationFn: async () => {
      if ("id" in file) {
        const params = { session_id: id, file_id: file.id };
        if (file.media_type.startsWith("image/"))
          return engine.request("message_file.picture", params);
        return engine.request("message_file.text", params);
      }
      const result = await engine.request("artifact.list", { session_id: id });
      const found = result.files.find(
        (f) =>
          f.source_path &&
          normalPath(f.source_path) === normalPath(file.path) &&
          (!reply || reply === f.reply_id),
      );
      if (!found)
        throw new Error("Open this file on the computer where Atlas made it.");
      return engine.request("artifact.text", { id: found.id });
    },
  });
  const [shown, set] = useState(false);
  return (
    <Card style={{ paddingVertical: 4 }}>
      <Row
        icon={FileText}
        title={
          "name" in file
            ? file.name
            : file.alt || file.path.split("/").pop() || "Attachment"
        }
        detail={"size" in file ? sizeOf(file.size) : undefined}
        onPress={
          online && !preview.isPending
            ? () => {
                if (!shown) preview.mutate();
                set(!shown);
              }
            : undefined
        }
      />
      {shown && (
        <>
          <Problem error={preview.error} />
          {preview.isPending && <Label tone="muted">Opening…</Label>}
          {preview.data &&
            ("data" in preview.data ? (
              <Image
                source={{
                  uri:
                    "data:" +
                    preview.data.media_type +
                    ";base64," +
                    preview.data.data,
                }}
                resizeMode="contain"
                style={{ height: 210 }}
              />
            ) : (
              <Label selectable size={14}>
                {preview.data.content}
                {preview.data.truncated ? "…" : ""}
              </Label>
            ))}
          <Button title="Close preview" onPress={() => set(false)} />
        </>
      )}
    </Card>
  );
}
function Source({ data }: { data: InfoCard }) {
  const [title, detail] =
    data.kind === "headline"
      ? [data.title, [data.source, data.why]]
      : data.kind === "shipment"
        ? [data.item, [data.carrier, data.status, data.arrival]]
        : [data.name, [data.seller, data.price, data.availability]];
  const open = useMutation({
    mutationFn: async () => Linking.openURL(data.url),
  });
  return (
    <Card>
      <Row
        title={title}
        detail={detail.filter(Boolean).join(" · ")}
        onPress={
          /^https?:\/\//i.test(data.url) ? () => open.mutate() : undefined
        }
      />
      <Problem error={open.error} />
    </Card>
  );
}

// Let the touch area extend into the page gutter while keeping the glyph
// aligned with the message text.
const actionInset = (44 - 16) / 2;
const messageInsets = { marginStart: -actionInset, paddingStart: actionInset };

function Mine({
  text,
  reaction,
  edit,
}: {
  text: string;
  reaction?: string | null;
  edit?: () => void;
}) {
  const c = useColors();
  return (
    <>
      <View
        style={{
          flexDirection: "row-reverse",
          alignItems: "flex-end",
          marginStart: edit ? -actionInset : 0,
        }}
      >
        {!!text && (
          <Pressable
            disabled={!edit}
            accessibilityHint={edit ? "Hold to edit" : undefined}
            onLongPress={edit}
            style={{
              paddingHorizontal: 15,
              paddingVertical: 11,
              flexShrink: 1,
              borderRadius: 18,
              borderBottomRightRadius: 6,
              maxWidth: "89%",
              backgroundColor: c.ink,
            }}
          >
            <Label selectable style={{ color: c.bg }}>
              {text}
            </Label>
          </Pressable>
        )}
        {edit && (
          <IconButton
            variant="edit"
            icon={Pencil}
            label="Edit message"
            onPress={edit}
          />
        )}
      </View>
      {!!reaction && (
        <Label style={{ alignSelf: "flex-end" }}>{reaction}</Label>
      )}
    </>
  );
}

export function Parts({
  id,
  parts,
  reply,
}: {
  id: string;
  parts: HistoryPart[];
  reply?: number;
}) {
  return (
    <>
      {parts.map((p, i) => {
        switch (p.kind) {
          case "text":
            return p.text ? (
              <Label key={i} selectable size={17} style={{ lineHeight: 25 }}>
                {p.text}
              </Label>
            ) : null;
          case "message":
            return (
              <View key={i} style={{ gap: 8 }}>
                {p.voice_memo && p.tool_call_id ? (
                  <Memo
                    key={id + ":" + p.tool_call_id}
                    id={id}
                    call={p.tool_call_id}
                    content={p.content}
                  />
                ) : (
                  !!p.content && <Reading text={p.content} />
                )}
                {[...p.images, ...(p.attachment ? [p.attachment] : [])].map(
                  (file, j) => (
                    <FileCard key={j} file={file} id={id} reply={reply} />
                  ),
                )}
              </View>
            );
          case "approval":
            return (
              <Card key={p.card.id}>
                <Row
                  title={p.card.heading || p.card.summary}
                  detail={
                    p.card.status === "pending"
                      ? "Review decision"
                      : p.card.status
                  }
                  onPress={
                    p.card.status === "pending"
                      ? () =>
                          router.push({
                            pathname: "/approval",
                            params: { id: p.card.id },
                          })
                      : undefined
                  }
                />
              </Card>
            );
          case "correction":
            return (
              <View key={i} style={{ gap: 8 }}>
                {p.files?.map((file) => (
                  <FileCard key={file.id} id={id} file={file} />
                ))}
                <Mine text={p.text} reaction={p.reaction} />
              </View>
            );
          case "info_cards":
          case "tool":
            return (p.kind === "info_cards" ? p.cards : p.info_cards)?.map(
              (card, j) => <Source key={i + "-" + j} data={card} />,
            );
          case "screen_request":
            return (
              <Card key={i}>
                <Label strong>Atlas needs your help</Label>
                <Label>{p.reason}</Label>
                <Button
                  title="Open screen"
                  onPress={() =>
                    router.push({
                      pathname: "/screen",
                      params: { session: id },
                    })
                  }
                />
              </Card>
            );
        }
      })}
    </>
  );
}

export function ChatMessage({
  id,
  message: m,
  askedId,
  running,
}: {
  id: string;
  message: HistoryMessage;
  askedId?: number;
  running: boolean;
}) {
  const { online, engine } = useAtlas();
  const queries = useQueryClient();
  const [editing, set] = useState(false);
  const [words, change] = useState(m.text);
  const edit = useMutation({
    mutationFn: async () => {
      const ids = m.files?.map((f) => f.id) ?? [];
      await submit(engine, id, words.trim(), ids, async () => ids, m.id);
      set(false);
      void queries.invalidateQueries({ queryKey: ["chats"] });
    },
  });
  const rate = useMutation({
    mutationFn: async (rating: ReplyRating) => {
      if (askedId === undefined) return;
      await engine.once("reply.rate", {
        session_id: id,
        message_id: askedId,
        rating: m.rating === rating ? null : rating,
      });
      void queries.invalidateQueries({ queryKey: ["chats", id, "history"] });
    },
  });
  const canEdit = online && !running && !m.compacted && !m.card;
  if (m.role === "rep")
    return (
      <View style={{ ...messageInsets, gap: 6 }}>
        {m.files?.map((f) => (
          <FileCard key={f.id} id={id} file={f} />
        ))}
        {!!m.card && (
          <Card>
            <Label strong>{m.card.title}</Label>
            <Label>{m.card.summary}</Label>
          </Card>
        )}
        {editing ? (
          <Card>
            <Field
              value={words}
              editable={!edit.isPending}
              multiline
              onChangeText={change}
              accessibilityLabel="Edit message"
            />
            <Label size={14} tone="muted">
              Sending replaces this message and removes everything that came
              after it.
            </Label>
            <Problem error={edit.error} />
            <View style={{ flexDirection: "row", gap: 8 }}>
              <Button
                title="Cancel"
                disabled={edit.isPending}
                onPress={() => {
                  change(m.text);
                  set(false);
                }}
              />
              <Button
                title="Replace and send"
                style={{ flex: 1 }}
                primary
                disabled={!canEdit || !words.trim()}
                busy={edit.isPending}
                onPress={() => edit.mutate()}
              />
            </View>
          </Card>
        ) : (
          <Mine
            text={m.text}
            reaction={m.reaction}
            edit={canEdit ? () => set(true) : undefined}
          />
        )}
      </View>
    );
  const readable = m.parts.some(
    (p) => p.kind === "text" || p.kind === "message",
  );
  return (
    <View style={{ ...messageInsets, gap: 8 }}>
      {readable && (
        <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
          <Orb size={22} />
          <Label strong size={15}>
            Atlas
          </Label>
        </View>
      )}
      <Parts id={id} parts={m.parts} reply={m.id} />
      {m.interrupted && <Label tone="muted">Stopped</Label>}
      {readable && askedId !== undefined && !m.comeback && (
        <View
          style={{
            flexDirection: "row",
            alignItems: "center",
            marginStart: -actionInset,
            marginTop: -8,
          }}
        >
          <IconButton
            variant="feedback"
            selected={m.rating === "up"}
            icon={ThumbsUp}
            label="Helpful"
            disabled={!online || rate.isPending}
            onPress={() => rate.mutate("up")}
          />
          <IconButton
            variant="feedback"
            selected={m.rating === "down"}
            icon={ThumbsDown}
            label="Not helpful"
            disabled={!online || rate.isPending}
            onPress={() => rate.mutate("down")}
          />
          {m.rating && (
            <Label tone="muted" size={13} style={{ flexShrink: 1 }}>
              {m.rating === "up" ? "Helpful" : "Not helpful"}
            </Label>
          )}
        </View>
      )}
      <Problem error={rate.error} />
    </View>
  );
}
