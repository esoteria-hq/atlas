// The start tone taken back out of the moment after it plays, and a voice over it kept.
import { describe, expect, it } from "vitest";
import { TONE_ECHO_MS, withoutToneEcho } from "../../src/main/tone-echo";
import { at, dbfs, energy, hiss, pcm, toneEcho, voice } from "./sounds";

const window = () => new Float64Array(at(TONE_ECHO_MS));
/** The notes' notch takes about a fifth of this voice, at the overtones beside them; the rest is
 * kept. */
const KEPT = 0.75;

describe("the start tone's echo", () => {
  it("the tone heard back with nothing said comes out silent", () => {
    const heard = window();
    toneEcho(heard, 100);

    expect(dbfs(pcm(heard))).toBeGreaterThan(-50);
    expect(dbfs(withoutToneEcho(pcm(heard)))).toBeLessThan(-75);
  });

  it("a lone click comes out silent", () => {
    const heard = window();
    heard.set(hiss(at(40), 32_768 * 10 ** (-30 / 20)), at(500));

    expect(dbfs(withoutToneEcho(pcm(heard)))).toBeLessThan(-75);
  });

  it("a short word said over the tone's echo is kept", () => {
    const heard = window();
    toneEcho(heard, 100);
    const word = voice(300, 32_768 * 10 ** (-24 / 20));
    word.forEach((v, i) => (heard[at(250) + i] = (heard[at(250) + i] ?? 0) + v));

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, at(250), at(550)) / energy(word)).toBeGreaterThan(KEPT);
  });

  it("a soft voice in a quiet room is kept", () => {
    const heard = window();
    const word = voice(200, 32_768 * 10 ** (-42 / 20));
    heard.set(word, at(600));

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, at(600), at(800)) / energy(word)).toBeGreaterThan(KEPT);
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
