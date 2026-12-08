// A stand-in engine for renderer tests: the /ws JSON-RPC peer, typed by the generated contract.
import {
  RPC_ERROR_CODES,
  type Document,
  type EventFrame,
  type EventPayloads,
  type EventType,
  type HistoryPart,
  type JsonValue,
  type McpAppCard,
  type McpAppPage,
  type MessageRole,
  type RpcMethod,
  type RpcMethods,
  type RpcRequest,
  type ApprovalCard,
  type SessionEvent,
  type ExportedMemory,
  type RepView,
  type RoutineView,
  type TaskNotification,
  type CanvasRefreshResult,
  type DocView,
  type CanvasView,
  type ShareView,
  type MacExecutionEntry,
  type StartersTodayResult,
} from "../../src/contract/generated";
import type { Exchange, Handler } from "./fake-approval-cards-engine";
import { FakeWorkEngine } from "./fake-work-engine";
import { FakeTaskEngine } from "./fake-task-engine";
import { FakeMessageFiles } from "./fake-message-files";
import { FakeSentMessages } from "./fake-sent-messages";
import { FakeRequestKeys } from "./fake-request-keys";
import { FakeAutoReview } from "./fake-auto-review";
import { FakeAutoReviewNumbers } from "./fake-auto-review-numbers";
import { FakePermissionLevels } from "./fake-permission-levels";
import { marksOf } from "./fake-task-reads";
import { FakeLinkedIn } from "./fake-linkedin";
import { FakeCardValues } from "./fake-card-value";
import { FakeDraftModes } from "./fake-draft-mode";
import { FakeRolodex } from "./fake-rolodex";
import { FakeRolodexPages } from "./fake-rolodex-pages";
import { FakeTeaching } from "./fake-teaching";
import { FakeOpenItems } from "./fake-open-items";
import { salesListHandlers } from "./fake-sales-lists";
import { FakeSourceSetups } from "./fake-source-setups";
import { FakeRun } from "./fake-run";
import { FakePagesChanged } from "./fake-pages-changed";
import { FakeSocket, socketClassFor } from "./fake-socket";
import { FakeCloudEngine } from "./fake-cloud-engine";
import { FakeMeetingEngine } from "./fake-meeting-engine";
import { FakeMemoryEngine } from "./fake-memory-engine";
import { FakeTrailEngine } from "./fake-trail-engine";
import { FakeVault } from "./fake-vault";
import { FakeMacAppGrants } from "./fake-mac-app-grants";
import { FakePageAsks } from "./fake-page-asks";
import { FakeRevisions } from "./fake-revisions";
import { FakeReader } from "./fake-reader";
import { FakeCardAttention } from "./fake-card-attention";
import { NO_DISCOVERY, discoveryHandlers } from "./fake-discovery";
import { FakeStuckFixes } from "./fake-stuck-fixes";
import { FakeSavedLogins } from "./fake-saved-logins";
import { FakeCodingJobs } from "./fake-coding-jobs";
import { FakeModelKey } from "./fake-model-key";
import { FakeSecrets } from "./fake-secrets";
import { FakeSecureForms } from "./fake-secure-forms";
import { FakeStoredSessions, nextLooks, notFound } from "./fake-stored-sessions";
import { FakeTextSends } from "./fake-text-sends";
import { FakeBringing } from "./fake-bringing";
import { NO_STARTERS } from "./fake-home-reads";
import { FakeMoneyReads } from "./fake-money-reads";
import { accountHandlers } from "./fake-account";
import { screenHandlers } from "./fake-screen-handlers";
import { healthHandlers } from "./fake-health";
import { MCP_HANDLERS } from "./fake-custom-mcp";
import { pageHandlers } from "./fake-pages";
import { documentHandlers } from "./fake-document-methods";

export { FakeRun };

interface LiveSession {
  seq: number;
  run: FakeRun | null;
  sockets: Set<FakeSocket>;
  /** The latest events, kept for `session.events.since`. */
  recent: SessionEvent[];
  /** Every event numbered up to here may be gone from `recent`. */
  droppedThrough: number;
}

export interface FakeEngineOptions {
  /** How many of a session's latest events it keeps for replay. */
  replayEvents?: number;
}

export class FakeEngine extends FakeWorkEngine {
  readonly documents = new Map<string, Document>();
  morningBrief = true;
  morningTime = "06:00";
  readonly teaching = new FakeTeaching((sessionId, words) => this.repReplied(sessionId, words));
  readonly openItems = new FakeOpenItems();
  readonly calendar = new FakeMeetingEngine(this);
  readonly pageAsks = new FakePageAsks();
  /** Changes to a waiting card in the user's words (fake-revisions.ts). */
  readonly revisions = new FakeRevisions(this);
  /** LinkedIn's connections file as the engine reads it (fake-linkedin.ts). */
  readonly linkedIn = new FakeLinkedIn();
  /** The user's own figures for cards (approval.value). */
  readonly cardValues = new FakeCardValues(this);
  /** Send without a draft from now on, from an email or Slack draft card (approval.drafts_off). */
  readonly draftModes = new FakeDraftModes(this);
  /** The user's words over Atlas's window read as a say phrase or a verb on its lit card
   * (compose.app_act). */
  readonly reader = new FakeReader();
  /** Task notices the next notification.claim hands out, once. */
  notices: TaskNotification[] = [];
  readonly cloud = new FakeCloudEngine();
  /** The tasks, executions and routines as the engine keeps them (fake-task-engine.ts). */
  readonly work = new FakeTaskEngine(this.cards, this.calendar);
  /** Every socket the desktop opened, oldest first. */
  readonly sockets: FakeSocket[] = [];
  /** The pages it follows, and pages.changed when they change (fake-pages-changed.ts). */
  readonly pages = new FakePagesChanged(this.sockets);
  /** False makes the engine hang: it stops answering anything, pings included. */
  answering = true;
  /** True turns every new socket away, as a server that's down or refuses the token does. */
  refusing = false;
  /** False answers `session.history` as an engine from before `next_looks` did. */
  namesNextLooks = true;
  /** While set, every new socket stays opening until it settles (`holdOpening`). */
  opening: Promise<void> | null = null;
  /** Hold new sockets opening, as a slow network does; the returned call lets them open. */
  holdOpening(): () => void {
    let letOpen = () => {};
    this.opening = new Promise<void>((resolve) => {
      letOpen = () => {
        this.opening = null;
        resolve();
      };
    });
    return letOpen;
  }
  /** Set to refuse every correction with this reason, as when the run is stopping. */
  correctionRefusal: string | null = null;
  /** Set to refuse every message that would start a run (a send, an edit, Ask it again) with
   * this reason, as the engine refuses one it finds invalid. */
  submitRefusal: string | null = null;
  /** Files on the user's Mac, by path, that `mac_file.read` reads through the engine (the
   * website's), from the Mac named "Priya's MacBook"; any other path is refused as the Mac would. */
  macFiles: Record<string, Uint8Array> = {};
  /** Each zone the website said its browser's clock is in (`rep.clock`). allow-word: rep */
  readonly clocks: string[] = [];
  readonly executions = this.work.executions;
  readonly routines = this.work.routines;
  readonly routineCards = this.work.routineCards;
  readonly sourceSetups = new FakeSourceSetups(this);
  readonly tasks = this.work.tasks;
  readonly todoItems = this.work.todoItems;
  /**
   * The user as `rep.get` answers: their name, mailbox, computers and time zone. allow-word: rep
   */
  rep: RepView = { name: null, mailbox: null, addresses: [], devices: [], timezone: null };
  /**
   * Atlas's memory of the user, as `rep.export` holds it and `rep.forget` empties it.
   * allow-word: rep
   */
  memory: ExportedMemory = { about_you: [], notes: [], your_voice: null };
  discovery = structuredClone(NO_DISCOVERY);
  readonly discoveriesSeen: string[] = [];
  /** The month at a glance and Finance's money picture. */
  readonly money = new FakeMoneyReads();
  /** What `starters.today` answers: none written, unless a test writes them; null leaves it
   * unanswered. */
  starters: StartersTodayResult | null = structuredClone(NO_STARTERS);
  /** What Atlas knows, as memory.overview and memory.files serve it. */
  readonly whatAtlasKnows = new FakeMemoryEngine();
  /** The user's Vault, as Settings › Vault lists, adds, edits and removes its entries. */
  readonly vault = new FakeVault();
  /** The apps on the user's Mac they always allow, as Settings › Auto-review lists them. */
  readonly macAppGrants = new FakeMacAppGrants();
  /** How texts go, as Settings › Auto-review › Texts shows it. */
  readonly textSends = new FakeTextSends();
  /** Settings › What Atlas brings you, as bringing.read serves it and its changes change it. */
  readonly bringing = new FakeBringing();
  /** What Atlas did, as trail.list serves it and trail.read marks it seen. */
  readonly trail = new FakeTrailEngine(() => this.cloud.publishedFiles.values());
  /** Not now, Dismiss and Bring back on the user's cards (fake-card-attention.ts). */
  readonly attention = new FakeCardAttention(this);
  /** Each stuck card's fix, and the chats' Connect cards (fake-stuck-fixes.ts). */
  readonly fixes = new FakeStuckFixes(this);
  /** The chats' Secure Forms, saved-login rows and coding job cards, and each press on them. */
  readonly secureForms = new FakeSecureForms(this);
  readonly savedLogins = new FakeSavedLogins(this);
  readonly codingJobs = new FakeCodingJobs(this);
  readonly secrets = new FakeSecrets(this);
  readonly modelKey = new FakeModelKey();
  /** The files sent with messages; each message sent under the desktop's own id, as it landed. */
  readonly messageFiles = new FakeMessageFiles();
  readonly sentMessages = new FakeSentMessages();
  /** The request keys the desktop sent, each carried out once (fake-request-keys.ts). */
  readonly requestKeys = new FakeRequestKeys();
  /** The user's Auto Review rules, as Settings → Auto-review reads and saves them. */
  readonly autoReview = new FakeAutoReview();
  /** Auto Review's last 30 days, as Settings shows them (auto_review.numbers). */
  readonly autoReviewNumbers = new FakeAutoReviewNumbers();
  /** Each connected account's actions and their levels, as its Manage page reads and saves them. */
  readonly permissionLevels = new FakePermissionLevels();
  /** Set to refuse every rating of a reply with this reason. */
  ratingRefusal: string | null = null;
  /** The tickets `screen.open` gave out, in order. */
  readonly screenTickets: string[] = [];
  /** Set to refuse `screen.open` with this reason, as when the cloud computer has no screen. */
  screenRefusal: string | null = null;
  /** The sessions whose cloud computer the user holds (Take over until Hand back) with the task
   * they took it for: `screen.state`, beside the update `cloud.computerTold` keeps. */
  readonly screenHeld = new Map<string, string | null>();
  /** The sessions whose Atlas's browser is open in its window for the user to watch. */
  readonly windowsOpen = new Set<string>();
  readonly screenControl: {
    asked: "show" | "take_over" | "hand_back";
    session: string | null;
    continued?: boolean;
  }[] = [];
  readonly publishedFiles = this.cloud.publishedFiles;
  readonly homeProjects = this.cloud.homeProjects;
  readonly publishedBytes = this.cloud.publishedBytes;
  readonly publishedCut = this.cloud.publishedCut;
  readonly stillDrawing = this.cloud.stillDrawing;
  readonly publishedSheets = this.cloud.publishedSheets;
  /** What the health line's reads say (fake-health.ts): nothing wrong until a test sets it. */
  modelProblem: RpcMethods["model.health"]["result"] = { problem: null, since: null, fix: "ours" };
  browserProblem: RpcMethods["browser.health"]["result"] = { why: null, fix: null, command: null };
  /** The Rolodex and its pages (first fill, Within reach, History): empty until a test fills them. */
  readonly rolodex = new FakeRolodex();
  readonly rolodexPages = new FakeRolodexPages();
  private readonly sessions = new Map<string, LiveSession>();
  /** Every session the engine keeps, with its messages. */
  readonly stored = new FakeStoredSessions();
  private sessionsOpened = 0;
  private readonly runs: FakeRun[] = [];
  private readonly runWaiters: ((run: FakeRun) => void)[] = [];
  private restarts = 0;
  private readonly replayEvents: number;

  constructor({ replayEvents = 512 }: FakeEngineOptions = {}) {
    super();
    this.replayEvents = replayEvents;
    Object.assign(this.handlers, this.fixes.around({ ...this.handlers }));
  }

  /** This engine process's event numbering; a restart starts a new one. */
  get epoch(): string {
    return `epoch-${this.restarts}`;
  }

  /** The WebSocket class the renderer constructs. */
  readonly WebSocket = socketClassFor(this);

  /** The newest socket. */
  get socket(): FakeSocket {
    const socket = this.sockets.at(-1);
    if (!socket) throw new Error("the desktop never opened a socket");
    return socket;
  }

  /** The methods the desktop called, in order, leaving out what it sends on every connection
   * (pings) and the rail's read of the connectors (connector.list and connection.list), for its
   * needs-you count. */
  get calls(): string[] {
    const always = ["ping", "connector.list", "connection.list", "research.sources"];
    return this.requests
      .map((request) => request.method)
      .filter((method) => !always.includes(method));
  }

  /** The params of every `method` request the desktop sent, in order. */
  paramsSent<M extends RpcMethod>(method: M): RpcMethods[M]["params"][] {
    return this.requests
      .filter((request): request is RpcRequest<M> => request.method === method)
      .map((request) => request.params);
  }

  /** Every rename the desktop asked for, in order. */
  get renames(): RpcMethods["session.rename"]["params"][] {
    return this.paramsSent("session.rename");
  }

  /** Every search query the desktop sent, in order. */
  get searches(): string[] {
    return this.paramsSent("session.search").map(({ query }) => query);
  }

  /** The next run a `prompt.submit` starts (or the one already waiting). */
  nextRun(): Promise<FakeRun> {
    const waiting = this.runs.shift();
    if (waiting) return Promise.resolve(waiting);
    return new Promise((resolve) => this.runWaiters.push(resolve));
  }

  /** A routine Atlas saved in a conversation: kept, and shown there as its Routine card. */
  routineSavedIn(sessionId: string, routine: RoutineView): void {
    this.work.savedIn(sessionId, routine);
  }

  /**
   * A session the engine already has, as if sent before the desktop opened. Each one seeded is
   * more recently active than the last. It was named before the desktop opened: by `title`, else
   * as its first message words it, the way a test finds it in the rail; `""` for one the model
   * hasn't named yet ("New chat").
   */
  seed(sessionId: string, messages: [MessageRole, string, HistoryPart[]?][], title?: string): void {
    for (const [role, text, parts] of messages) this.stored.store(sessionId, role, text, parts);
    const session = this.stored.session(sessionId);
    session.title =
      title ?? (session.title || session.messages.find((m) => m.role === "rep")?.text) ?? "";
  }

  /** The ids of the user's messages stored in a session, oldest first. */
  repMessageIds(sessionId: string): number[] {
    return this.stored
      .session(sessionId)
      .messages.filter((message) => message.role === "rep")
      .map((message) => message.id);
  }

  /** Atlas reacts to the user's message `messageId` with `emoji` (ReactToMessage), or takes its
   * reaction off (null): kept on the stored message and told to the clients following it. */
  react(sessionId: string, messageId: number, emoji: string | null): void {
    const message = this.stored.session(sessionId).messages.find(({ id }) => id === messageId);
    if (message) message.reaction = emoji;
    this.publish(sessionId, "message.reaction", { message_id: messageId, emoji });
  }

  /** Atlas says `words` in a stored session by itself, with no run (a routine's finding), and
   * tells the clients following it (`message.posted`). */
  atlasSaid(sessionId: string, words: string): void {
    const messageId = this.stored.store(sessionId, "atlas", words);
    this.publish(sessionId, "message.posted", { message_id: messageId });
  }

  /** Another client (another computer) sends `prompt` to a stored session; the test drives it. */
  runElsewhere(sessionId: string, prompt: string): FakeRun {
    const run = new FakeRun(this, sessionId, prompt);
    this.liveSession(sessionId).run = run;
    this.stored.store(sessionId, "rep", prompt);
    return run;
  }

  /** The next run of a job already under way in a session (after a yield, a wait or a check-in):
   * no new message of the user's starts it, so the reply it adds to is the session's last. */
  continueElsewhere(sessionId: string): FakeRun {
    const run = new FakeRun(this, sessionId, "");
    this.liveSession(sessionId).run = run;
    return run;
  }

  /** The user's message in a session, sent for them by the engine (a Connect card settled): a run
   * starts on it, as `nextRun` hands it out. */
  repReplied(sessionId: string, words: string): FakeRun {
    const run = this.runElsewhere(sessionId, words);
    this.startRun(run);
    return run;
  }

  /** The session is gone from the engine, live and stored, while the desktop stays connected. */
  discard(sessionId: string): void {
    this.sessions.delete(sessionId);
    this.stored.delete(sessionId);
  }

  /** Compression summarized a stored session up to `through` (an id): those messages are
   * compacted, still shown but never edited. */
  compact(sessionId: string, through: number): void {
    for (const message of this.stored.session(sessionId).messages)
      if (message.id <= through) message.compacted = true;
  }

  /** The model's title for a stored session lands, as the engine names one on its own. */
  title(sessionId: string, title: string): void {
    this.stored.session(sessionId).title = title;
    this.publish(sessionId, "session.title", { title });
  }

  protected keepAllowRule(card: ApprovalCard): void {
    const { rule } = this.draftModes.ruleFor(card, {});
    if (rule && !this.autoReview.rules.some((each) => each.text === rule))
      this.autoReview.seed(rule, "allow_automatically", "draft_card");
  }

  /** Push an event for any session to every socket attached to it, like the real engine; an
   * approval card's events and a title go to every socket, attached or not. */
  publish<T extends EventType>(sessionId: string, type: T, payload: EventPayloads[T]): void {
    const session = this.liveSession(sessionId);
    session.seq += 1;
    const params = { type, session_id: sessionId, seq: session.seq, payload } as SessionEvent;
    if (params.type === "computer.update")
      params.payload = this.cloud.sent(sessionId, params.payload);
    session.recent.push(params);
    while (session.recent.length > this.replayEvents)
      session.droppedThrough = session.recent.shift()?.seq ?? session.droppedThrough;
    const frame: EventFrame = { jsonrpc: "2.0", method: "event", params };
    const everyone =
      type === "approval.request" || type === "approval.update" || type === "session.title";
    for (const socket of everyone ? this.sockets : session.sockets) socket.deliver(frame);
  }

  /** The Rolodex changed: `rolodex.changed` goes to every open socket (fake-rolodex.ts). */
  rolodexChanged(): void {
    this.rolodex.changed(this.sockets);
  }

  /** The network drops the newest socket. */
  drop(): void {
    this.socket.lose();
  }

  /** The desktop sent `request` on `socket`: it is recorded, then answered unless the engine hangs. */
  receive(socket: FakeSocket, sent: RpcRequest): void {
    const { request, key } = this.requestKeys.take(sent);
    this.requests.push(request);
    if (!this.answering) return;
    this.requestKeys.answer(socket, request, key, (exchange) => {
      const handle = this.handlers[request.method] as Handler<RpcMethod> | undefined;
      if (handle) return handle(request.params, exchange);
      const message = `Unknown method '${request.method}'.`;
      exchange.refuse({ code: RPC_ERROR_CODES.METHOD_NOT_FOUND, message });
    });
  }

  /** The Canvases `canvas.get` answers at their newest version, by its file or an earlier
   * version's (`canvasFiles`: file id to Canvas id). */
  canvases: CanvasView[] = [];
  readonly canvasFiles = new Map<string, string>();
  /** What `canvas.refresh` answers; else the Canvas's sources as `canvas.get` holds them. */
  canvasRefresh: (() => CanvasRefreshResult) | null = null;
  /** The Docs `doc.get` answers, by any of their files' ids, and the saves `doc.save` took. */
  readonly docs = new Map<string, DocView>();
  readonly docSaves: { file_id: string; version: number; body: string }[] = [];
  /** The pictures `canvas.image` answers, by `<canvas id>/<name>`. */
  readonly canvasImages = new Map<string, { media_type: string; data: string }>();
  /** The shares open now, each with the file it shares, the newest first. */
  shares: { file_id: string; view: ShareView }[] = [];
  /** Each computer with Commands switched on and its Execution setting (`mac_execution.*`). */
  computers: MacExecutionEntry[] = [];

  /** The MCP App cards `mcp_app.list` answers, oldest first; the calls their apps made
   * (`mcp_app.call_tool`), and what each answers: a result, or the engine's refusal in words. */
  mcpApps: McpAppCard[] = [];
  mcpAppPages: McpAppPage[] = [];
  readonly mcpAppCalls: RpcMethods["mcp_app.call_tool"]["params"][] = [];
  mcpAppAnswer: { result: { [key: string]: JsonValue } } | { refused: string } = { result: {} };

  /** The voice memos `voice_memo.segments` and `voice_memo.audio` answer, by their SendToUser
   * call id: the stretches each is spoken in (a stretch's audio is its words as bytes) and
   * whether words past them are left out; and a refusal `voice_memo.audio` answers instead. */
  voiceMemos: { [callId: string]: { segments: string[]; truncated: boolean } } = {};
  voiceMemoRefusal: string | null = null;
  codingHarnesses = {
    defaultAgent: "atlas",
    defaultPlace: "mac" as "mac" | "cloud_computer",
    hasCloudComputer: false,
    computerConnected: true,
    computerName: "This computer",
    custom: [] as {
      id: string;
      name: string;
      command: string;
      args: string[];
      stateDirs: string[];
      model: string | null;
      installed: boolean | null;
    }[],
    view() {
      return {
        default_agent: this.defaultAgent,
        default_place: this.defaultPlace,
        has_cloud_computer: this.hasCloudComputer,
        computer_connected: this.computerConnected,
        computer_name: this.computerName,
        harnesses: [
          {
            id: "atlas",
            slug: null,
            kind: "atlas" as const,
            name: "Atlas's coding agent",
            summary: "Built-in OpenCode harness routed through Atlas's configured AI model.",
            command: "opencode",
            args: [],
            state_dirs: [],
            model: null,
            place: this.hasCloudComputer ? ("cloud_computer" as const) : ("mac" as const),
            installed: true,
            builtin: true,
            removable: false,
          },
          {
            id: "pi",
            slug: null,
            kind: "pi" as const,
            name: "Pi",
            summary: "Open-source Pi coding harness (`pi --mode rpc`) with isolated ~/.pi state.",
            command: "pi",
            args: ["--mode", "rpc"],
            state_dirs: [".pi"],
            model: null,
            place: null,
            installed: false,
            builtin: true,
            removable: false,
          },
          ...this.custom.map((each) => ({
            id: `acp:${each.id}`,
            slug: each.id,
            kind: "acp" as const,
            name: each.name,
            summary: `Custom open-source ACP harness (\`${[each.command, ...each.args].join(" ")}\`).`,
            command: each.command,
            args: each.args,
            state_dirs: each.stateDirs,
            model: each.model,
            place: null,
            installed: each.installed,
            builtin: false,
            removable: true,
          })),
        ],
        presets: [
          {
            id: "goose",
            name: "Goose",
            command: "goose",
            args: ["acp"],
            state_dirs: [".config/goose"],
            description:
              "Open-source Rust coding agent by Block speaking native ACP (`goose acp`).",
          },
          {
            id: "cline",
            name: "Cline",
            command: "cline",
            args: ["--acp"],
            state_dirs: [".cline"],
            description: "Open-source autonomous coding agent speaking ACP (`cline --acp`).",
          },
        ],
      };
    },
  };

  /** Every method of the contract, answered as the engine answers it. */
  readonly handlers: { [M in RpcMethod]: Handler<M> } = {
    ...MCP_HANDLERS,
    "coding_harness.read": (_params, { answer }) => answer(this.codingHarnesses.view()),
    "coding_harness.set_default": (params, { answer }) => {
      this.codingHarnesses.defaultAgent = params.agent;
      if (params.place) this.codingHarnesses.defaultPlace = params.place;
      answer(this.codingHarnesses.view());
    },
    "coding_harness.save": (params, { answer }) => {
      const slug = params.id.replace(/^acp:/, "");
      const entry = {
        id: slug,
        name: params.name,
        command: params.command,
        args: params.args ?? [],
        stateDirs: params.state_dirs ?? [],
        model: params.model ?? null,
        installed: true,
      };
      const idx = this.codingHarnesses.custom.findIndex((each) => each.id === slug);
      if (idx >= 0) this.codingHarnesses.custom[idx] = entry;
      else this.codingHarnesses.custom.push(entry);
      answer(this.codingHarnesses.view());
    },
    "coding_harness.remove": (params, { answer }) => {
      const slug = params.id.replace(/^acp:/, "");
      this.codingHarnesses.custom = this.codingHarnesses.custom.filter((each) => each.id !== slug);
      if (this.codingHarnesses.defaultAgent === `acp:${slug}`) {
        this.codingHarnesses.defaultAgent = "atlas";
      }
      answer(this.codingHarnesses.view());
    },
    "source.list": (_params, { answer }) => answer({ catalogue: [], connections: [] }),
    ...healthHandlers(this),
    "desktop.beats": ({ beats }, { answer }) => answer({ kept: beats.length }),
    "desktop.glances": ({ glances }, { answer }) => answer({ kept: glances.length }),
    ...pageHandlers(this),
    ...this.autoReview.handlers,
    ...this.autoReviewNumbers.handlers,
    ...this.passkeys.handlers,
    ...this.permissionLevels.handlers,
    ...this.calendar.handlers,
    ...this.pageAsks.handlers,
    ...this.revisions.handlers,
    ...this.linkedIn.handlers,
    ...this.cardValues.handlers,
    ...this.draftModes.handlers,
    ...this.reader.handlers,
    ...salesListHandlers,
    "brief.settings": (_, { answer }) =>
      answer({
        morning: this.morningBrief,
        pre: true,
        post: true,
        morning_time: this.morningTime,
        timezone: "Asia/Kolkata",
        pre_lead: "day_before",
        pre_meetings: "all",
        post_meetings: "all",
      }),
    "brief.configure": ({ morning, morning_time }, { answer }) => {
      if (morning_time != null) this.morningTime = morning_time;
      if (morning != null) this.morningBrief = morning;
      answer({
        morning: this.morningBrief,
        pre: true,
        post: true,
        morning_time: this.morningTime,
        timezone: "Asia/Kolkata",
        pre_lead: "day_before",
        pre_meetings: "all",
        post_meetings: "all",
      });
    },
    "brief.generate": (params, reply) => this.calendar.tryBriefAgain(params, reply),
    ...documentHandlers(this),
    ...this.cloud.handlers,
    ...this.workHandlers,
    ...this.teaching.handlers,
    ...this.openItems.handlers,
    ...this.work.handlers,
    "task.dismiss_question": ({ task_id }, { answer }) => {
      const task = this.work.tasks.get(task_id);
      if (task) task.status = "completed";
      answer({ accepted: !!task });
    },
    "task.answer": (params, exchange) => {
      const task = this.work.tasks.get(params.task_id);
      if (task)
        this.work.keepAnswer(task, params, exchange.socket, this.handlers["task.questions"]);
      if (!task || task.parent_id || task.optional_question_id) {
        this.work.handlers["task.answer"](params, exchange);
        return;
      }
      task.status = "ready";
      this.submit(
        { session_id: task.session_id, text: params.text, file_ids: params.file_ids },
        {
          socket: exchange.socket,
          refuse: exchange.refuse,
          answer: () => exchange.answer({ accepted: true }),
        },
      );
    },
    ...this.sourceSetups.handlers,
    ...this.ownHandlers,
    "event.ingest": (_params, { answer }) => answer({ status: "started", task_id: null }),
    "cost.read": (_params, { answer }) =>
      answer({
        model_billed_usd: 0,
        paid_tools_estimated_usd: 0,
        research_usage: [],
        computer_estimated_usd: 0,
        reserved_or_uncertain_usd: 0,
        infrastructure_uncertain: true,
        pricing_configured: false,
        storage_month_estimated_usd: null,
        server_month_estimated_usd: null,
      }),
    "notification.claim": ({ viewing_session_id }, { answer }) =>
      answer({
        notifications: this.notices
          .splice(0)
          .filter((notice) => !viewing_session_id || notice.session_id !== viewing_session_id),
      }),
    ...discoveryHandlers(() => this.discovery, this.discoveriesSeen),
    ...this.money.handlers,
    "notification.ack": (_params, { answer }) => answer({ accepted: true }),
    ...this.messageFiles.handlers,
    ...this.sentMessages.handlers,
    ...this.requestKeys.handlers,
    ...this.whatAtlasKnows.handlers,
    ...this.trail.handlers,
    ...this.vault.handlers,
    ...this.macAppGrants.handlers,
    ...this.textSends.handlers,
    ...this.bringing.handlers,
    ...this.attention.handlers,
    ...accountHandlers(this, this.stored),
    "session.marks": (_params, { answer }) => answer({ marks: marksOf(this.tasks) }),
    "starters.today": (_params, { answer }) =>
      this.starters && answer(structuredClone(this.starters)),
    ...this.fixes.handlers,
    ...this.secureForms.handlers,
    ...this.savedLogins.handlers,
    ...this.codingJobs.handlers,
    ...this.secrets.handlers,
    ...this.modelKey.handlers,
    ...this.cardHandlers,
    ping: (_params, { answer }) => answer({}),
    ...screenHandlers(this),
    "session.create": ({ request_key, area }, { socket, answer }) => {
      const made = () => this.stored.startedFrom(`session-${++this.sessionsOpened}`, area);
      const sessionId = this.requestKeys.chatNamed(request_key ?? null, made);
      this.liveSession(sessionId).sockets.add(socket);
      answer({ session_id: sessionId, epoch: this.epoch });
    },
    "session.resume": ({ session_id }, { socket, answer, refuse }) => {
      if (!this.knows(session_id)) return refuse(notFound(session_id));
      const session = this.liveSession(session_id);
      session.sockets.add(socket);
      const { run } = session;
      answer({
        running: run !== null,
        inflight: run && run.snapshot(),
        epoch: this.epoch,
        latest_seq: session.seq,
      });
    },
    "session.events.since": ({ session_id, epoch, last_seen }, { socket, answer, refuse }) => {
      if (!this.knows(session_id)) return refuse(notFound(session_id));
      const session = this.liveSession(session_id);
      session.sockets.add(socket);
      const replayable =
        epoch === this.epoch && session.droppedThrough <= last_seen && last_seen <= session.seq;
      answer({
        events: replayable ? session.recent.filter((event) => event.seq > last_seen) : [],
        latest_seq: session.seq,
        truncated: !replayable,
        epoch: this.epoch,
      });
    },
    "session.list": (_params, { answer }) => answer({ sessions: this.stored.listed() }),
    ...this.rolodex.answers,
    ...this.rolodexPages.handlers,
    "session.history": ({ session_id, turns, before }, { answer, refuse }) => {
      const stored = this.stored.get(session_id);
      if (!stored) return refuse(notFound(session_id));
      const all = stored.messages.filter((message) => before == null || message.id < before);
      const asked = all.filter((message) => message.role === "rep");
      const start = turns == null ? undefined : asked[Math.max(0, asked.length - turns)];
      const page = start ? all.filter((message) => message.id >= start.id) : all;
      answer({
        messages: page.map((message) => ({ ...message })),
        older: page.length < all.length ? (page[0]?.id ?? null) : null,
        ...(this.namesNextLooks && { next_looks: nextLooks(stored) }),
      });
    },
    "session.rename": ({ session_id, title }, { answer, refuse }) => {
      if (!this.stored.has(session_id)) return refuse(notFound(session_id));
      const named = title.split(/\s+/).filter(Boolean).join(" ");
      answer({ title: named });
      this.title(session_id, named);
    },
    "voice_memo.segments": ({ tool_call_id }, { answer, refuse }) => {
      const memo = this.voiceMemos[tool_call_id];
      if (!memo)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "No voice memo was sent there.",
        });
      answer(memo);
    },
    "voice_memo.audio": ({ tool_call_id, segment }, { answer, refuse }) => {
      const words = this.voiceMemos[tool_call_id]?.segments[segment];
      if (this.voiceMemoRefusal !== null || words === undefined)
        return refuse({
          code: RPC_ERROR_CODES.UNAVAILABLE,
          message: this.voiceMemoRefusal ?? "The memo has no such stretch.",
        });
      answer({ data: btoa(words), media_type: "audio/mpeg" });
    },
    "reply.rate": ({ session_id, message_id, rating }, { answer, refuse }) => {
      const messages = this.stored.get(session_id)?.messages;
      if (!messages) return refuse(notFound(session_id));
      const at = messages.findIndex(({ id, role }) => id === message_id && role === "rep");
      const reply = at === -1 ? undefined : messages[at + 1];
      if (this.ratingRefusal || reply?.role !== "atlas")
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message:
            this.ratingRefusal ??
            `Message ${message_id} is not one of the rep's with a reply in this session.`,
        });
      reply.rating = rating;
      answer({ rating });
    },
    "session.search": ({ query }, { answer }) => answer({ sessions: this.stored.found(query) }),
    "session.delete": ({ session_id }, { answer, refuse }) => {
      if (!this.stored.has(session_id)) return refuse(notFound(session_id));
      if (this.sessions.get(session_id)?.run)
        return refuse({
          code: RPC_ERROR_CODES.SESSION_BUSY,
          message: "Atlas is still answering in this session: wait for the reply, then delete it.",
        });
      this.discard(session_id);
      answer({});
    },
    "session.interrupt": ({ session_id }, { answer, refuse }) => {
      if (!this.knows(session_id)) return refuse(notFound(session_id));
      const { run } = this.liveSession(session_id);
      answer({ status: run ? "interrupted" : "not_running" });
      run?.stop();
    },
    "prompt.submit": this.sentMessages.once((params, exchange) => this.submit(params, exchange)),
    "compose.submit": () => {
      throw new Error("The renderer never sends compose.submit: Compose runs from main.");
    },
  };

  private submit(
    params: RpcMethods["prompt.submit"]["params"],
    { socket, answer, refuse }: Exchange<"prompt.submit">,
  ): void {
    const { session_id, text, truncate_before_message_id: replacing = null } = params;
    const session = this.sessions.get(session_id);
    if (!session) return refuse(notFound(session_id));
    if (session.run && replacing === null) {
      if (this.correctionRefusal !== null)
        return refuse({ code: RPC_ERROR_CODES.SESSION_BUSY, message: this.correctionRefusal });
      session.sockets.add(socket);
      return session.run.corrected(
        text,
        (messageId) => answer({ status: "redirected", message_id: messageId }),
        this.messageFiles.viewsOf(params.file_ids ?? []),
      );
    }
    if (session.run)
      return refuse({
        code: RPC_ERROR_CODES.SESSION_BUSY,
        message: "Atlas is still answering in this session.",
      });
    if (this.submitRefusal !== null)
      return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: this.submitRefusal });
    if (replacing !== null) {
      const refusal = this.stored.truncate(session_id, replacing, params.confirm_truncate ?? false);
      if (refusal) return refuse(refusal);
    }
    const run = new FakeRun(this, session_id, text, replacing);
    session.run = run;
    session.sockets.add(socket);
    const messageId = this.stored.store(session_id, "rep", text, [], {
      files: this.messageFiles.viewsOf(params.file_ids ?? []),
    });
    answer({ status: "streaming", message_id: messageId });
    this.startRun(run);
  }

  endRun(
    sessionId: string,
    payload: EventPayloads["message.complete"],
    parts: HistoryPart[] = [],
  ): void {
    const session = this.liveSession(sessionId);
    const comeback = session.run?.comeback;
    session.run = null;
    const silentComeback = comeback && !payload.text && !parts.length && !payload.call_ids?.length;
    if (payload.status !== "error" && !silentComeback) {
      this.stored.store(sessionId, "atlas", payload.text, parts, {
        interrupted: payload.status === "interrupted",
      });
      const reply = this.stored.session(sessionId).messages.at(-1);
      if (reply && payload.call_ids?.length) reply.call_ids = [...payload.call_ids];
      if (reply && comeback) {
        const { reply_id: _, at, ...stored } = comeback;
        Object.assign(reply, { comeback: stored, created_at: at });
      }
    }
    this.publish(sessionId, "message.complete", payload);
  }

  /** A step of a run: the engine stores it as Atlas's call, moving the session on, though no
   * reply is there yet. */
  storeStep(sessionId: string): void {
    this.stored.touch(sessionId);
  }

  /** A correction's id: the engine stores it as one of the user's messages, which the fake keeps
   * only as a part of the reply. */
  storeCorrection(sessionId: string): number {
    this.stored.touch(sessionId);
    return this.stored.newId();
  }

  forget(socket: FakeSocket): void {
    for (const session of this.sessions.values()) session.sockets.delete(socket);
  }

  /** The engine restarted: every live session is gone, with its events; stored ones stay, and
   * its request keys know how each ended but no longer its answer. */
  restart(): void {
    this.sessions.clear();
    this.requestKeys.restarted();
    this.restarts += 1;
    for (const socket of [...this.sockets]) socket.lose();
  }

  startRun(run: FakeRun): void {
    const waiter = this.runWaiters.shift();
    if (waiter) waiter(run);
    else this.runs.push(run);
  }

  private knows(sessionId: string): boolean {
    return this.sessions.has(sessionId) || this.stored.has(sessionId);
  }

  private liveSession(sessionId: string): LiveSession {
    let session = this.sessions.get(sessionId);
    if (!session) {
      session = { seq: 0, run: null, sockets: new Set(), recent: [], droppedThrough: 0 };
      this.sessions.set(sessionId, session);
    }
    return session;
  }
}
