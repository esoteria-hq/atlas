// The Helper's app-* replies read into Apps' answers, each field narrowed where it crosses in.
import type {
  AppActed,
  AppActedVia,
  AppElement,
  AppRunning,
  AppsFocusResult,
  AppsListResult,
  AppsPermissionsResult,
  AppsResolveResult,
  AppsScreenshotResult,
  AppsStateResult,
  AppWindow,
  CanvasRect,
} from "../../contract/generated";
import { isFiniteNumber, isRecord, isString, isStringList } from "../../shared/narrow";

export class BadReply extends Error {}

type Fields = Record<string, unknown>;

const VIAS: readonly AppActedVia[] = ["ax", "ax_press", "ax_focus", "ax_menu", "events"];

export const readList = (reply: Fields): AppsListResult => ({
  apps: list(reply["apps"]).map(app),
});

export const readResolved = (reply: Fields): AppsResolveResult => ({
  app: app(reply["app"]),
  launched: flag(reply["launched"]),
});

export const readPermissions = (reply: Fields): AppsPermissionsResult => ({
  accessibility: flag(reply["accessibility"]),
  screen_recording: flag(reply["screen_recording"]),
});

export function readState(reply: Fields, scrollSupport = false): AppsStateResult {
  const focused = reply["focused"];
  return {
    app: app(reply["app"]),
    window: window(reply["window"]),
    scale: number(reply["scale"]),
    windows: list(reply["windows"]).map(window),
    snapshot: text(reply["snapshot"]),
    ...(scrollSupport ? optional(reply, "front_scroll_supported", flag) : {}),
    elements: list(reply["elements"]).map(element),
    ...(focused === undefined ? {} : { focused: number(focused) }),
    truncated: flag(reply["truncated"]),
  };
}

export function readFocus(reply: Fields): AppsFocusResult {
  return {
    app: app(reply["app"]),
    window: window(reply["window"]),
    windows: list(reply["windows"]).map(window),
  };
}

export function readScreenshot(reply: Fields): AppsScreenshotResult {
  const image = record(reply["image"]);
  if (image["media_type"] !== "image/jpeg") throw new BadReply("image");
  return {
    image: { media_type: "image/jpeg", data: text(image["data"]) },
    width: number(reply["width"]),
    height: number(reply["height"]),
    window: window(reply["window"]),
    scale: number(reply["scale"]),
  };
}

export function readActed(reply: Fields): AppActed {
  const via = VIAS.find((known) => known === reply["via"]);
  if (via === undefined) throw new BadReply("via");
  return { via };
}

function app(value: unknown): AppRunning {
  const fields = record(value);
  return {
    name: text(fields["name"]),
    pid: number(fields["pid"]),
    ...optional(fields, "bundle_id", text),
    ...optional(fields, "checks_bundle_id", flag),
    active: flag(fields["active"]),
    hidden: flag(fields["hidden"]),
  };
}

function window(value: unknown): AppWindow {
  const fields = record(value);
  return {
    id: number(fields["id"]),
    ...optional(fields, "title", text),
    ...optional(fields, "subrole", text),
    x: number(fields["x"]),
    y: number(fields["y"]),
    width: number(fields["width"]),
    height: number(fields["height"]),
  };
}

function rect(value: unknown): CanvasRect {
  const fields = record(value);
  return {
    x: number(fields["x"]),
    y: number(fields["y"]),
    width: number(fields["width"]),
    height: number(fields["height"]),
  };
}

function element(value: unknown): AppElement {
  const fields = record(value);
  const shown = fields["value"];
  return {
    id: number(fields["id"]),
    ...optional(fields, "parent", number),
    role: text(fields["role"]),
    ...optional(fields, "subrole", text),
    ...optional(fields, "title", text),
    ...optional(fields, "description", text),
    ...optional(fields, "placeholder", text),
    ...(shown === undefined ? {} : { value: isString(shown) ? shown : number(shown) }),
    ...optional(fields, "settable", flag),
    ...optional(fields, "enabled", flag),
    ...optional(fields, "focused", flag),
    ...optional(fields, "selected", flag),
    ...optional(fields, "frame", rect),
    ...optional(fields, "actions", texts),
  };
}

function optional<K extends string, T>(
  fields: Fields,
  name: K,
  read: (value: unknown) => T,
): Partial<Record<K, T>> {
  const value = fields[name];
  if (value === undefined) return {};
  const found: Partial<Record<K, T>> = {};
  found[name] = read(value);
  return found;
}

function record(value: unknown): Fields {
  if (!isRecord(value)) throw new BadReply("object");
  return value;
}

function list(value: unknown): unknown[] {
  if (!Array.isArray(value)) throw new BadReply("list");
  return value;
}

function text(value: unknown): string {
  if (!isString(value)) throw new BadReply("text");
  return value;
}

function texts(value: unknown): string[] {
  if (!isStringList(value)) throw new BadReply("texts");
  return value;
}

function number(value: unknown): number {
  if (!isFiniteNumber(value)) throw new BadReply("number");
  return value;
}

function flag(value: unknown): boolean {
  if (typeof value !== "boolean") throw new BadReply("flag");
  return value;
}
