// Home's greeting: the lines true of a moment (old Atlas tests/greeting.test.ts) and the name Atlas
// greets the user by (old Atlas tests/paper_shell_round8.test.tsx).
import { describe, expect, it } from "vitest";
import { firstOf, homeGreeting, homeGreetings } from "../../src/renderer/app/home/greeting";

describe("the name Atlas greets the rep by", () => {
  it("skips titles, reads last-comma-first and keeps suffixes off", () => {
    expect(firstOf("Jordan Avery")).toBe("Jordan");
    expect(firstOf("Avery, Jordan")).toBe("Jordan");
    expect(firstOf("Jordan Avery, Jr.")).toBe("Jordan");
    expect(firstOf("Dr. Priya Raman")).toBe("Priya");
    expect(firstOf("Dr.")).toBe("Dr.");
    expect(firstOf("J. Avery")).toBe("J.");
  });
});

describe("Home's greeting", () => {
  // 2026-10-13 is a Tuesday.
  const at = (date: number, hour: number) => new Date(2026, 9, date, hour, 0);
  const DANA = "Dana Whitfield";

  it("says only what is true of the hour: morning before noon, afternoon until five, evening after", () => {
    const morning = homeGreetings(at(13, 11), DANA);
    expect(morning).toEqual(["Good morning, Dana.", "Happy Tuesday, Dana."]);
    expect(homeGreetings(at(13, 12), DANA)).toContain("Good afternoon, Dana.");
    expect(homeGreetings(at(13, 17), DANA)).toContain("Good evening, Dana.");
    expect(homeGreetings(at(13, 22), DANA)).toContain("Good evening, Dana.");
  });

  it("never says good morning in the night, nor greets the new weekday before the user wakes", () => {
    expect(homeGreetings(at(13, 1), DANA)).toEqual(["Good evening, Dana."]);
    expect(homeGreetings(at(13, 9), DANA)).toContain("Happy Tuesday, Dana.");
  });

  it("R103: only the hour or the weekday, said plainly; every hour of every weekday has a line", () => {
    const BORROWED =
      /Coffee|returns|Back at it|Hey there|how are you|What's new|on your mind|How was your day|night owl|Friday feeling|session|weekend|Greetings|How's it going|^Evening/;
    for (let date = 11; date <= 17; date++)
      for (let hour = 0; hour < 24; hour++)
        for (const name of [DANA, null]) {
          const lines = homeGreetings(at(date, hour), name);
          expect(lines.length).toBeGreaterThan(0);
          for (const line of lines) {
            expect(line).not.toMatch(BORROWED);
            expect(line).toMatch(/^(Good (morning|afternoon|evening)|Happy \w+day)(, Dana)?\.$/);
          }
        }
  });

  it("greets a user Atlas can't name yet without a name", () => {
    expect(homeGreetings(at(13, 9), null)).toEqual(["Good morning.", "Happy Tuesday."]);
  });

  it("welcomes a first visit as one, never as a return", () => {
    // Live 2026-10-24 a brand-new user's first Home could read a return greeting.
    for (const hour of [1, 9, 13, 19, 23]) {
      expect(homeGreetings(at(13, hour), DANA, true)).toEqual(["Welcome to Atlas, Dana."]);
      expect(homeGreetings(at(13, hour), null, true)).toEqual(["Welcome to Atlas."]);
    }
    expect(homeGreeting(at(17, 10), DANA, 0.99, true)).toBe("Welcome to Atlas, Dana.");
  });

  it("ends every line once, even when the name already ends a sentence", () => {
    expect(homeGreetings(at(13, 9), "J. Avery")).toContain("Good morning, J.");
    for (const line of homeGreetings(at(13, 9), DANA)) expect(line).toMatch(/[^.!?][.!?]$/);
  });

  it("draws one of the moment's lines, the same for the same draw", () => {
    const lines = homeGreetings(at(13, 9), DANA);
    expect(homeGreeting(at(13, 9), DANA, 0)).toBe(lines[0]);
    expect(homeGreeting(at(13, 9), DANA, 0.9999)).toBe(lines.at(-1));
    expect(homeGreeting(at(13, 9), DANA, 0.5)).toBe(homeGreeting(at(13, 9), DANA, 0.5));
  });
});
