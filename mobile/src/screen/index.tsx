import { useCallback, useEffect, useRef, useState } from "react";
import { ActivityIndicator, AppState, View } from "react-native";
import {
  Stack,
  router,
  useFocusEffect,
  useLocalSearchParams,
} from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Monitor, MonitorOff, RefreshCw, X } from "lucide-react-native";
import type {
  ScreenStateResult,
  ScreenStepEnding,
} from "../../../desktop/src/contract/generated";
import { answerOf, type EngineClient } from "../engine";
import { useAtlas } from "../runtime";
import { Button, Card, IconButton, Label, Page, Problem, Row } from "../ui";
import {
  browserOwner,
  aim,
  canType,
  handBack,
  requestOf,
  stage,
  type Target,
} from "./model";
import { Browser } from "./browser";

type Route = { session?: string; task?: string };
type Step = { key: string; reason: string };
type Screen = {
  owner: string;
  target: Target;
  state: ScreenStateResult;
  step?: Step;
};
type Action = "take" | "show" | ScreenStepEnding;

async function taskTarget(engine: EngineClient, id: string) {
  const { tasks } = await engine.request("task.list", { task_id: id });
  const task = tasks.find((t) => t.id === id && !t.superseded);
  if (!task) throw new Error("This task is no longer available.");
  return task;
}

async function current(
  engine: EngineClient,
  { task, session }: Route,
): Promise<Screen> {
  const lookup = (id: string) => taskTarget(engine, id);
  let selected = task ? await lookup(task) : undefined;
  const owner = selected ? await browserOwner(selected, lookup) : undefined;
  if (
    session &&
    owner &&
    session !== owner.session_id &&
    session !== selected?.session_id
  )
    throw new Error("This screen belongs to another chat.");
  const session_id = owner?.session_id || session;
  if (!session_id) throw new Error("Open a screen from a chat or task.");
  const state = await engine.request("screen.state", {
    session_id,
    task_id: owner?.id ?? null,
  });
  if (!selected && state.task_id) {
    selected = await lookup(state.task_id);
    if ((await browserOwner(selected, lookup)).session_id !== session_id)
      throw new Error("This screen belongs to another chat.");
  }
  const target = aim(
    {
      session_id: selected?.session_id ?? session_id,
      task_id: selected?.id ?? null,
    },
    state,
  );
  let step: Step | undefined;
  if (selected?.status === "waiting" && selected.human_control) {
    step = {
      key: selected.human_control.task_id,
      reason: selected.human_control.reason,
    };
  }
  return { owner: session_id, target, state, step };
}

function leave() {
  router.canGoBack() ? router.back() : router.replace("/");
}

export default function ScreenRoute() {
  const { session, task } = useLocalSearchParams<Route>();
  const { online } = useAtlas();
  const [focused, focus] = useState(false);
  const [active, show] = useState(AppState.currentState !== "background");
  useFocusEffect(
    useCallback(() => {
      focus(true);
      return () => focus(false);
    }, []),
  );
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) =>
      show(state === "active"),
    );
    return () => sub.remove();
  }, []);
  return online && focused && active ? (
    <Live key={JSON.stringify([session, task])} session={session} task={task} />
  ) : (
    <Page back title="Screen">
      <Label>
        Reconnect to check who has control. Atlas waits until you hand back.
      </Label>
    </Page>
  );
}

function Live(route: Route) {
  const { engine } = useAtlas();
  const client = useQueryClient();
  const insets = useSafeAreaInsets();
  const [pending, wait] = useState<Action>();
  const [notice, tell] = useState("");
  const [error, warn] = useState<unknown>();
  const [confirm, askClose] = useState(false);
  const lock = useRef(false);
  const read = useQuery({
    queryKey: ["screen", route.session ?? null, route.task ?? null],
    queryFn: () => current(engine, route),
    refetchInterval: pending ? false : 2000,
    gcTime: 0,
    staleTime: 0,
  });
  const screen = read.data;
  const session_id = screen?.owner;
  const request = useQuery({
    queryKey: ["screen", "request", session_id],
    enabled: !!session_id && !route.task,
    gcTime: 0,
    queryFn: async () => {
      if (!session_id) return null;
      const [history, { endings }] = await Promise.all([
        engine.request("session.history", { session_id, turns: 1 }),
        engine.request("screen.endings", { session_id }),
      ]);
      const latest = history.messages.at(-1);
      if (!latest || latest.role !== "atlas") return null;
      const requested = requestOf(latest.parts, endings);
      return requested
        ? { key: requested.tool_call_id, reason: requested.reason }
        : null;
    },
  });
  useEffect(() => {
    if (!session_id) return;
    return engine.onSession(session_id, (event) => {
      if (
        event.type === "computer.update" ||
        event.type === "screen.requested" ||
        event.type === "message.complete"
      )
        void client.invalidateQueries({ queryKey: ["screen"] });
    });
  }, [engine, client, session_id]);
  if (!screen || read.isError)
    return (
      <Page back title="Screen">
        {read.isError ? (
          <Problem error={read.error} retry={() => void read.refetch()} />
        ) : (
          <ActivityIndicator />
        )}
      </Page>
    );
  const { target, state } = screen;
  const step = screen.step ?? request.data;
  const held = state.holder === "rep";
  const browser = state.browser === "atlas_chrome";
  const none = state.browser === "none";
  const computer = state.computer;
  const waiting = !!step || !!state.ask;
  const title = browser
    ? "Atlas’s browser"
    : none
      ? "Screen"
      : "Cloud computer";
  const change = async (action: Action) => {
    if (lock.current) return;
    lock.current = true;
    wait(action);
    warn(undefined);
    tell("");
    try {
      const fresh = await current(engine, route);
      const latest =
        step && !screen.step
          ? await request.refetch({ throwOnError: true })
          : null;
      if (
        (latest && latest.data?.key !== step?.key) ||
        fresh.target.session_id !== target.session_id ||
        fresh.state.holder !== state.holder ||
        fresh.state.ask !== state.ask ||
        fresh.state.browser !== state.browser ||
        fresh.target.task_id !== target.task_id ||
        fresh.step?.key !== screen.step?.key
      )
        throw new Error(
          "The screen changed. Check who has control and try again.",
        );
      if (action === "take")
        answerOf(await engine.once("screen.take_over", target));
      else if (action === "show")
        answerOf(await engine.once("screen.show", target));
      else {
        const answer = answerOf(
          await engine.once(
            "screen.hand_back",
            handBack(target, state.ask ?? step?.key ?? null, action),
          ),
        );
        askClose(false);
        if (answer.continuation === "refused")
          warn(
            new Error(
              "Control returned to Atlas. The task couldn’t resume. Check its details.",
            ),
          );
        else if (action === "closed") leave();
        else
          tell(
            action === "skipped"
              ? "Step skipped."
              : "Control returned to Atlas.",
          );
      }
    } catch (e) {
      warn(e);
    } finally {
      await client.invalidateQueries({ queryKey: ["screen"] });
      void client.invalidateQueries({ queryKey: ["chats"] });
      void client.invalidateQueries({ queryKey: ["tasks"] });
      lock.current = false;
      wait(undefined);
    }
  };
  const action = (value: Action, title: string, primary = false) => (
    <Button
      title={title}
      primary={primary}
      busy={pending === value}
      disabled={!!pending}
      onPress={() => void change(value)}
      style={{ flex: 1 }}
    />
  );
  const close = () => (held ? askClose(true) : leave());
  return (
    <Page
      title={title}
      scroll={!browser}
      right={
        <View style={{ flexDirection: "row" }}>
          <IconButton
            label="Check screen"
            icon={RefreshCw}
            disabled={!!pending}
            onPress={() => {
              tell("");
              warn(undefined);
              void client.invalidateQueries({ queryKey: ["screen"] });
            }}
          />
          <IconButton
            label="Close screen"
            icon={X}
            disabled={!!pending}
            onPress={close}
          />
        </View>
      }
      footer={
        <View style={{ gap: 8, paddingBottom: insets.bottom }}>
          <Problem error={error} />
          {!!notice && (
            <Label accessibilityLiveRegion="polite" size={14}>
              {notice}
            </Label>
          )}
          {held && confirm ? (
            <Card>
              <Label strong>Close and return control?</Label>
              <Label size={15} tone="muted">
                Atlas will check where you left off.
              </Label>
              <View style={{ flexDirection: "row", gap: 8 }}>
                <Button
                  title="Stay"
                  disabled={!!pending}
                  onPress={() => askClose(false)}
                  style={{ flex: 1 }}
                />
                {action("closed", "Close screen", true)}
              </View>
            </Card>
          ) : (
            <>
              <Label size={14} tone="secondary">
                {held
                  ? state.shown
                    ? "You have control in the window on your computer."
                    : "You have control. Atlas waits until you hand back."
                  : none
                    ? "No browser is connected."
                    : state.shown
                      ? "The browser is open on your computer."
                      : browser
                        ? "Watching only. Take over to tap, scroll and type."
                        : "Use Atlas on your computer to watch or take over the full desktop."}
              </Label>
              {(held || waiting || browser) && (
                <View style={{ flexDirection: "row", gap: 8 }}>
                  {waiting && action("skipped", "Skip")}
                  {(held || waiting) &&
                    action("done", waiting ? "I’m done" : "Hand back", true)}
                  {!held && browser && action("take", "Take over", !waiting)}
                </View>
              )}
            </>
          )}
        </View>
      }
    >
      <Stack.Screen options={{ gestureEnabled: !held && !pending }} />
      <View
        style={{
          gap: 10,
          ...(browser
            ? { flex: 1, paddingHorizontal: 14, paddingBottom: 8 }
            : {}),
        }}
      >
        {!!step && (
          <Card>
            <Label strong>Atlas needs you</Label>
            <Label numberOfLines={4} size={15}>
              {step.reason}
            </Label>
          </Card>
        )}
        {browser ? (
          <Browser
            key={target.task_id ?? "current"}
            target={target}
            control={canType(state) && !pending && !confirm}
          />
        ) : (
          <Card>
            <Row
              icon={none ? MonitorOff : Monitor}
              title={
                none
                  ? "No browser available"
                  : computer
                    ? stage(computer.lifecycle)
                    : "No recent activity"
              }
              detail={computer?.text}
            />
            {!!computer?.page_title && <Label>{computer.page_title}</Label>}
            {!none && computer?.lifecycle === "ready" && (
              <Label size={14} tone="muted">
                {computer.route === "mac"
                  ? "Browsing through your Mac"
                  : "Browsing from the cloud"}
              </Label>
            )}
          </Card>
        )}
        {browser && !state.shown && !held && (
          <Button
            title="Open on computer"
            icon={Monitor}
            busy={pending === "show"}
            disabled={!!pending}
            onPress={() => void change("show")}
          />
        )}
      </View>
    </Page>
  );
}
