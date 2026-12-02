// What the desktop kept or was handed is narrowed from unknown before it is trusted.
import { expect, it } from "vitest";
import {
  errorCode,
  isFiniteNumber,
  isOptional,
  isRecord,
  isString,
  isStringList,
  isStringOrNull,
  readJson,
} from "../../src/shared/narrow";

it("only a plain object is a record", () => {
  expect(isRecord({ a: 1 })).toBe(true);
  expect(isRecord({})).toBe(true);
  for (const value of [null, undefined, 3, "x", true, [1, 2], () => 1])
    expect(isRecord(value)).toBe(false);
});

it("unreadable JSON reads as nothing instead of throwing", () => {
  expect(readJson('{"a":1}')).toEqual({ a: 1 });
  expect(readJson("[1]")).toEqual([1]);
  expect(readJson("{not json")).toBeUndefined();
  expect(readJson("")).toBeUndefined();
});

it("an error's code is read without trusting the error's shape", () => {
  expect(errorCode(Object.assign(new Error("gone"), { code: "ENOENT" }))).toBe("ENOENT");
  expect(errorCode({ code: 404 })).toBe(404);
  for (const error of [new Error("plain"), "ENOENT", null, undefined, ["ENOENT"]])
    expect(errorCode(error)).toBeUndefined();
});

it("the small checks a saved field is read through", () => {
  expect([isString("a"), isString(""), isString(1), isString(null)]).toEqual([
    true,
    true,
    false,
    false,
  ]);
  expect([isStringOrNull("a"), isStringOrNull(null), isStringOrNull(undefined)]).toEqual([
    true,
    true,
    false,
  ]);
  expect([
    isFiniteNumber(3),
    isFiniteNumber(-0.5),
    isFiniteNumber(NaN),
    isFiniteNumber(Infinity),
    isFiniteNumber("3"),
  ]).toEqual([true, true, false, false, false]);
  expect([
    isStringList([]),
    isStringList(["a", "b"]),
    isStringList(["a", 1]),
    isStringList("a"),
  ]).toEqual([true, true, false, false]);
  expect([
    isOptional(undefined, isString),
    isOptional("a", isString),
    isOptional(null, isString),
    isOptional(1, isString),
  ]).toEqual([true, true, false, false]);
});
