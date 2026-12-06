// The main window: one engine connection for as long as it is open, whether Atlas can be reached,
// the page sources, navigation, legacy card decisions and task notifications.
import { taskNotifications } from "./task-notifications";
import { websiteClock } from "./website-clock";
import { useStore } from "@nanostores/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createElement, Suspense, useEffect, useState } from "react";
import { createEngineClient } from "../api";
import { EngineContext } from "../api/engine-context";
import { PICTURE_KEY } from "../api/finance-picture";
import { followPages } from "../api/followed-pages";
import { readPagesAgainOnChange } from "../api/page-changes";
import { readPeopleAgainOnChange } from "../api/people";
import { mainReach } from "../api/sign-in";
import { CrashBoundary } from "../components/crash";
import { guardKeys } from "../components/fresh-press-guard";
import { type AtlasSources, type HealthAlert, SourcesContext } from "../api/sources";
import { sourcesFor } from "../api/source-map";
import { checkOnWake } from "../api/wake-checks";
import type { EngineClient } from "../../shared/engine-client";
import { createChat } from "../store/chat";
import { ConnectorsContext, createConnectorsStore } from "../store/connectors";
import { createJoined, JoinedContext } from "../store/joined";
import { createNavigator, type Navigator, NavigatorContext, useNavigator } from "../store/nav";
import { createReach, ReachContext } from "../store/reach";
import { createScreen, ScreenContext } from "../store/screen";
import { createMadeFiles } from "../store/made-files";
import { createSidePane, SidePaneContext } from "../store/side-pane";
import { CanvasHostContext, defaultCanvasHost } from "./files/canvas-host";
import { CanvasFrames, CanvasFramesContext, KeptCanvasFrames } from "./files/kept-canvas-frames";
import { createSessionList } from "../store/sessions";
import { createUnsent, saveTextOnLeave } from "../store/unsent";
import { createUpdateStore, UpdateContext } from "../store/update";
import { ringsFollowTab } from "../lib/keyboard-focus";
import { thisDeviceQuery } from "../lib/this-device";
import { useTellOpenChat } from "../lib/use-tell-open-chat";
import { landingPlace } from "./onboarding/landing";
import { EngineUpdateHold } from "./first-launch";
import "./main-window.css";
import { type Decide, DecideContext, type FetchPicture, PictureContext } from "./approvals";
import { ApprovalsContext, createApprovals } from "../store/approvals";
import { toastSetAside } from "./cards/set-aside-toast";
import { type AccountTimeZone, TIME_ZONE_KEY } from "../api/settings";
import type { ApprovalCard, RunStatus } from "../../contract/generated";
import { HEALTH_KEY } from "../api/health";
import { answeredNow, ChatContext, type ChatStores } from "./session";
import { PAGES, TAKEOVERS } from "./shell/nav";
import { ScreenMetaHost } from "./shell/screen-meta";
import { Shell } from "./shell/Shell";
import { UpdateRequired } from "./shell/Updates";
import { setQuestionAnswerRefresh } from "../store/question-answers";
import { setDecideOffScreen, show, spokenOf } from "../store/voice";
import { NeedsOutside } from "./needs/NeedsOutside";
import { prefetchPages } from "./lazy-page";
import { pageView } from "./window-pages";
import { pageReads, readChatsAhead, readPagesAhead } from "./page-reads";
import { chatCopies } from "../api/chat-pages";
import { type CopyShelf, usePageCopy } from "../api/page-copy";
import { indexedDbShelf } from "../api/page-copy-shelf";

/** noVNC, which only a drawn Screen needs, joins the idle loads. */
const loadScreenView = () => import("./screen/screen-view");

/** The rail's pages and a person's, loaded right after the first paint (`prefetchPages`). */
const RAIL_VIEWS = [...PAGES.map((page) => page.section), "person" as const].map(pageView);

/** Each read from who serves it in this build (`api/source-map.ts`): `bun run dev` or packaged. */
const defaultSources = (engine: EngineClient): AtlasSources =>
  sourcesFor({ engine, build: import.meta.env.DEV ? "dev" : "packaged" });

/** `sources`: the data behind each page, given the window's engine (a test passes its own).
 * `pageCopy`: where the page copy is kept; IndexedDB unless a test gives its own, or none. */
export function MainWindow({
  sources = defaultSources,
  pageCopy,
}: {
  sources?: (engine: EngineClient) => AtlasSources;
  pageCopy?: CopyShelf | null;
}) {
  // A key that acts takes only a fresh press, everywhere in the window.
  useEffect(() => guardKeys(window), []);
  const [engine] = useState(createEngineClient);
  const [pageSources] = useState(() => sources(engine));
  // A read that fails isn't retried on a timer: the page says so, and it reads again when Atlas is
  // back (useReachChanges) or the rep presses Try again.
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
  const fetchPicture = useCardPicture(engine);
  const [shelf] = useState(() => (pageCopy === undefined ? indexedDbShelf() : pageCopy));
  const copied = usePageCopy(queries, shelf);
  // A card the user set aside: the toast says when it is back, and its Undo brings it back now.
  // Its keys read the user's time zone (useRepZone) before its Not now is pressed.
  const [sayBack] = useState(() => (card: ApprovalCard) => {
    const zone = queries.getQueryData<AccountTimeZone | null>(TIME_ZONE_KEY)?.name;
    toastSetAside(card.set_aside_until ?? 0, zone, () =>
      engine.request("approval.decide", {
        approval_id: card.id,
        decision: "back_now",
        by: "pressed",
      }),
    );
  });
  const [approvals] = useState(() => createApprovals(engine, sayBack, queries));
  const [navigator] = useState(() => createNavigator("home"));
  const [joined] = useState(createJoined);
  const [connectors] = useState(createConnectorsStore);
  const [update] = useState(() => createUpdateStore(window.atlas.updates));
  useEffect(() => {
    engine.start();
    // The network back: a dial waiting its turn goes now.
    const returned = () => engine.reachable();
    window.addEventListener("online", returned);
    return () => {
      window.removeEventListener("online", returned);
      engine.close();
    };
  }, [engine]);
  useEffect(() => checkOnWake(engine), [engine]);
  useEffect(() => readPeopleAgainOnChange(engine, queries), [engine, queries]);
  useEffect(() => readPagesAgainOnChange(engine, queries), [engine, queries]);
  useEffect(() => followPages(engine, queries), [engine, queries]);
  // This computer's id, held before any card about one computer draws.
  useEffect(() => void queries.prefetchQuery(thisDeviceQuery), [queries]);
  useEffect(() => {
    setQuestionAnswerRefresh(engine, (session, task) => {
      void answeredNow(queries, session, task);
      chatStores.chat.reload(session);
    });
    return () => setQuestionAnswerRefresh(engine, null);
  }, [engine, chatStores, queries]);
  useEffect(() => ringsFollowTab(), []);
  // Main counts this launch as started once the window has mounted (main/startup-recovery.ts).
  useEffect(() => window.atlas.mainWindow.started?.(), []);
  const [preparingUpdate, setPreparingUpdate] = useState(false);
  useEffect(() => update.start(), [update]);
  // A yes or no whose card left the screen mid-Undo still goes, on time, through the chat's decide
  // (every view hears the outcome as approval.update).
  useEffect(() => {
    setDecideOffScreen((heard) => {
      // Only an approval card is the engine's to decide; anything else carries out its own.
      if (!heard.reviewedCard) return;
      if (heard.verb === "revise" || heard.verb === "value") return;
      const decision = heard.verb;
      const by = heard.pressed ? "pressed" : "spoken";
      void chatStores.chat.decide(
        heard.target,
        decision,
        by,
        heard.edits,
        heard.reviewedCard?.content_revision ?? 1,
        undefined,
        heard.draft,
        heard.allowRecipients,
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
  useEffect(() => saveTextOnLeave(chatStores.unsent), [chatStores]);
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
  useEffect(() => {
    // The window closing inside a disconnect's thirty seconds sends it: the rep already chose.
    window.addEventListener("pagehide", connectors.flush);
    return () => {
      window.removeEventListener("pagehide", connectors.flush);
      connectors.drop();
    };
  }, [connectors]);
  const launched = useLaunchTakeovers(navigator);
  useMainNavigation(navigator, reach, launched);
  useTellOpenChat(navigator.$nav);
  useEffect(() => (launched ? prefetchPages([loadScreenView], RAIL_VIEWS) : undefined), [launched]);
  useEffect(
    () => (launched ? readPagesAhead(engine, queries, pageReads(pageSources, engine)) : undefined),
    [launched, engine, queries, pageSources],
  );
  useEffect(
    () => (launched ? readChatsAhead(engine, queries, chatStores.sessions) : undefined),
    [launched, engine, queries, chatStores],
  );
  // A Canvas open anywhere but a chat or Make: its reply keys open its own chat with the words
  // in the box, unsent (S34).
  const [canvasHost] = useState(() =>
    defaultCanvasHost({
      unsentIn: (session) => chatStores.unsent.get(session),
      put: (session, text) => chatStores.unsent.set(session, text),
      openChat: (session) => navigator.go("session", { id: session }),
    }),
  );
  const decide: Decide = (...decision) =>
    void chatStores.chat.decide(...decision).then((card) => {
      if (decision[1] === "not_now" && card?.set_aside_until) sayBack(card);
    });
  // Nothing draws until the window knows where it opens, so Home never flashes before onboarding,
  // nor before the page copy is in, so a page never draws empty when it has one.
  if (!launched || !copied) return null;

  return (
    // A throw anywhere in the window, the shell included, shows the crash card, never a blank.
    <CrashBoundary label="main window">
      <QueryClientProvider client={queries}>
        <SourcesContext value={pageSources}>
          <NavigatorContext value={navigator}>
            <ReachContext value={reach}>
              <ChatContext value={chatStores}>
                <JoinedContext value={joined}>
                  <ConnectorsContext value={connectors}>
                    <UpdateContext value={update}>
                      <EngineContext value={engine}>
                        <ApprovalsContext value={approvals}>
                          {/* An approval card in a reply sends the rep's decision through the chat. */}
                          <DecideContext.Provider value={decide}>
                            <PictureContext.Provider value={fetchPicture}>
                              <ScreenContext value={screen}>
                                <SidePaneContext value={sidePane}>
                                  <CanvasFramesContext value={canvasFrames}>
                                    <CanvasHostContext value={canvasHost}>
                                      <ScreenMetaHost>
                                        <UpdateRequired preparing={preparingUpdate}>
                                          <EngineUpdateHold>
                                            <Shell>
                                              {/* A page not loaded yet draws nothing for the
                                              moment it takes; the idle loads make that rare. */}
                                              <Suspense fallback={null}>
                                                <Page />
                                              </Suspense>
                                            </Shell>
                                            <NeedsOutside />
                                          </EngineUpdateHold>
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
        </SourcesContext>
      </QueryClientProvider>
    </CrashBoundary>
  );
}

/** Opens the window where it belongs (`landingPlace`), and on Let Atlas back in whenever main
 * finds a permission lost later. True once the window knows where it opens. */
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
          // The capsule's Open in Needs you: the page, with the card it showed open, lit and in view.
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

/** The page for where the window is, as its folder's `page.ts` declares it (`window-pages.ts`).
 * Every view is made once as the window loads, never in a render, so `createElement` here makes no
 * new component per render (what react-hooks' `static-components` guards against in JSX). */
function Page() {
  const nav = useStore(useNavigator().$nav);
  return createElement(pageView(nav.section));
}

function newChatStores(engine: EngineClient, queries: QueryClient): ChatStores {
  const copies = chatCopies(queries);
  const sessions = createSessionList(engine, {
    // A deleted chat that is open is left before its reads go, so it never reads them again.
    forget: (sessionId) => {
      if (chat.$chat.get().sessionId === sessionId) chat.startNew();
      copies.drop(sessionId);
    },
    queries,
  });
  const unsent = createUnsent(window.atlas.drafts);
  const chat = createChat(engine, {
    onActivity: (ended) => {
      sessions.refresh();
      healthAfterRun(queries, ended);
    },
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

/** A reply that failed may have met the model off (the engine sets `model_problem` then): the
 * health is read again; a reply that ended any other way while the model was off may mean it is
 * back (R31). */
function healthAfterRun(queries: QueryClient, ended: RunStatus | undefined) {
  if (!ended) return;
  const off = queries.getQueryData<HealthAlert | null>(HEALTH_KEY)?.kind === "model";
  if (ended === "error" || off) void queries.invalidateQueries({ queryKey: HEALTH_KEY });
}

/** Reads the meetings again when the recorder's report changes (a take ended, an upload landed or
 * stopped). Its upload queue reports every few seconds, and a report like the last changes nothing
 * the meetings show, while each read of them goes to the user's calendar. */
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

function useCardPicture(engine: EngineClient): FetchPicture {
  return (cardId) =>
    engine
      .request("approval.picture", { approval_id: cardId })
      .then(({ jpeg }) => jpeg)
      .catch(() => null);
}
