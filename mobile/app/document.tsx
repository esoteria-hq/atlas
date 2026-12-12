import { ShareViaAtlas } from "../src/sharing/Sharing";
import { Reading } from "../src/reading";
import { useEffect, useState } from "react";
import { View, Share } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  FileText,
  MessagesSquare,
  Share as ShareIcon,
} from "lucide-react-native";
import { useAtlas } from "../src/runtime";
import { answerOf } from "../src/engine";
import {
  Page,
  Row,
  Label,
  Card,
  IconButton,
  Section,
  Field,
  Button,
  Problem,
} from "../src/ui";
import { Load } from "../src/collections";
import { when } from "../src/library";

export default function Document() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { engine, online } = useAtlas();
  const client = useQueryClient();
  const page = { kind: "document" as const, id };
  const [input, type] = useState("");
  const read = useQuery({
    queryKey: ["documents", "one", id],
    enabled: online,
    meta: { cache: true },
    queryFn: async () =>
      (await engine.request("document.get", { id })).document ?? null,
  });
  const doc = read.data;
  useEffect(() => {
    if (!online || !doc || doc.read_at) return;
    void engine
      .once("document.read", { id })
      .then(answerOf)
      .then(() => client.invalidateQueries({ queryKey: ["documents", "list"] }))
      .catch(() => {});
  }, [id, online, engine, client, doc]);
  const history = useQuery({
    queryKey: ["documents", "history", id],
    enabled: online && !!doc,
    queryFn: () => engine.request("page.history", { page }),
  });
  const send = useMutation({
    mutationFn: async () =>
      answerOf(await engine.once("page.ask", { page, text: input.trim() })),
    onSuccess: () => {
      type("");
      void history.refetch();
    },
  });
  const share = useMutation({
    mutationFn: async () => {
      if (doc)
        await Share.share({
          title: doc.title,
          message: doc.title + "\n\n" + doc.body,
        });
    },
  });
  const footer = doc ? (
    <View style={{ gap: 8 }}>
      <Problem error={send.error} />
      <View style={{ flexDirection: "row", gap: 8 }}>
        <Field
          style={{ flex: 1 }}
          placeholder="Ask about this document"
          value={input}
          onChangeText={type}
          editable={!send.isPending}
          onSubmitEditing={() => {
            if (online && input.trim() && !send.isPending) send.mutate();
          }}
        />
        <Button
          primary
          title="Ask"
          onPress={() => send.mutate()}
          busy={send.isPending}
          disabled={!online || !input.trim()}
        />
      </View>
    </View>
  ) : null;
  return (
    <Page
      back
      title="Document"
      footer={footer}
      right={
        doc?.body ? (
          <IconButton
            icon={ShareIcon}
            label="Share text"
            onPress={() => share.mutate()}
          />
        ) : undefined
      }
    >
      <Load read={read} />
      <Problem error={share.error} />
      {doc === null && (
        <Label tone="muted">This document is no longer available.</Label>
      )}
      {doc && (
        <>
          <Label tone="muted" size={14}>
            {[doc.made_in, when(doc.created_at)].filter(Boolean).join(" · ")}
          </Label>
          <Label strong size={25}>
            {doc.title}
          </Label>
          {!!doc.file_id && (
            <Card>
              <Row
                icon={FileText}
                title={doc.file_name || "Open file"}
                onPress={() =>
                  router.push({
                    pathname: "/file",
                    params: { id: doc.file_id! },
                  })
                }
              />
              <ShareViaAtlas id={doc.file_id} />
            </Card>
          )}
          {!!doc.body && <Reading text={doc.body} />}
          {!!doc.sources?.length && (
            <Section title="Sources">
              <Card style={{ gap: 0, paddingVertical: 4 }}>
                {doc.sources.map((s, i) => (
                  <Row key={i} title={s.title} detail={s.detail} />
                ))}
              </Card>
            </Section>
          )}
          {!!doc.session_id && (
            <Row
              icon={MessagesSquare}
              title="Open chat"
              onPress={() =>
                router.push({
                  pathname: "/chat",
                  params: { id: doc.session_id! },
                })
              }
            />
          )}
          <Load read={history} />
          {history.data?.asks.map((a, i) => (
            <Card key={i}>
              <Label strong>{a.question}</Label>
              <Label selectable>{a.answer}</Label>
            </Card>
          ))}
          {send.data &&
            !history.data?.asks.some((a) => a.answer === send.data.text) && (
              <Card>
                <Label selectable>{send.data.text}</Label>
              </Card>
            )}
        </>
      )}
    </Page>
  );
}
