// What a window and main say to each other, one feature to a file. Each file under preload/edges/
// adds its members to window.atlas's shape (AtlasBridge, by declaration merging into bridge.ts),
// exports their edges (which channel carries each part of a member) and names, in its first lines,
// the main module that answers them. The preload builds window.atlas from every edge Vite finds
// there (preload/index.ts); main answers with `answer(edge, { member: handler })` and tells a
// window with `tell(contents, edge's event, value)` (main/answer.ts), both held by tsc to the
// member. Only those two use Electron's IPC (lint/config.mjs). Why one file per feature:
// docs/adr/2026-11-14-the-desktop-bridge-is-one-edge-file-per-feature.md.
//
// A new call: its member in the feature's file, its channel in the edge (`invoke("atlas:x", 1)`,
// with the call's count of arguments) and its handler in that feature's answer() in main. A new
// feature: a file here and a main module answering it, which main's start calls (main/index.ts).
// Either changes window.atlas, so tests/main/window-atlas-pin.test.ts asks to be re-recorded. A
// mistake fails in words naming the fix: tsc at the edge, tests/main/edge-catalog.test.ts, and
// main as it starts, which names any call nothing answers.
//
// This file and preload/edges/ build into the renderer's program too (as types): they reach
// Electron only through the Pipe the preload hands a custom part (lint/config.mjs).
import type { AtlasBridge } from "./bridge";
import { isRecord } from "../shared/narrow";

declare const carries: unique symbol;

/** A channel between a window and main. Electron keeps three places for names: invokes
 * (`ipcMain.handle`), what main hears (`ipcMain.on`: sends and syncs) and what a window hears
 * (`ipcRenderer.on`: events). `F` types a custom part's use of a channel and main's answer to it;
 * a member's own channel takes its types from the member. */
export interface Channel<K extends ChannelKind = ChannelKind, F = unknown> {
  readonly kind: K;
  readonly channel: string;
  readonly [carries]?: F;
}
type ChannelKind = "invoke" | "send" | "sync" | "event";
/** A call's channel. `arity` is how many arguments the call declares, and so how many a member
 * wired to it passes on: one more given is dropped (an `onClick={atlas.updates.check}` hands it a
 * React event, which can't cross to main) and one fewer goes as undefined. tsc holds it to the
 * member, or to `F`. */
export interface Call<
  K extends "invoke" | "send" = "invoke" | "send",
  F = unknown,
  N extends number = number,
> extends Channel<K, F> {
  readonly arity: N;
}
/** `ipcRenderer.invoke` → `ipcMain.handle`: `F` is the call, `(…args) => Promise<answer>`. */
export type Invoke<F = unknown, N extends number = number> = Call<"invoke", F, N>;
/** `ipcRenderer.send` → `ipcMain.on`: `F` is `(…args) => void`. */
export type Send<F = unknown, N extends number = number> = Call<"send", F, N>;
/** `ipcRenderer.sendSync` → `ipcMain.on` setting `returnValue`: what main gives at once. The
 * preload reads it as `unknown` and narrows it, so only a custom part asks on one. */
export type Sync<T = unknown> = Channel<"sync", () => T>;
/** `webContents.send` → `ipcRenderer.on`: `F` is the listener, `(value) => void`. */
export type Event<F = unknown> = Channel<"event", F>;
/** Any one channel, by its kind. */
export type AnyChannel = Invoke | Send | Sync | Event;

/** How many arguments `F` declares, its optional ones too: none when it isn't a call. */
type Count<F> = F extends (...args: infer A) => unknown ? Required<A>["length"] : 0;
/** The count a channel's constructor is given: none for a call of no arguments. */
type CountGiven<N> = [N] extends [0] ? [] : [arity: N];

/** A call's channel, `invoke("atlas:x")`; one that takes arguments says how many,
 * `invoke("atlas:x", 2)`, and one typed by its call takes that call's count. */
export function invoke<F = unknown>(
  channel: string,
  ...arity: CountGiven<Count<F>>
): Invoke<F, Count<F>>;
export function invoke<const N extends number>(channel: string, arity: N): Invoke<unknown, N>;
export function invoke(channel: string, arity = 0): Invoke {
  return { kind: "invoke", channel, arity };
}
/** A send's channel, counted as an invoke's is. */
export function send<F = unknown>(
  channel: string,
  ...arity: CountGiven<Count<F>>
): Send<F, Count<F>>;
export function send<const N extends number>(channel: string, arity: N): Send<unknown, N>;
export function send(channel: string, arity = 0): Send {
  return { kind: "send", channel, arity };
}
export const sync = <T>(channel: string): Sync<T> => ({ kind: "sync", channel });
export const event = <F = unknown>(channel: string): Event<F> => ({ kind: "event", channel });

type ArgsOf<F> = F extends (...args: infer A) => unknown ? A : unknown[];
type AnswerOf<F> = F extends (...args: never[]) => Promise<infer R> ? R : unknown;
type HeardOf<F> = F extends (value: infer T) => void ? T : unknown;

/** Electron, as a custom part uses it: on channels an edge declares, and the platform the preload
 * runs on (`process.platform`, which the renderer's program lacks). */
export interface Pipe {
  readonly platform: string;
  invoke<F>(channel: Invoke<F>, ...args: ArgsOf<F>): Promise<AnswerOf<F>>;
  send<F>(channel: Send<F>, ...args: ArgsOf<F>): void;
  /** What main gave, to narrow. */
  sendSync(channel: Sync): unknown;
  /** Each value main tells on `channel`; returns the unsubscribe. */
  on<F>(channel: Event<F>, listener: (value: HeardOf<F>) => void): () => void;
}

/** A member built by hand over the pipe: narrowing what main gave, keeping state, or asking on
 * several channels. Built once, as the window loads; undefined leaves an optional member out. Each
 * channel it asks on is in some edge: its own edge's third argument, or another edge's export. */
export interface Custom<M> {
  readonly kind: "custom";
  readonly build: (pipe: Pipe) => M;
}
export const custom = <M>(build: (pipe: Pipe) => M): Custom<M> => ({ kind: "custom", build });

/** An optional member the desktop leaves out: the website's alone (account.cardBox, voice). */
export const absent = { kind: "absent" } as const;
type Absent = typeof absent;

/** How the preload builds a member of type M. A call that resolves is an invoke, a listener that
 * unsubscribes is an event, a call that returns nothing is a send, an object is each of its members
 * in turn; anything else (a call answered at once, a value) only by hand. An optional member may be
 * absent. tsc holds each to M, so a channel of the wrong kind or a member with none fails. */
export type Part<M> = Custom<M> | Wired<NonNullable<M>> | (undefined extends M ? Absent : never);
/** What a call that answers nothing returns. */
type Nothing = ReturnType<() => void>;
export type Wired<M> = [M] extends [(...args: infer A) => infer R]
  ? [R] extends [Promise<unknown>]
    ? Invoke<unknown, Required<A>["length"]>
    : [R] extends [() => void]
      ? A extends [listener: (value: never) => void]
        ? Event<A[0]>
        : never
      : [R] extends [Nothing]
        ? Send<unknown, Required<A>["length"]>
        : never
  : [M] extends [object]
    ? { readonly [K in keyof M]-?: Part<M[K]> }
    : never;

/** The channels a custom part asks on that no member names, by a name of the edge's own; main
 * answers each by that name. */
export type Channels = Readonly<Record<string, Channel>>;

/** One member of window.atlas and the channels that carry it. */
export interface Edge<
  N extends keyof AtlasBridge = keyof AtlasBridge,
  P = unknown,
  C extends Channels = Channels,
> {
  readonly kind: "edge";
  readonly name: N;
  readonly part: P;
  readonly channels: C;
}

/** Declares window.atlas[name]: `part` builds it, checked against the shape its file added to
 * AtlasBridge; `channels` are those its custom parts ask on that no member names. */
export function edge<
  N extends keyof AtlasBridge,
  P extends Part<AtlasBridge[N]>,
  C extends Channels = Record<never, never>,
>(name: N, part: P, channels?: C): Edge<N, P, C>;
export function edge(name: keyof AtlasBridge, part: unknown, channels: Channels = {}): Edge {
  return { kind: "edge", name, part, channels };
}

const EDGES = "preload/edges";

/** Where a channel's name lives in Electron: a name is used once in each place. */
const PLACE = {
  invoke: "as an invoke",
  send: "for main to hear (a send or a sync)",
  sync: "for main to hear (a send or a sync)",
  event: "as an event",
} as const;

/** Every edge in the files Vite found under preload/edges/ (by their path). Throws, naming the fix,
 * when a file declares no edge, two build one member, or two declare one channel in one place. One
 * channel value used by two edges is one declaration, not two. */
export function readEdgeFiles(files: Readonly<Record<string, unknown>>): readonly Edge[] {
  const edges: Edge[] = [];
  const members = new Map<string, string>();
  const declared = new Map<string, { channel: Channel; file: string }>();
  for (const [path, module] of Object.entries(files).sort(([a], [b]) => a.localeCompare(b))) {
    const file = `${EDGES}/${path.split("/").pop() ?? path}`;
    const found = isRecord(module) ? Object.values(module).filter(isEdge) : [];
    if (found.length === 0)
      throw new Error(
        `${file} exports no edge: export one, \`export const <member>Edge = edge("<member>", { … })\`, below the shape it adds to AtlasBridge (preload/edge.ts).`,
      );
    for (const each of found) {
      const first = members.get(each.name);
      if (first)
        throw new Error(
          `${first} and ${file} both build window.atlas.${each.name}: keep it in one of them.`,
        );
      members.set(each.name, file);
      for (const channel of channelsOf(each)) {
        const key = `${PLACE[channel.kind]} ${channel.channel}`;
        const seen = declared.get(key);
        if (seen && seen.channel !== channel)
          throw new Error(
            `${seen.file} and ${file} both declare "${channel.channel}" ${PLACE[channel.kind]}: keep it in one edge and export it from there; the other asks on it from a custom part, as grants.reopen asks on signIn's (${EDGES}/grants.ts).`,
          );
        declared.set(key, { channel, file });
      }
      edges.push(each);
    }
  }
  return edges;
}

/** window.atlas: each edge's member built over `pipe`, an absent or undefined one left out. A
 * custom part asking on a channel no edge declares throws, naming the fix, since main can't answer
 * it. */
export function buildBridge(edges: readonly Edge[], pipe: Pipe): Record<string, unknown> {
  const known = new Set<Channel>(edges.flatMap(channelsOf));
  const checked = (channel: Channel): void => {
    if (!known.has(channel))
      throw new Error(
        `window.atlas asks on "${channel.channel}", which no edge declares: name it in its edge's third argument (preload/edge.ts), so main can answer it.`,
      );
  };
  const guarded: Pipe = {
    platform: pipe.platform,
    invoke: (channel, ...args) => (checked(channel), pipe.invoke(channel, ...args)),
    send: (channel, ...args) => (checked(channel), pipe.send(channel, ...args)),
    sendSync: (channel) => (checked(channel), pipe.sendSync(channel)),
    on: (channel, listener) => (checked(channel), pipe.on(channel, listener)),
  };
  const bridge: Record<string, unknown> = {};
  for (const each of edges) {
    const member = built(each.part, guarded);
    if (member !== undefined) bridge[each.name] = member;
  }
  return bridge;
}

function built(part: unknown, pipe: Pipe): unknown {
  if (isChannel(part)) {
    switch (part.kind) {
      case "invoke":
        return (...args: unknown[]) => pipe.invoke(part, ...declared(part, args));
      case "send":
        return (...args: unknown[]) => pipe.send(part, ...declared(part, args));
      case "event":
        return (listener: (value: unknown) => void) => pipe.on(part, listener);
      case "sync":
        throw new Error(
          `"${part.channel}" is a sync, which only a custom part reads (preload/edge.ts, Sync).`,
        );
    }
  }
  if (isCustom(part)) {
    const given: unknown = part.build(pipe);
    return given;
  }
  if (!isRecord(part) || part.kind === "absent") return undefined;
  const member: Record<string, unknown> = {};
  for (const [key, each] of Object.entries(part)) {
    const value = built(each, pipe);
    if (value !== undefined) member[key] = value;
  }
  return member;
}

/** The arguments a call declares, out of those it was given (Call, arity). */
function declared(call: Call, args: readonly unknown[]): unknown[] {
  return Array.from({ length: call.arity }, (_, at) => args[at]);
}

/** Every channel an edge declares: its part's own and those its third argument names. Main's
 * `answer` and the catalog both read this. */
export function channelsOf(of: Edge): AnyChannel[] {
  return namedChannels(of).map(({ channel }) => channel);
}

/** Each channel an edge declares by the name main answers it by: a member's in its part (the
 * edge's own name for a member that is one call), or its name in the edge's third argument. */
export function namedChannels(of: Edge): { name: string; channel: AnyChannel }[] {
  const found: { name: string; channel: AnyChannel }[] = [];
  const walk = (part: unknown, name: string): void => {
    if (isChannel(part)) found.push({ name, channel: part });
    else if (isRecord(part) && part.kind !== "custom" && part.kind !== "absent")
      for (const [key, each] of Object.entries(part)) walk(each, name ? `${name}.${key}` : key);
  };
  if (isChannel(of.part)) walk(of.part, of.name);
  else walk(of.part, "");
  for (const [name, each] of Object.entries(of.channels)) walk(each, name);
  return found;
}

function isChannel(value: unknown): value is AnyChannel {
  return (
    isRecord(value) &&
    typeof value.channel === "string" &&
    (value.kind === "invoke" ||
      value.kind === "send" ||
      value.kind === "sync" ||
      value.kind === "event")
  );
}

function isCustom(value: unknown): value is Custom<unknown> {
  return isRecord(value) && value.kind === "custom" && typeof value.build === "function";
}

function isEdge(value: unknown): value is Edge {
  return isRecord(value) && value.kind === "edge" && typeof value.name === "string";
}
