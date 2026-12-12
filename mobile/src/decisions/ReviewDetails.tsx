import { useMemo, useState } from "react";
import {
  ActivityIndicator,
  Image,
  Modal,
  Platform,
  ScrollView,
  View,
} from "react-native";
import { useQuery, useMutation } from "@tanstack/react-query";
import { randomUUID } from "expo-crypto";
import { Directory, File, FileMode, Paths } from "expo-file-system";
import { shareAsync } from "expo-sharing";
import {
  ChevronDown,
  ChevronUp,
  Mail,
  Paperclip,
  Share,
  X,
} from "lucide-react-native";
import type {
  ApprovalCard,
  CardFile,
  CardFileParams,
  ThreadMessage,
} from "../../../desktop/src/contract/generated";
import {
  drawsPicture,
  sizeOf,
} from "../../../desktop/src/renderer/lib/extras-words";
import { useAtlas } from "../runtime";
import { useColors } from "../theme";
import { safeName } from "../library";
import {
  Button,
  Card,
  IconButton,
  Label,
  Page,
  Problem,
  Row,
  Section,
} from "../ui";
import { Load } from "../collections";
import { attachedBytes, bodyOf, openFirst } from "./details";

type Source = Pick<ApprovalCard, "id" | "content_revision">;
function when(date: string) {
  const value = new Date(date);
  return Number.isNaN(value.getTime())
    ? date
    : value.toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        year: "numeric",
        hour: "numeric",
        minute: "2-digit",
      });
}

function Original({
  card,
  message,
}: {
  card: Source;
  message?: ThreadMessage;
}) {
  const { engine, online } = useAtlas();
  const [pictures, show] = useState(false);
  const [quoted, quote] = useState(false);
  const message_id = message?.message_id ?? null;
  const read = useQuery({
    queryKey: [
      "original",
      card.id,
      card.content_revision,
      message_id,
      pictures,
      quoted,
    ],
    enabled: online,
    gcTime: 0,
    retry: false,
    queryFn: () =>
      engine.request("approval.original", {
        approval_id: card.id,
        message_id,
        pictures,
        quoted,
      }),
  });
  const mail = read.data;
  const blocks = useMemo(() => (mail ? bodyOf(mail.page) : []), [mail]);
  if (!mail) return <Load read={read} />;
  return (
    <>
      <Label strong size={18}>
        {mail.subject || "No subject"}
      </Label>
      <View style={{ gap: 3 }}>
        <Label selectable size={14}>
          {mail.sender}
        </Label>
        {!message && !!mail.date && (
          <Label tone="muted" size={14}>
            {when(mail.date)}
          </Label>
        )}
        {!!mail.to && (
          <Label selectable size={14} tone="muted">
            To {mail.to}
          </Label>
        )}
        {!!mail.cc && (
          <Label selectable size={14} tone="muted">
            Cc {mail.cc}
          </Label>
        )}
      </View>
      {blocks.map((item, i) =>
        "text" in item ? (
          <Label selectable key={i}>
            {item.text}
          </Label>
        ) : (
          <Image
            key={i}
            accessibilityLabel={item.alt || "Embedded picture"}
            resizeMode="contain"
            source={{ uri: item.uri }}
            style={{ width: "100%", height: 220 }}
          />
        ),
      )}
      {!blocks.length && !mail.pictures_left_out && (
        <Label tone="muted">No readable text in this email.</Label>
      )}
      {mail.pictures_left_out > 0 && (
        <View style={{ gap: 8 }}>
          <Label size={14} tone="muted">
            {pictures
              ? "Some pictures couldn’t load."
              : "Loading external pictures may tell the sender you opened their email."}
          </Label>
          <Button
            title={pictures ? "Try pictures again" : "Load pictures"}
            disabled={!online}
            onPress={() => (pictures ? void read.refetch() : show(true))}
          />
        </View>
      )}
      {(quoted || mail.has_quoted) && (
        <Button
          title={quoted ? "Hide quoted email" : "Show quoted email"}
          disabled={!online}
          onPress={() => quote(!quoted)}
        />
      )}
    </>
  );
}

function Thread({ card }: { card: Source }) {
  const { engine, online } = useAtlas();
  const c = useColors();
  const [chosen, select] = useState<string | null>();
  const read = useQuery({
    queryKey: ["thread", card.id, card.content_revision],
    gcTime: 0,
    retry: false,
    enabled: online,
    queryFn: () => engine.request("approval.thread", { approval_id: card.id }),
  });
  if (!read.data) return <Load read={read} />;
  const { messages } = read.data;
  const active = chosen === undefined ? openFirst(messages) : chosen;
  if (!messages.length) return <Label>No email found in this thread.</Label>;
  return (
    <>
      {messages.map((message) => {
        const open = active === message.message_id;
        const Icon = open ? ChevronUp : ChevronDown;
        return (
          <Card key={message.message_id}>
            <Row
              icon={Mail}
              title={
                message.draft
                  ? "Your unsent draft"
                  : message.mine
                    ? "You"
                    : message.sender
              }
              detail={when(message.date)}
              end={<Icon color={c.muted} size={18} />}
              onPress={() => select(open ? null : message.message_id)}
            />
            {open ? (
              <Original card={card} message={message} />
            ) : (
              !!message.preview && (
                <Label numberOfLines={2} size={15} tone="muted">
                  {message.preview}
                </Label>
              )
            )}
          </Card>
        );
      })}
    </>
  );
}

export function Reply({ card }: { card: ApprovalCard }) {
  const { online } = useAtlas();
  const c = useColors();
  const email = card.body.kind === "email.send" ? card.body.email : null;
  const prior = email?.replying_to;
  const [open, show] = useState(false);
  const [thread, all] = useState((prior?.messages ?? 2) > 1);
  if (!email?.thread_id) return null;
  const close = () => {
    show(false);
    all((prior?.messages ?? 2) > 1);
  };
  return (
    <View
      style={{ backgroundColor: c.fill, borderRadius: 12, padding: 12, gap: 8 }}
    >
      <Label strong size={14}>
        {prior?.mine
          ? "Following up on your email"
          : prior
            ? "Replying to " + prior.sender
            : "Replying in a thread"}
      </Label>
      {!!prior?.date && (
        <Label size={13} tone="muted">
          {when(prior.date)}
        </Label>
      )}
      {!!prior?.preview && (
        <Label size={15} numberOfLines={3}>
          {prior.preview}
        </Label>
      )}
      <Button
        icon={Mail}
        disabled={!online}
        title={
          thread
            ? "Show thread" +
              (prior?.messages ? " · " + prior.messages + " emails" : "")
            : prior?.mine
              ? "Show your email"
              : "Show their email"
        }
        onPress={() => show(true)}
      />
      {open && (
        <Modal visible animationType="slide" onRequestClose={close}>
          <Page
            title={thread ? "Email thread" : "Original email"}
            right={<IconButton icon={X} label="Close email" onPress={close} />}
          >
            {!online ? (
              <Label>Reconnect to read this email.</Label>
            ) : thread ? (
              <Thread card={card} />
            ) : (
              <>
                <Card>
                  <Original card={card} />
                </Card>
                <Button title="Show thread" onPress={() => all(true)} />
              </>
            )}
          </Page>
        </Modal>
      )}
    </View>
  );
}

function FilePreview({
  card,
  file,
  index,
  close,
}: {
  card: Source;
  file: CardFile;
  index: number;
  close: () => void;
}) {
  const { online, engine } = useAtlas();
  const c = useColors();
  const params: CardFileParams = {
    approval_id: card.id,
    index,
    name: file.name,
  };
  const preview = useQuery({
    queryKey: ["card-file", card.id, card.content_revision, index, file.name],
    gcTime: 0,
    retry: false,
    enabled: online,
    queryFn: async () => {
      if (/\.(?:png|gif|webp|jpe?g|bmp|heic|heif|tiff?|avif)$/i.test(file.name))
        return engine.request("approval.card_file_picture", params);
      if (/\.xls[xm]?$/i.test(file.name))
        return engine.request("approval.card_file_sheets", params);
      return engine.request("approval.card_file_text", params);
    },
  });
  const share = useMutation({
    mutationFn: async () => {
      const read = (offset: number) =>
        engine.request("approval.card_file", { ...params, offset });
      const name = safeName(file.name);
      if (Platform.OS === "web") {
        const chunks: BlobPart[] = [];
        await attachedBytes(file.size, read, (part) =>
          chunks.push(part.slice().buffer),
        );
        const link = document.createElement("a");
        link.download = name;
        link.href = URL.createObjectURL(
          new Blob(chunks, { type: "application/octet-stream" }),
        );
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 60000);
        return;
      }
      const directory = new Directory(Paths.cache, randomUUID());
      directory.create();
      try {
        const target = new File(directory, name);
        target.create();
        const writer = target.open(FileMode.WriteOnly);
        try {
          await attachedBytes(file.size, read, (piece) =>
            writer.writeBytesSync(piece),
          );
        } finally {
          writer.close();
        }
        await shareAsync(target.uri);
      } finally {
        directory.delete();
      }
    },
  });
  const data = preview.data;
  return (
    <Page
      title="Attachment"
      right={
        <IconButton
          label="Close attachment"
          icon={X}
          onPress={close}
          disabled={share.isPending}
        />
      }
      footer={
        <View style={{ gap: 8, paddingBottom: 16 }}>
          <Problem error={share.error} />
          <Button
            primary
            title="Share or save to Files"
            icon={Share}
            busy={share.isPending}
            disabled={!online}
            onPress={() => share.mutate()}
          />
        </View>
      }
    >
      <Label strong size={20}>
        {file.name}
      </Label>
      {file.size !== null && (
        <Label size={14} tone="muted">
          {sizeOf(file.size)}
        </Label>
      )}
      {!online && <Label>Reconnect to open this attachment.</Label>}
      {preview.isLoading && <ActivityIndicator />}
      {preview.isError && (
        <Card>
          <Label>
            Atlas couldn’t preview this attachment. Save the original to open it
            in another app.
          </Label>
          <Button
            title="Try again"
            disabled={!online}
            onPress={() => void preview.refetch()}
          />
        </Card>
      )}
      {data && "content" in data && (
        <>
          <Label selectable>{data.content || "No readable text."}</Label>
          {data.truncated && (
            <Label size={15} tone="muted">
              Preview shortened. Save the file to read the rest.
            </Label>
          )}
        </>
      )}
      {data && "data" in data && drawsPicture(data.media_type) && (
        <ScrollView maximumZoomScale={5} style={{ height: 350 }}>
          <Image
            accessibilityLabel={file.name}
            source={{ uri: "data:" + data.media_type + ";base64," + data.data }}
            style={{ width: "100%", height: 350 }}
            resizeMode="contain"
          />
        </ScrollView>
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
                        key={j}
                        size={14}
                        selectable
                        style={{ width: 130, padding: 7 }}
                      >
                        {cell}
                      </Label>
                    ))}
                  </View>
                ))}
              </View>
            </ScrollView>
            {sheet.truncated && (
              <Label size={14} tone="muted">
                Showing the first rows.
              </Label>
            )}
          </Section>
        ))}
    </Page>
  );
}

export function Attachment({
  file,
  card,
  index,
  removed,
  toggle,
}: {
  file: CardFile;
  card: Source;
  index: number;
  removed: boolean;
  toggle?: () => void;
}) {
  const { online } = useAtlas();
  const [open, show] = useState(false);
  const close = () => show(false);
  return (
    <View style={{ gap: 6 }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
        <View style={{ flex: 1 }}>
          <Row
            title={file.name}
            icon={Paperclip}
            detail={
              removed
                ? "Removed"
                : file.size === null
                  ? "Attachment"
                  : sizeOf(file.size)
            }
            onPress={removed || !online ? undefined : () => show(true)}
          />
        </View>
        {toggle && (
          <Button title={removed ? "Restore" : "Remove"} onPress={toggle} />
        )}
      </View>
      {!removed &&
        (file.drive_state === "stale" || file.drive_state === "removed") && (
          <Label size={14} tone="secondary">
            Atlas will send its original version.{" "}
            {file.drive_state === "removed"
              ? "This file was removed from your drive."
              : "Your drive couldn’t be read."}
          </Label>
        )}
      {open && (
        <Modal visible animationType="slide" onRequestClose={close}>
          <FilePreview file={file} index={index} card={card} close={close} />
        </Modal>
      )}
    </View>
  );
}
