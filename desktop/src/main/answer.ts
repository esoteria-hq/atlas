// Main's side of the edges (preload/edge.ts): `answer(edge, { member: handler })` registers how main
// answers a feature's calls, each handler held by tsc to its member.
/// <reference types="vite/client" />
import { ipcMain, type IpcMainEvent, type IpcMainInvokeEvent, type WebContents } from "electron";
import type { AtlasBridge } from "../preload/bridge";
import {
  type Channel,
  type Channels,
  namedChannels,
  readEdgeFiles,
  type Edge,
  type Event,
  type Invoke,
  type Custom,
  type Send,
  type Sync,
  type Wired,
} from "../preload/edge";
import { isRecord } from "../shared/narrow";
import { isAtlasPage } from "./app-page";

type Answered<F> = F extends (...args: infer A) => infer R
  ? (event: IpcMainInvokeEvent, ...args: A) => Awaited<R> | Promise<Awaited<R>>
  : never;
type Heard<F> = F extends (...args: infer A) => void
  ? (event: IpcMainEvent, ...args: A) => void
  : never;
type Given<T> = (event: IpcMainEvent) => T;

type MemberHandler<P, M> = P extends Invoke ? Answered<M> : P extends Send ? Heard<M> : never;
type MemberHandlers<N extends keyof AtlasBridge, P> = P extends Channel
  ? P extends Invoke | Send
    ? { [K in N]?: MemberHandler<P, NonNullable<AtlasBridge[N]>> }
    : unknown
  : {
      [K in keyof P as P[K] extends Invoke | Send ? K : never]?: MemberHandler<
        P[K],
        NonNullable<NonNullable<AtlasBridge[N]>[K & keyof NonNullable<AtlasBridge[N]>]>
      >;
    };
type ChannelHandlers<C> = {
  [K in keyof C as C[K] extends Event ? never : K]?: C[K] extends Invoke<infer F>
    ? Answered<F>
    : C[K] extends Send<infer F>
      ? Heard<F>
      : C[K] extends Sync<infer T>
        ? Given<T>
        : never;
};

type Refused<P> = [Extract<P, Custom<unknown>>] extends [never]
  ? false
  : [Exclude<P, Custom<unknown>>] extends [never]
    ? false
    : true;
type Answerable<W> = [W] extends [never] ? false : [W] extends [Invoke | Send] ? true : false;
type MemberAlone<N extends keyof AtlasBridge, M = NonNullable<AtlasBridge[N]>> = [M] extends [
  (...args: never[]) => unknown,
]
  ? Answerable<Wired<M>> extends true
    ? { [K in N]?: MemberHandler<Wired<M>, M> }
    : unknown
  : {
      [
        K in keyof M as Answerable<Wired<NonNullable<M[K]>>> extends true ? K : never
      ]?: MemberHandler<Wired<NonNullable<M[K]>>, NonNullable<M[K]>>;
    };

/** Main's handlers for an edge: any of its invokes, sends and syncs, each typed by its member. */
export type Handlers<E> =
  E extends Edge<infer N, infer P, infer C>
    ? (Refused<P> extends true ? MemberAlone<N> : MemberHandlers<N, P>) & ChannelHandlers<C>
    : never;

export type Told<F> = F extends () => void
  ? []
  : F extends (value: infer T) => void
    ? [value: T]
    : [];

/** Tells the page `contents` shows `value` on `channel`, an event of its edge (a member's, as
 * `updatesEdge.part.onState`, or a custom part's, as `updatesEdge.channels.prepare`), typed by the
 * listener the window gives it. */
export function tell<F>(
  contents: Pick<WebContents, "send">,
  channel: Event<F>,
  ...value: Told<F>
): void {
  contents.send(channel.channel, ...value);
}

const answered = new Map<string, string>();

/** Answers the channels of `edge` that `handlers` names. A channel answered twice throws: Electron
 * refuses a second invoke handler and stacks a second listener. */
export function answer<E extends Edge<keyof AtlasBridge, unknown, Channels>>(
  edge: E,
  handlers: Handlers<E>,
): void {
  const from = caller();
  const named: Record<string, unknown> = handlers;
  for (const [name, handler] of Object.entries(named)) {
    if (!isHandler(handler)) continue;
    const channel = channelNamed(edge, name);
    const first = answered.get(placeOf(channel));
    if (first)
      throw new Error(
        `window.atlas.${edge.name}'s "${channel.channel}" is answered twice: first from ${first}, then from ${from}. Answer it once.`,
      );
    answered.set(placeOf(channel), from);
    register(channel, handler);
  }
}

const CATALOG = {
  files: import.meta.glob("../preload/edges/*.ts", { eager: true }),
  sources: import.meta.glob<string>("../preload/edges/*.ts", {
    query: "?raw",
    import: "default",
    eager: true,
  }),
};

/** Once main has started: fails on each call the window can make that no answer() took, but
 * `exempt`, naming its member, edge and main module. It throws, unless `log` is given: a packaged
 * build logs it, so a user's Atlas doesn't stop for a call nobody may make. */
export function answeredAll(exempt: readonly Channel[], log?: (line: string) => void): void {
  const excused = new Set(exempt.map(placeOf));
  const owed = Object.entries(CATALOG.files).flatMap(([path, module]) =>
    readEdgeFiles({ [path]: module }).flatMap((edge) =>
      namedChannels(edge)
        .filter(({ channel }) => channel.kind !== "event")
        .filter(({ channel }) => !answered.has(placeOf(channel)) && !excused.has(placeOf(channel)))
        .map(({ name, channel }) => {
          const file = `preload/edges/${path.split("/").pop() ?? path}`;
          const exported = Object.entries(isRecord(module) ? module : {}).find(
            ([, each]) => each === edge,
          )?.[0];
          const modules = answeringModules(CATALOG.sources[path] ?? "");
          const member = name === edge.name ? edge.name : `${edge.name}.${name}`;
          return (
            `window.atlas.${member} ("${channel.channel}", ${KIND[channel.kind]}) has no answer in main: call answer(${exported ?? "its edge"}, { ${name}: … }) ` +
            `in the main module ${file} names (${modules.join(", ") || "none: name it in the file's first lines"}), from main's start (main/index.ts).`
          );
        }),
    ),
  );
  if (owed.length === 0) return;
  const said = `[main] window.atlas asks main for what nothing answers:\n${owed.join("\n")}`;
  if (!log) throw new Error(said);
  log(said);
}

const KIND = { invoke: "an invoke", send: "a send", sync: "a sync", event: "an event" } as const;

/** The main modules an edge file's first comment names. */
export function answeringModules(source: string): string[] {
  const header = source
    .split("\n")
    .filter((line, at, lines) => lines.slice(0, at + 1).every((each) => each.startsWith("//")));
  return [...new Set(header.join(" ").match(/\bmain\/[\w./-]*[\w/]/g) ?? [])];
}

function placeOf(channel: Channel): string {
  return `${channel.kind === "invoke" ? "invoke" : "heard"} ${channel.channel}`;
}

function caller(): string {
  return (
    new Error().stack?.split("\n")[3]?.trim().replace(/^at /, "") ??
    "somewhere main's stack doesn't say"
  );
}

function channelNamed(edge: Edge, name: string): Channel {
  const channel = namedChannels(edge).find((each) => each.name === name)?.channel;
  if (!channel)
    throw new Error(
      `window.atlas.${edge.name} has no channel "${name}" for main: name a member wired to main, or a channel in its edge's third argument (preload/edge.ts).`,
    );
  return channel;
}

type Handler = (...args: never[]) => unknown;

function isHandler(value: unknown): value is Handler {
  return typeof value === "function";
}

/** Whether the call came from Atlas's own page in a window's top frame: never a frame inside it
 * (a sealed page, an MCP App), nor a window that somehow shows another page. */
function fromAtlas(event: IpcMainEvent | IpcMainInvokeEvent): boolean {
  const frame = event.senderFrame;
  return !!frame && frame.parent === null && isAtlasPage(frame.url);
}

function register(channel: Channel, handler: Handler): void {
  const call = (event: IpcMainEvent | IpcMainInvokeEvent, ...args: unknown[]): unknown => {
    const given: unknown = Reflect.apply(handler, undefined, [event, ...args]);
    return given;
  };
  const refused = `"${channel.channel}" answers only Atlas's own page`;
  // A call with no event at all, from a tool reaching into main's handlers, is refused too.
  switch (channel.kind) {
    case "invoke":
      ipcMain.handle(
        channel.channel,
        (event: IpcMainInvokeEvent | undefined, ...args: unknown[]) => {
          if (!event || !fromAtlas(event)) throw new Error(refused);
          return call(event, ...args);
        },
      );
      return;
    case "send":
      ipcMain.on(channel.channel, (event: IpcMainEvent | undefined, ...args: unknown[]) => {
        if (event && fromAtlas(event)) call(event, ...args);
        else
          console.warn(
            `[main] ${refused}: a call from ${event?.senderFrame?.url ?? "a gone frame"} was dropped`,
          );
      });
      return;
    case "sync":
      ipcMain.on(channel.channel, (event: IpcMainEvent) => {
        event.returnValue = fromAtlas(event) ? call(event) : null;
      });
      return;
    case "event":
      throw new Error(`"${channel.channel}" is an event: main tells it, never answers it.`);
  }
}
