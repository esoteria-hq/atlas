// The main window: one engine connection while it is open, the page sources and navigation.
import { taskNotifications } from "./task-notifications";
import { websiteClock } from "./website-clock";
import { useStore } from "@nanostores/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createElement, Suspense, useEffect, useState } from "react";
import { createEngineClient } from "../api";
import { EngineContext } from "../api/engine-context";
import { PICTURE_KEY } from "../api/finance-picture";
import { useFollowPages } from "../api/followed-pages";
import { useReadPagesOnChange } from "../api/page-changes";
import { useReadPeopleOnChange } from "../api/people";
import { invalidateTeammates, useReadTeammatesOnChange } from "../api/teammates";
import { mainReach } from "../api/sign-in";
import { CrashBoundary } from "../components/crash";
import { useGuardKeys } from "../components/fresh-press-guard";
import { HEALTH_KEY, type HealthAlert } from "../api/health";
import { MODEL_KEY, PROFILE_COSTS } from "../api/model-key";
import { useCheckOnWake } from "../api/wake-checks";
import type { EngineClient } from "../../shared/engine-client";
import type { EngineUpdate } from "../../shared/self-hosting";
import { createChat } from "../store/chat";
import { ConnectorsContext, createConnectorsStore } from "../store/connectors";
import { createJoined, JoinedContext } from "../store/joined";
import {
  createNavigator,
  holdNavigator,
  type Navigator,
  NavigatorContext,
  useNavigator,
} from "../store/nav";
import { createReach, ReachContext } from "../store/reach";
import { createScreen, ScreenContext } from "../store/screen";
import { createMadeFiles } from "../store/made-files";
import { createSidePane, SidePaneContext } from "../store/side-pane";
import { CanvasHostContext, defaultCanvasHost } from "./files/canvas-host";
import { CanvasFrames, CanvasFramesContext, KeptCanvasFrames } from "./files/kept-canvas-frames";
import { createSessionList } from "../store/sessions";
import { useSyncConnection } from "../store/sync-state";
import { createUnsent, useSaveTextOnLeave } from "../store/unsent";
import { createUpdateStore, UpdateContext, useStartUpdates } from "../store/update";
import { useRingsFollowTab } from "../lib/keyboard-focus";
import { useLongFrames } from "../lib/use-long-frames";
import { usePrefetchThisDevice } from "../lib/this-device";
import { useOnePasswordDeviceSync } from "../api/onepassword";
import { useTellOpenChat } from "../lib/use-tell-open-chat";
import { landingPlace } from "./onboarding/landing";
import "./main-window.css";
import { type Decide, DecideContext, type FetchPicture, PictureContext } from "./approvals";
import { ApprovalsContext, createApprovals } from "../store/approvals";
import { setAsideUntilOf } from "../../shared/card-outcome";
import { toastSetAside } from "./cards/set-aside-toast";
import { type AccountTimeZone, TIME_ZONE_KEY } from "../api/settings";
import type { ApprovalCard, RunStatus } from "../../contract/generated";
import { EXECUTIONS } from "../api/executions";
import { sessionFilesKey } from "../api/session-files";
import { answeredNow, ChatContext, type ChatStores } from "./session";
import { PAGES, TAKEOVERS } from "./shell/nav";
import { useEngineUpgradeSync } from "./shell/engine-refresh";
import { ScreenMetaHost } from "./shell/screen-meta";
import { Shell } from "./shell/Shell";
import { UpdateRequired } from "./shell/Updates";
import { setAnswering } from "../store/question-answers";
import { setDecideOffScreen, show, spokenOf } from "../store/voice";
import { NeedsOutside } from "./needs/NeedsOutside";
import { pageLoading, prefetchPages } from "./lazy-page";
import { pageView } from "./window-pages";
import { pageReads, readChatsAhead, readPagesAhead } from "./page-reads";
import { chatCopies } from "../api/chat-pages";
import { type CopyShelf, usePageCopy } from "../api/page-copy";
import { indexedDbShelf } from "../api/page-copy-shelf";

const loadScreenView = () => import("./screen/screen-view");

const RAIL_VIEWS = [...PAGES.map((page) => page.section), "person" as const].map(pageView);

export function MainWindow({
  configure,
  pageCopy,
}: {
  configure?: (engine: EngineClient) => void;
  pageCopy?: CopyShelf | null;
}) {
  useGuardKeys();
  const [engine] = useState(() => {
    const client = createEngineClient();
    configure?.(client);
    client.holdStart();
    return client;
  });
  const [queries] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  );
  const [chatStores] = useState(() => newChatStores(engine, queries));
  const [reach] = useState(() => createReach(engine, mainReach()));
  const [sidePane] = useState(createSidePane);
  const [canvasFrames] = useState(
    () => new CanvasFrames((canvas) => window.atlas.canvases.serve(canvas)),
  );
  const [screen] = useState(() => createScreen(engine, sidePane));
  const [fetchPicture] = useState<FetchPicture>(() => cardPicture(engine));
  const [shelf] = useState(() => (pageCopy === undefined ? indexedDbShelf() : pageCopy));
  const copied = usePageCopy(queries, shelf);
  const [sayBack] = useState(() => (card: ApprovalCard) => {
    const zone = queries.getQueryData<AccountTimeZone | null>(TIME_ZONE_KEY)?.name;
    toastSetAside(setAsideUntilOf(card) ?? 0, zone, () =>
      engine.request("approval.decide", {
        approval_id: card.id,
        decision: "back_now",
        by: "pressed",
      }),
    );
  });
  const [approvals] = useState(() => createApprovals(engine, sayBack, queries));
  const [navigator] = useState(() => createNavigator("home"));
  const [shown] = useState(() =>
    holdNavigator(navigator, (section) => pageLoading(pageView(section))),
  );
  const [joined] = useState(createJoined);
  const [connectors] = useState(createConnectorsStore);
  const [update] = useState(() => createUpdateStore(window.atlas.updates));
  useEffect(() => {
    const bridge = window.atlas.selfHosting;
    let active = true;
    let started = false;
    let stopUpdate: (() => void) | null = null;
    const startNow = () => {
      if (!active || started) return;
      started = true;
      stopUpdate?.();
      stopUpdate = null;
      engine.start();
    };
    const returned = () => {
      if (started) engine.reachable();
    };
    window.addEventListener("online", returned);
    if (!bridge) {
      startNow();
    } else {
      stopUpdate = bridge.onEngineUpdate((state) => {
        if (!holdsInitialSocket(state.phase)) startNow();
      });
      void bridge.engineUpdateNow().then(
        (state) => {
          if (!holdsInitialSocket(state.phase)) startNow();
        },
        () => startNow(),
      );
    }
    return () => {
      active = false;
      stopUpdate?.();
      window.removeEventListener("online", returned);
      engine.close();
    };
  }, [engine]);
  useCheckOnWake(engine);
  useReadPeopleOnChange(engine, queries);
  useReadPagesOnChange(engine, queries);
  useReadTeammatesOnChange(engine, queries, chatStores.sessions.refresh);
  useFollowPages(engine, queries);
  usePrefetchThisDevice(queries);
  useOnePasswordDeviceSync(engine, queries);
  useSyncConnection(engine);
  useEffect(() => {
    setAnswering(engine, {
      refresh: (session, task) => {
        void answeredNow(queries, session, task);
        chatStores.chat.reload(session);
      },
      goesOn: chatStores.chat.goesOn,
    });
    return () => setAnswering(engine, null);
  }, [engine, chatStores, queries]);
  useRingsFollowTab();
  useEffect(() => window.atlas.mainWindow.started?.(), []);
  const [preparingUpdate, setPreparingUpdate] = useState(false);
  useStartUpdates(update);
  useEffect(() => {
    setDecideOffScreen((heard) => {
      const reviewedCard = heard.submission?.reviewedCard;
      if (!reviewedCard) return;
      if (heard.verb === "revise" || heard.verb === "value") return;
      const decision = heard.verb;
      const by = heard.pressed ? "pressed" : "spoken";
      void chatStores.chat.decide(
        heard.target,
        decision,
        by,
        heard.submission?.edits,
        reviewedCard.content_revision ?? 1,
        undefined,
        heard.submission?.draft,
        heard.submission?.allowRecipients,
        spokenOf(heard),
      );
    });
    return () => setDecideOffScreen(null);
  }, [chatStores]);
  useEffect(
    () =>
      window.atlas.updates.onState((state) => {
        if (state.phase !== "failed") return;
        chatStores.unsent.resume();
        setPreparingUpdate(false);
      }),
    [chatStores],
  );
  useEffect(
    () =>
      window.atlas.updates.onPrepare((id) => {
        chatStores.unsent.hold();
        setPreparingUpdate(true);
        chatStores.unsent.flush().then(
          () => window.atlas.updates.prepared(id, null),
          (error: unknown) =>
            window.atlas.updates.prepared(
              id,
              error instanceof Error ? error.message : "Drafts could not be saved.",
            ),
        );
      }),
    [chatStores],
  );
  useSaveTextOnLeave(chatStores.unsent);
  useEffect(() => readMeetingsAgainOnCapture(queries), [queries]);
  // A request whose answer was lost turned out to have landed: every page shown reads again, so
  // what it changed shows (docs/adr/2026-11-09-one-request-key-per-user-intent.md). The money
  // apps are read only as Finance opens or on Read again
  // (docs/adr/2026-11-18-the-round-never-reads-money-apps.md).
  useEffect(
    () =>
      engine.onLanded(
        () =>
          void queries.invalidateQueries({
            predicate: (query) => query.queryKey[0] !== PICTURE_KEY[0],
          }),
      ),
    [engine, queries],
  );

  useEffect(() => taskNotifications(engine, navigator), [engine, navigator]);
  useEffect(() => websiteClock(engine), [engine]);
  const launched = useLaunchTakeovers(navigator);
  useMainNavigation(navigator, reach, launched);
  useTellOpenChat(navigator.$nav);
  useLongFrames(() => navigator.$nav.get().section);
  useEffect(() => (launched ? prefetchPages([loadScreenView], RAIL_VIEWS) : undefined), [launched]);
  useEffect(
    () => (launched ? readPagesAhead(engine, queries, pageReads(engine)) : undefined),
    [launched, engine, queries],
  );
  useEffect(
    () => (launched ? readChatsAhead(engine, queries, chatStores.sessions) : undefined),
    [launched, engine, queries, chatStores],
  );
  const [canvasHost] = useState(() =>
    defaultCanvasHost({
      unsentIn: (session) => chatStores.unsent.get(session),
      put: (session, text) => chatStores.unsent.set(session, text),
      openChat: (session) => navigator.go("session", { id: session }),
    }),
  );
  const decide: Decide = (...decision) =>
    void chatStores.chat.decide(...decision).then((card) => {
      if (decision[1] === "not_now" && card && setAsideUntilOf(card)) sayBack(card);
    });
  if (!launched || !copied) return null;

  return (
    <CrashBoundary label="main window">
      <QueryClientProvider client={queries}>
        <EngineUpgradeSync engine={engine} queries={queries} onUpgrade={approvals.reset} />
        <NavigatorContext value={navigator}>
          <ReachContext value={reach}>
            <ChatContext value={chatStores}>
              <JoinedContext value={joined}>
                <ConnectorsContext value={connectors}>
                  <UpdateContext value={update}>
                    <EngineContext value={engine}>
                      <ApprovalsContext value={approvals}>
                        <DecideContext.Provider value={decide}>
                          <PictureContext.Provider value={fetchPicture}>
                            <ScreenContext value={screen}>
                              <SidePaneContext value={sidePane}>
                                <CanvasFramesContext value={canvasFrames}>
                                  <CanvasHostContext value={canvasHost}>
                                    <ScreenMetaHost>
                                      <UpdateRequired preparing={preparingUpdate}>
                                        <Shell shown={shown}>
                                          <Suspense fallback={null}>
                                            <Page />
                                          </Suspense>
                                        </Shell>
                                        <NeedsOutside />
                                      </UpdateRequired>
                                      <KeptCanvasFrames />
                                    </ScreenMetaHost>
                                  </CanvasHostContext>
                                </CanvasFramesContext>
                              </SidePaneContext>
                            </ScreenContext>
                          </PictureContext.Provider>
                        </DecideContext.Provider>
                      </ApprovalsContext>
                    </EngineContext>
                  </UpdateContext>
                </ConnectorsContext>
              </JoinedContext>
            </ChatContext>
          </ReachContext>
        </NavigatorContext>
      </QueryClientProvider>
    </CrashBoundary>
  );
}

function useLaunchTakeovers(navigator: Navigator): boolean {
  const [launched, setLaunched] = useState(false);
  // eslint-disable-next-line effect-reads/no-restricted-syntax -- where the window opens is settled once, at launch, then follows main's lost permissions
  useEffect(() => {
    let live = true;
    void landingPlace({ askLost: true }).then((place) => {
      if (!live) return;
      if (place !== "home") navigator.replace(place);
      setLaunched(true);
    });
    const stopLost = window.atlas.grants.onLost(() => navigator.go("grants"));
    return () => {
      live = false;
      stopLost();
    };
  }, [navigator]);
  return launched;
}

function useMainNavigation(
  navigator: Navigator,
  reach: ReturnType<typeof createReach>,
  launched: boolean,
) {
  useEffect(() => {
    if (!launched) return;
    let live = true;
    const navigate = () => {
      void window.atlas.mainWindow
        .takeNavigation()
        .then((page) => {
          if (
            !live ||
            !page ||
            TAKEOVERS.includes(navigator.$nav.get().section) ||
            reach.$reach.get() === "signed-out"
          )
            return;
          if (typeof page === "string") return navigator.go(page);
          if (page.section === "settings") return navigator.go("settings", { tab: page.tab });
          if (page.section === "meeting")
            return navigator.go("meeting", { id: page.id, tab: page.tab });
          show(page.card);
          navigator.go(page.section, page.section === "approvals" ? { tab: page.card } : undefined);
        })
        .catch(() => undefined);
    };
    const stop = window.atlas.mainWindow.onNavigate(navigate);
    navigate();
    return () => {
      live = false;
      stop();
    };
  }, [navigator, reach, launched]);
}

function holdsInitialSocket(phase: EngineUpdate["phase"]): boolean {
  return phase === "checking" || phase === "waiting" || phase === "running";
}

function EngineUpgradeSync({
  engine,
  queries,
  onUpgrade,
}: {
  engine: EngineClient;
  queries: QueryClient;
  onUpgrade?: () => void;
}) {
  useEngineUpgradeSync(engine, queries, onUpgrade);
  return null;
}

/** Every view is made once at load, so `createElement` here makes no new component per render. */
function Page() {
  const nav = useStore(useNavigator().$nav);
  return createElement(pageView(nav.section));
}

function newChatStores(engine: EngineClient, queries: QueryClient): ChatStores {
  const copies = chatCopies(queries);
  const sessions = createSessionList(engine, {
    forget: (sessionId) => {
      if (chat.$chat.get().sessionId === sessionId) chat.startNew();
      copies.drop(sessionId);
      void queries.invalidateQueries({ queryKey: EXECUTIONS });
    },
    queries,
  });
  const unsent = createUnsent(window.atlas.drafts);
  const chat = createChat(engine, {
    sessions,
    onActivity: (ended) => {
      sessions.refresh();
      healthAfterRun(queries, ended);
      const open = chat.$chat.get().sessionId;
      if (ended !== undefined) {
        if (open) void queries.invalidateQueries({ queryKey: sessionFilesKey(open) });
        invalidateTeammates(queries);
        void queries.invalidateQueries({ queryKey: PROFILE_COSTS });
        void queries.invalidateQueries({ queryKey: MODEL_KEY });
      }
    },
    onCardLinked: () => void queries.invalidateQueries({ queryKey: EXECUTIONS }),
    copies,
    onUnread: (sessionId, text) => unsent.recover(sessionId, text),
  });
  return {
    sessions,
    chat,
    unsent,
    madeFiles: createMadeFiles(),
  };
}

function healthAfterRun(queries: QueryClient, ended: RunStatus | undefined) {
  if (!ended) return;
  const off = queries.getQueryData<HealthAlert | null>(HEALTH_KEY)?.kind === "model";
  if (ended === "error" || off) void queries.invalidateQueries({ queryKey: HEALTH_KEY });
}

function readMeetingsAgainOnCapture(queries: QueryClient) {
  let last: string | null = null;
  void window.atlas.meetings.state().then(
    (state) => {
      last ??= JSON.stringify(state);
    },
    () => undefined,
  );
  return window.atlas.meetings.onState((state) => {
    const said = JSON.stringify(state);
    if (said === last) return;
    last = said;
    void queries.invalidateQueries({ queryKey: ["meetings"] });
    void queries.invalidateQueries({ queryKey: ["meeting"] });
  });
}

function cardPicture(engine: EngineClient): FetchPicture {
  return (cardId) =>
    engine
      .request("approval.picture", { approval_id: cardId })
      .then(({ jpeg }) => jpeg)
      .catch(() => null);
}
