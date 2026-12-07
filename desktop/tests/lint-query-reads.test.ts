// The renderer's rule against reads asked again on a timer, as `bun lint` reads it from
// .oxlintrc.json (lint/config.mjs's QUERY_READS and READS_AGAIN).
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { isRecord } from "../src/shared/narrow";
import { said } from "./lint-probe";

describe("reads asked again on a timer", () => {
  it("refuse a query that retries or polls, naming Try again", async () => {
    const words = await said(
      "src/renderer/api/probe.ts",
      'import { queryOptions, useQuery } from "@tanstack/react-query";\n' +
        "declare const read: () => Promise<number>;\n" +
        'export const a = () => useQuery({ queryKey: ["a"], queryFn: read, retry: 3 });\n' +
        "export const b = () => useQuery({ ...kept(), refetchInterval: 5000 });\n" +
        'export const c = queryOptions({ queryKey: ["c"], queryFn: read, refetchInterval: () => 1 });\n' +
        "export const D = { retry: (tries: number) => tries < 3, retryDelay: 1000 };\n" +
        "declare function kept(): object;\n",
    );
    expect(words).toEqual(
      Array.from({ length: 4 }, () =>
        expect.stringMatching(/^query-reads\/no-restricted-syntax: .*Try again/),
      ),
    );
  });

  it("refuse a timer handed through followed or built into spread options", () => {
    const words = said(
      "src/renderer/api/probe.ts",
      'import { queryOptions } from "@tanstack/react-query";\n' +
        'import { followed } from "./followed-pages";\n' +
        'import { kept } from "./page-copy";\n' +
        "declare const read: () => Promise<number>;\n" +
        "declare const every: number;\n" +
        'export const a = queryOptions({ queryKey: ["a"], queryFn: read, ...followed("money", 30_000) });\n' +
        'export const b = queryOptions({ queryKey: ["b"], queryFn: read, ...followed(["model"], () => 60_000) });\n' +
        "export const c = (on: boolean) => ({ ...kept, refetchInterval: on ? every : false });\n" +
        "export const d = <O extends object>(options: O) => ({ ...options, refetchInterval: () => 1 });\n" +
        "export const e = { ...kept, retry: 3 };\n" +
        'export const f = { ...followed("trail"), retry: 2 };\n',
    );
    expect(words).toEqual(
      Array.from({ length: 6 }, () =>
        expect.stringMatching(/^query-reads\/no-restricted-syntax: .*Try again/),
      ),
    );
  });

  it("let a read be followed with no timer", () => {
    expect(
      said(
        "src/renderer/api/probe.ts",
        'import { queryOptions } from "@tanstack/react-query";\n' +
          'import { followed } from "./followed-pages";\n' +
          'import { kept } from "./page-copy";\n' +
          "declare const read: () => Promise<number>;\n" +
          'export const a = queryOptions({ queryKey: ["a"], queryFn: read, ...followed("trail") });\n' +
          'export const b = queryOptions({ queryKey: ["b"], queryFn: read, ...followed("money", false) });\n' +
          "export const c = { ...kept, retry: false };\n",
      ),
    ).toEqual([]);
  });

  it("let a query not retry, and a hook hand back its Try again", async () => {
    expect(
      await said(
        "src/renderer/api/probe.ts",
        'import { useQuery } from "@tanstack/react-query";\n' +
          "declare const read: () => Promise<number>;\n" +
          "export function useProbe() {\n" +
          '  const query = useQuery({ queryKey: ["a"], queryFn: read, retry: false });\n' +
          "  return { failed: query.isError, retry: () => void query.refetch() };\n" +
          "}\n",
      ),
    ).toEqual([]);
  });

  // READS_AGAIN only shrinks: a file that no longer asks a read again leaves it.
  const config: unknown = JSON.parse(
    readFileSync(new URL("../.oxlintrc.json", import.meta.url), "utf8").replace(/^\/\/.*\n/, ""),
  );
  const overrides = isRecord(config) && Array.isArray(config.overrides) ? config.overrides : [];
  const readsAgain = overrides.flatMap((override: unknown) =>
    isRecord(override) &&
    isRecord(override.rules) &&
    override.rules["query-reads/no-restricted-syntax"] === "off" &&
    Array.isArray(override.files)
      ? override.files.filter((file): file is string => typeof file === "string")
      : [],
  );

  it.each(readsAgain)("still find %s asking a read again, or it leaves READS_AGAIN", (file) => {
    const code = readFileSync(new URL(`../${file}`, import.meta.url), "utf8");
    const elsewhere = file.replace(/\/([^/]+)$/, "/probe-$1");
    expect(
      said(elsewhere, code).filter((words) => words.startsWith("query-reads/")),
      `${file} asks no read again now: take it out of READS_AGAIN in lint/config.mjs`,
    ).not.toEqual([]);
  });
});
