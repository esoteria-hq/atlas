// Home's greeting: the lines true of a moment and the name Atlas greets the user by.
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
  const at = (date: number, hour: number, minute = 0) => new Date(2026, 9, date, hour, minute);
  const DANA = "Dana Whitfield";

  it("formats a calm timestamped header with weekday, 12-hour clock, and first name", () => {
    expect(homeGreetings(at(13, 6, 15), DANA)).toEqual(["Tuesday 6:15 AM · Ready, Dana"]);
    expect(homeGreetings(at(13, 12, 0), DANA)).toEqual(["Tuesday 12:00 PM · Ready, Dana"]);
    expect(homeGreetings(at(13, 17, 5), DANA)).toEqual(["Tuesday 5:05 PM · Ready, Dana"]);
    expect(homeGreetings(at(13, 0, 30), DANA)).toEqual(["Tuesday 12:30 AM · Ready, Dana"]);
  });

  it("never emits conversational salutations or borrowed chatter at any hour of any weekday", () => {
    const BANNED =
      /Good (morning|afternoon|evening)|Happy \w+day|Coffee|returns|Back at it|Hey there|how are you|What's new|on your mind|How was your day|night owl|Friday feeling|session|weekend|Greetings|How's it going|^Evening/;
    for (let date = 11; date <= 17; date++)
      for (let hour = 0; hour < 24; hour++)
        for (const name of [DANA, null]) {
          const lines = homeGreetings(at(date, hour), name);
          expect(lines.length).toBeGreaterThan(0);
          for (const line of lines) {
            expect(line).not.toMatch(BANNED);
            expect(line).toMatch(/^\w+day \d{1,2}:\d{2} (AM|PM) · Ready(, Dana)?$/);
          }
        }
  });

  it("greets a user Atlas can't name yet without a name", () => {
    expect(homeGreetings(at(13, 9), null)).toEqual(["Tuesday 9:00 AM · Ready"]);
  });

  it("welcomes a first visit as one, never as a return", () => {
    for (const hour of [1, 9, 13, 19, 23]) {
      expect(homeGreetings(at(13, hour), DANA, true)).toEqual(["Welcome to Atlas, Dana."]);
      expect(homeGreetings(at(13, hour), null, true)).toEqual(["Welcome to Atlas."]);
    }
    expect(homeGreeting(at(17, 10), DANA, 0.99, true)).toBe("Welcome to Atlas, Dana.");
  });

  it("keeps initials clean without adding a second period", () => {
    expect(homeGreetings(at(13, 9), "J. Avery")).toEqual(["Tuesday 9:00 AM · Ready, J."]);
    expect(homeGreetings(at(13, 9), "J. Avery", true)).toEqual(["Welcome to Atlas, J."]);
  });

  it("draws one of the moment's lines, the same for the same draw", () => {
    const lines = homeGreetings(at(13, 9), DANA);
    expect(homeGreeting(at(13, 9), DANA, 0)).toBe(lines[0]);
    expect(homeGreeting(at(13, 9), DANA, 0.9999)).toBe(lines.at(-1));
    expect(homeGreeting(at(13, 9), DANA, 0.5)).toBe(homeGreeting(at(13, 9), DANA, 0.5));
  });
});
