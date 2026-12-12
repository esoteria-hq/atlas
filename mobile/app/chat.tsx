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
import { answerOf } from "../src/engine";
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
  usePageInset,
} from "../src/ui";
import { Composer, useChats } from "../src/chat";
import { useConversation } from "../src/chat/conversation";
import { ChatMessage, Parts } from "../src/chat/messages";
import { Options } from "../src/chat/options";
import { Question } from "../src/chat/question";
import {
  readingPosition,
  type ScrollChange,
  type ScrollPosition,
} from "../src/chat/scroll";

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
  const inset = usePageInset();
  const queries = useQueryClient();
  const { unavailable, tasks, history, reply, issue, retry } =
    useConversation(id);
  const chat = useChats().data?.find((s) => s.id === id);
  const title = chat?.title || "Chat";
  const [options, show] = useState(false);
  const [find, search] = useState<string | null>(null);
  const list = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const [away, setAway] = useState(false);
  const reading = useRef<ScrollPosition | null>(null);
  const updateScroll = (change: ScrollChange) => {
    reading.current = readingPosition(reading.current, change);
    setAway(reading.current !== null);
    if (!reading.current && !("offset" in change) && find === null)
      list.current?.scrollToEnd({ animated: false });
  };
  const jump = () => {
    reading.current = null;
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
  const visible = messages
    .map((message, index) => ({ message, asked: messages[index - 1] }))
    .filter(
      ({ message }) =>
        !find || message.text.toLowerCase().includes(find.toLowerCase()),
    );
  const working = !!reply?.running;
  const task = tasks.data?.[0];
  const recover = useMutation({
    mutationFn: async (task_id: string) => {
      const result = answerOf(await engine.once("task.continue", { task_id }));
      if (!result.accepted)
        throw new Error("Open Task details to check what Atlas needs.");
      retry();
      await queries.invalidateQueries({ queryKey: ["chats"] });
    },
  });
  if (unavailable)
    return (
      <Page back title="Chat">
        <Label tone="secondary">This chat is no longer available.</Label>
      </Page>
    );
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
        <View style={{ display: options ? "none" : "flex" }}>
          <Composer
            sessionId={id}
            disabled={!reply || !!issue}
            onSent={() => {
              jump();
              retry();
            }}
          />
        </View>
      }
    >
      {options ? (
        <ScrollView
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={{
            paddingHorizontal: inset,
            paddingVertical: 14,
          }}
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
                marginHorizontal: inset,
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
                variant="secondary"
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
              updateScroll({
                contentHeight: contentSize.height,
                viewportHeight: layoutMeasurement.height,
                offset: contentOffset.y,
              })
            }
            onContentSizeChange={(_, contentHeight) =>
              updateScroll({ contentHeight })
            }
            onLayout={({ nativeEvent: { layout } }) =>
              updateScroll({ viewportHeight: layout.height })
            }
            contentContainerStyle={{
              paddingHorizontal: inset,
              paddingVertical: 14,
              gap: 14,
            }}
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
            {visible.map(({ message: m, asked }) => (
              <ChatMessage
                key={m.id}
                message={m}
                askedId={asked?.role === "rep" ? asked.id : undefined}
                id={id}
                running={working}
              />
            ))}
            {find === null && (
              <>
                {reply?.running && (
                  <>
                    <Parts id={id} parts={reply.parts} />
                    {Object.entries(reply.streaming).map(([key, text]) => (
                      <Label
                        key={key}
                        selectable
                        size={17}
                        style={{ lineHeight: 25 }}
                      >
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
                {!working && task?.status === "failed" && (
                  <Card>
                    <Label strong size={18}>
                      Atlas couldn’t finish
                    </Label>
                    <Label>
                      {task.result.trim() ||
                        reply?.error ||
                        "Your message is saved. Try again or send a follow-up."}
                    </Label>
                    <Problem error={recover.error} />
                    <View style={{ flexDirection: "row", gap: 8 }}>
                      <Button
                        title="Task details"
                        onPress={details!}
                        style={{ flex: 1 }}
                      />
                      <Button
                        primary
                        title="Try again"
                        disabled={!online}
                        busy={recover.isPending}
                        onPress={() => recover.mutate(task.id)}
                        style={{ flex: 1 }}
                      />
                    </View>
                  </Card>
                )}
                {!working && task && task.status !== "failed" && (
                  <Row
                    icon={ListChecks}
                    title="Task details"
                    detail={
                      task.held_line ||
                      task.status_line ||
                      task.status[0].toUpperCase() + task.status.slice(1)
                    }
                    onPress={details}
                  />
                )}
                {waiting?.map((t) => (
                  <Question key={t.id} task={t} />
                ))}
                {reply?.error && task?.status !== "failed" && (
                  <Label tone="error">{reply.error}</Label>
                )}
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
