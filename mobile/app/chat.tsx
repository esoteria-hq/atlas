import { useRef, useState } from "react";
import { ActivityIndicator, ScrollView, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDown,
  Ellipsis,
  ListChecks,
  Square,
  X,
} from "lucide-react-native";
import { useAtlas } from "../src/runtime";
import { Orb } from "../src/brand";
import {
  Button,
  Card,
  Capsule,
  Field,
  IconButton,
  Label,
  Page,
  Problem,
  Row,
} from "../src/ui";
import { Composer, useChats } from "../src/chat";
import { useConversation } from "../src/chat/conversation";
import { ChatMessage, Parts } from "../src/chat/messages";
import { Options } from "../src/chat/options";
import { Question } from "../src/chat/question";

export default function ChatRoute() {
  const { id, text } = useLocalSearchParams<{ id?: string; text?: string }>();
  return id ? <Conversation key={id} id={id} /> : <NewChat text={text} />;
}

function NewChat({ text }: { text?: string }) {
  const { engine, online } = useAtlas();
  const [selected, set] = useState(text);
  const starters = useQuery({
    queryKey: ["chats", "starters"],
    enabled: online,
    queryFn: () => engine.request("starters.today", {}),
    refetchInterval: (query) => (query.state.data?.preparing ? 10000 : false),
  });
  return (
    <Page
      back
      title="New chat"
      footer={<Composer newPage key={selected} initialText={selected} />}
    >
      <View
        style={{
          justifyContent: "center",
          alignItems: "center",
          flexGrow: 1,
          paddingVertical: 32,
          gap: 12,
        }}
      >
        <Orb size={84} />
        <Label strong size={24}>
          Ask Atlas
        </Label>
        <Label tone="muted" style={{ textAlign: "center" }}>
          Ask a question or give Atlas a task.
        </Label>
      </View>
      {starters.data?.from_day.map((start) => (
        <Row
          key={start.words}
          title={start.words}
          detail={start.line}
          onPress={() => set(start.words)}
        />
      ))}
      {starters.data?.to_try.map((start) => (
        <Row
          key={start.starts}
          title={start.label}
          onPress={() => set(start.starts)}
        />
      ))}
    </Page>
  );
}

function Conversation({ id }: { id: string }) {
  const { online, engine } = useAtlas();
  const queries = useQueryClient();
  const { tasks, history, reply, issue, retry } = useConversation(id);
  const chat = useChats().data?.find((s) => s.id === id);
  const title = chat?.title || "Chat";
  const [options, show] = useState(false);
  const [find, search] = useState<string | null>(null);
  const list = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const [away, setAway] = useState(false);
  const jump = () => {
    setAway(false);
    list.current?.scrollToEnd();
  };
  const stop = useMutation({
    mutationFn: async () => {
      await engine.once("session.interrupt", { session_id: id });
      retry();
      void queries.invalidateQueries({ queryKey: ["chats"] });
    },
  });
  const messages =
    history.data?.pages
      .slice()
      .reverse()
      .flatMap((p) => p.messages) ?? [];
  const visible = find
    ? messages.filter((m) => m.text.toLowerCase().includes(find.toLowerCase()))
    : messages;
  const working = !!reply?.running;
  const task = tasks.data?.[0];
  const waiting = tasks.data?.filter(
    (t) =>
      !t.stop_requested &&
      (t.optional_question_id || t.wait_reason === "answer"),
  );
  const details = task
    ? () => router.push({ pathname: "/task", params: { id: task.id } })
    : undefined;
  const line = reply?.line;
  const status = line?.startsWith("is ") ? "Atlas " + line : line || "Working";
  return (
    <Page
      back
      scroll={false}
      title={title}
      right={
        <IconButton
          label="Chat options"
          icon={options ? X : Ellipsis}
          onPress={() => show(!options)}
        />
      }
      footer={
        options ? undefined : (
          <Composer
            sessionId={id}
            disabled={!reply || !!issue}
            onSent={() => {
              jump();
              retry();
            }}
          />
        )
      }
    >
      {options ? (
        <ScrollView
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={{ padding: 18 }}
        >
          <Options
            id={id}
            title={title}
            area={chat && "area" in chat ? chat.area : undefined}
            close={() => show(false)}
            find={() => {
              show(false);
              search("");
            }}
          />
        </ScrollView>
      ) : (
        <>
          {find !== null && (
            <View
              style={{
                flexDirection: "row",
                alignItems: "center",
                marginHorizontal: 18,
              }}
            >
              <Field
                autoFocus
                placeholder="Find in loaded messages"
                accessibilityLabel="Search messages"
                value={find}
                onChangeText={search}
                style={{ flex: 1 }}
              />
              <IconButton
                icon={X}
                label="Close search"
                onPress={() => {
                  search(null);
                  jump();
                }}
              />
            </View>
          )}
          <ScrollView
            ref={list}
            keyboardShouldPersistTaps="handled"
            keyboardDismissMode="interactive"
            scrollEventThrottle={100}
            onScroll={({
              nativeEvent: { contentOffset, layoutMeasurement, contentSize },
            }) =>
              setAway(
                contentSize.height -
                  layoutMeasurement.height -
                  contentOffset.y >
                  120,
              )
            }
            onContentSizeChange={() => {
              if (!away && find === null)
                list.current?.scrollToEnd({ animated: false });
            }}
            onLayout={() => {
              if (!away && find === null)
                list.current?.scrollToEnd({ animated: false });
            }}
            contentContainerStyle={{ padding: 18, gap: 18 }}
          >
            <Problem error={issue} retry={retry} />
            <Problem
              error={history.error}
              retry={() => void history.refetch()}
            />
            {history.isLoading && <ActivityIndicator />}
            {!online && !history.data && (
              <Label tone="muted">Reconnect to load this conversation.</Label>
            )}
            {history.hasNextPage && (
              <Button
                title="Load older messages"
                busy={history.isFetchingNextPage}
                disabled={!online}
                onPress={() => void history.fetchNextPage()}
              />
            )}
            {!!find && (
              <Label tone="muted">
                {visible.length} matches in loaded messages
              </Label>
            )}
            {visible.map((m) => (
              <ChatMessage key={m.id} message={m} id={id} running={working} />
            ))}
            {find === null && (
              <>
                {reply?.running && (
                  <>
                    <Parts id={id} parts={reply.parts} />
                    {Object.entries(reply.streaming).map(([key, text]) => (
                      <Label key={key} selectable size={17}>
                        {text}
                      </Label>
                    ))}
                    <Capsule title={status}>
                      <Card>
                        {task && (
                          <Row
                            title={task.description || task.instruction}
                            detail="Task details"
                            icon={ListChecks}
                            onPress={details}
                          />
                        )}
                        <Button
                          icon={Square}
                          title="Stop"
                          disabled={!online}
                          busy={stop.isPending}
                          onPress={() => stop.mutate()}
                        />
                      </Card>
                    </Capsule>
                  </>
                )}
                {!working && task && (
                  <Row
                    icon={ListChecks}
                    title="Task details"
                    detail={task.held_line || task.status_line || task.status}
                    onPress={details}
                  />
                )}
                {waiting?.map((t) => (
                  <Question key={t.id} task={t} />
                ))}
                {reply?.error && <Label tone="error">{reply.error}</Label>}
                <Problem error={stop.error} />
                <Problem
                  error={tasks.error}
                  retry={() => void tasks.refetch()}
                />
              </>
            )}
          </ScrollView>
          {away && find === null && (
            <Button
              title="Jump to latest"
              icon={ArrowDown}
              style={{ alignSelf: "center", marginBottom: 6 }}
              onPress={jump}
            />
          )}
        </>
      )}
    </Page>
  );
}
