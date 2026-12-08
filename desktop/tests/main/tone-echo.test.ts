// The start tone taken back out of the moment after it plays, and a voice over it kept.
import { describe, expect, it } from "vitest";
import { TONE_ECHO_MS, withoutToneEcho } from "../../src/main/tone-echo";
import { VOWELS, at, dbfs, energy, hiss, pcm, toneEcho, voice, vowel, word } from "./sounds";

const window = () => new Float64Array(at(TONE_ECHO_MS));
const KEPT = 0.9;
const { a, o, e, u } = VOWELS;
const WORDS = {
  OK: word(
    [
      [o, 150],
      [e, 200],
    ],
    32_768 * 10 ** (-24 / 20),
  ),
  "Not now": word(
    [
      [a, 180],
      [a, 120],
      [u, 120],
    ],
    32_768 * 10 ** (-24 / 20),
  ),
  "Call mom": word(
    [
      [o, 200],
      [a, 180],
    ],
    32_768 * 10 ** (-24 / 20),
  ),
};

describe("the start tone's echo", () => {
  it("the tone heard back with nothing said comes out silent", () => {
    const heard = window();
    toneEcho(heard, 100);

    expect(dbfs(pcm(heard))).toBeGreaterThan(-50);
    expect(dbfs(withoutToneEcho(pcm(heard)))).toBeLessThan(-75);
  });

  it("the longest burst of it measured, 70 ms, comes out silent", () => {
    const heard = window();
    toneEcho(heard, 120, 70);

    expect(dbfs(withoutToneEcho(pcm(heard)))).toBeLessThan(-75);
  });

  it("a lone click where the tone comes back comes out silent", () => {
    const heard = window();
    heard.set(hiss(at(40), 32_768 * 10 ** (-30 / 20)), at(300));

    expect(dbfs(withoutToneEcho(pcm(heard)))).toBeLessThan(-75);
  });

  it("a short word said over the tone's echo is kept", () => {
    const heard = window();
    toneEcho(heard, 100);
    const said = voice(300, 32_768 * 10 ** (-24 / 20));
    said.forEach((v, i) => (heard[at(250) + i] = (heard[at(250) + i] ?? 0) + v));

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, at(250), at(550)) / energy(said)).toBeGreaterThan(KEPT);
  });

  it.each(Object.entries(WORDS))("an open-vowel word said over it (%s) is kept", (_, said) => {
    const heard = window();
    toneEcho(heard, 100);
    said.forEach((v, i) => (heard[at(250) + i] = (heard[at(250) + i] ?? 0) + v));

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, at(250), at(250) + said.length) / energy(said)).toBeGreaterThan(KEPT);
  });

  it("a soft voice in a quiet room is kept", () => {
    const heard = window();
    const said = vowel(o, 200, 32_768 * 10 ** (-42 / 20));
    heard.set(said, at(600));

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, at(600), at(800)) / energy(said)).toBeGreaterThan(KEPT);
  });

  it("a short syllable on its own is kept", () => {
    const heard = window();
    const said = vowel(a, 65, 32_768 * 10 ** (-26 / 20));
    heard.set(said, at(600));

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, at(600), at(665)) / energy(said)).toBeGreaterThan(0.8);
  });

  it("goes on into the audio after it with no jump: its last samples are the mic's own", () => {
    const said = vowel(a, TONE_ECHO_MS, 32_768 * 10 ** (-24 / 20));
    const raw = pcm(said);
    const peak = Math.max(...raw.map(Math.abs));

    const kept = withoutToneEcho(raw);

    const end = Array.from({ length: at(1) }, (_, back) => raw.length - 1 - back);
    expect(Math.max(...end.map((i) => Math.abs((kept[i] ?? 0) - (raw[i] ?? 0))))).toBeLessThan(
      peak / 100,
    );
  });

  it("a noisy room is kept whole, the tone in it no matter", () => {
    const heard = hiss(at(TONE_ECHO_MS), 32_768 * 10 ** (-32 / 20));
    toneEcho(heard, 100);

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept) / energy(heard)).toBeGreaterThan(0.85);
  });

  it("a sound that goes on past the moment is kept however little of it falls inside", () => {
    const heard = window();
    const onset = voice(40, 32_768 * 10 ** (-24 / 20)).slice(0, at(30));
    heard.set(onset, heard.length - onset.length);

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, heard.length - onset.length) / energy(onset)).toBeGreaterThan(0.7);
  });
});
