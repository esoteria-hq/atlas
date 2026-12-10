// Structural data-modeling and nesting guardrails (lint/data-modeling.mjs, max-depth).
import { describe, expect, it } from "vitest";
import { lintProbe, said } from "./lint-probe";

describe("data-modeling and nesting guardrails", () => {
  it("refuse a new optional-field bag and allow a discriminated union", () => {
    const bag = said(
      "src/renderer/api/bag-probe.ts",
      'export interface BadCard { kind: "email" | "slack"; to?: string; subject?: string; channel?: string; }\n',
    );
    expect(bag).toContainEqual(expect.stringMatching(/^data-modeling\/no-optional-bag:/));

    const union = said(
      "src/renderer/api/bag-probe.ts",
      'export type GoodCard = { kind: "email"; to: string } | { kind: "slack"; channel: string };\n',
    );
    expect(union).toEqual([]);
  });

  it("refuse shadowing a generated wire type in api or shared", () => {
    const words = said(
      "src/renderer/api/shadow-probe.ts",
      "export interface ApprovalCard { id: string; }\n",
    );
    expect(words).toContainEqual(expect.stringMatching(/^data-modeling\/no-shadow-wire-types:/));
  });

  it("refuse nesting deeper than four blocks", () => {
    const found = lintProbe(
      "src/shared/depth-probe.ts",
      "export function deep(a: boolean): number {\n" +
        "  if (a) { if (a) { if (a) { if (a) { if (a) return 1; } } } }\n" +
        "  return 0;\n" +
        "}\n",
    );
    expect(found.map((f) => f.rule)).toContain("max-depth");
  });
});
